from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .config import default_mcp_entry
from .errors import McpError, ToolError

PROTOCOL_VERSION = "2025-06-18"


class McpStdioClient:
    """Minimal MCP stdio client: newline-delimited JSON-RPC 2.0."""

    def __init__(
        self,
        entry: str | Path | None = None,
        *,
        command: list[str] | None = None,
        timeout: float = 60,
        env: dict[str, str] | None = None,
    ):
        self.entry = Path(entry) if entry else None
        self.command = command
        self.timeout = timeout
        self.env = env or {}
        self._process: subprocess.Popen | None = None
        self._queue: queue.Queue = queue.Queue()
        self._stderr: list[str] = []
        self._next_id = 1
        self._lock = threading.Lock()
        self._initialize_result: dict | None = None

    def start(self) -> dict:
        if self._process is not None:
            return self._initialize_result or {}
        if self.command:
            command = list(self.command)
        else:
            entry = self.entry or default_mcp_entry()
            if entry is None:
                raise McpError(
                    "未找到 Ygdria MCP 入口。设置 MUNINN_YGDRIA_MCP 或传入 --mcp-entry，"
                    "可指向 <Ygdria 安装目录>\\resources\\mcp\\index.js。"
                )
            if not Path(entry).exists():
                raise McpError(f"Ygdria MCP 入口不存在：{entry}")
            node = shutil.which("node")
            if not node:
                raise McpError("未找到 node。Ygdria MCP 需要 Node.js 18 或更高版本。")
            command = [node, str(entry)]

        env = os.environ.copy()
        env.update(self.env)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=flags,
            )
        except OSError as exc:
            raise McpError(f"MCP 进程启动失败：{exc}") from exc

        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "muninn-skills", "version": "0.1.0"},
            },
            timeout=max(self.timeout, 30),
        )
        self._initialize_result = result if isinstance(result, dict) else {}
        self.notify("notifications/initialized")
        return self._initialize_result

    def _read_stdout(self) -> None:
        stream = self._process.stdout if self._process else None
        if stream is None:
            return
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                self._queue.put(("raw", line))
                continue
            self._queue.put(("message", message))
        self._queue.put(("eof", None))

    def _read_stderr(self) -> None:
        stream = self._process.stderr if self._process else None
        if stream is None:
            return
        for line in stream:
            self._stderr.append(line.rstrip())
            del self._stderr[:-40]

    def _send(self, payload: dict) -> None:
        if self._process is None or self._process.stdin is None:
            raise McpError("MCP 进程未启动")
        try:
            self._process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._process.stdin.flush()
        except (OSError, ValueError) as exc:
            raise McpError(f"MCP 请求写入失败：{exc}") from exc

    def notify(self, method: str, params: dict | None = None) -> None:
        payload = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._send(payload)

    def request(self, method: str, params: dict | None = None, timeout: float | None = None) -> Any:
        with self._lock:
            if self._process is None:
                raise McpError("MCP 进程未启动")
            if self._process.poll() is not None:
                raise McpError(
                    "MCP 进程已退出：" + " | ".join(self._stderr[-5:])
                )
            request_id = self._next_id
            self._next_id += 1
            payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
            if params is not None:
                payload["params"] = params
            self._send(payload)

            deadline = time.monotonic() + (timeout or self.timeout)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise McpError(f"MCP 请求超时：{method}")
                try:
                    kind, value = self._queue.get(timeout=remaining)
                except queue.Empty as exc:
                    raise McpError(f"MCP 请求超时：{method}") from exc
                if kind == "eof":
                    raise McpError(
                        "MCP 进程已退出：" + " | ".join(self._stderr[-5:])
                    )
                if kind != "message":
                    continue
                message = value
                if message.get("id") == request_id:
                    if "error" in message:
                        error = message.get("error") or {}
                        raise McpError(
                            f"MCP 错误（{method}）：{error.get('message', error)}"
                        )
                    return message.get("result")
                if "method" in message and "id" in message:
                    self._send(
                        {
                            "jsonrpc": "2.0",
                            "id": message["id"],
                            "error": {"code": -32601, "message": "Method not supported"},
                        }
                    )

    @staticmethod
    def _parse_text(text: str) -> Any:
        try:
            return json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return text

    def call_tool(self, name: str, arguments: dict, timeout: float | None = None) -> Any:
        result = self.request(
            "tools/call",
            {"name": name, "arguments": arguments},
            timeout=timeout,
        )
        if not isinstance(result, dict):
            return result
        texts = [
            item.get("text", "")
            for item in result.get("content", [])
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        text = "\n".join(texts)
        payload = self._parse_text(text) if text else result.get("structuredContent")
        if result.get("isError"):
            message = text or "MCP 工具返回错误"
            if isinstance(payload, dict):
                message = str(payload.get("message") or payload.get("error") or message)
                next_action = payload.get("nextAction")
                if next_action:
                    message = f"{message}（{next_action}）"
            raise ToolError(name, message, payload)
        if payload is None:
            payload = result.get("structuredContent")
        return payload

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.stdin:
                process.stdin.close()
            process.terminate()
            process.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.kill()
            except OSError:
                pass
        finally:
            for stream in (process.stdout, process.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass

    def stderr_tail(self) -> str:
        return "\n".join(self._stderr[-10:])

    def __enter__(self) -> "McpStdioClient":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
