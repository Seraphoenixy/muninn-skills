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

PROTOCOL_VERSION = "2025-06-18"


class DistillError(RuntimeError):
    """Base error for ygdria-knowledge-distill."""


def default_mcp_entry() -> Path | None:
    """Resolve Ygdria MCP server entry path from env or default Windows install location."""
    env_entry = os.environ.get("MUNINN_YGDRIA_MCP")
    if env_entry:
        return Path(env_entry).expanduser()
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidate = Path(local_app) / "Programs" / "@ygdriadesktop" / "resources" / "mcp" / "index.js"
        if candidate.exists():
            return candidate
    return None


class McpStdioClient:
    """Minimal self-contained MCP stdio JSON-RPC 2.0 client."""

    def __init__(self, entry: str | Path | None = None, *, timeout: float = 60.0):
        self.entry = Path(entry) if entry else None
        self.timeout = timeout
        self._proc: subprocess.Popen | None = None
        self._queue: queue.Queue = queue.Queue()
        self._stderr: list[str] = []
        self._next_id = 1
        self._lock = threading.Lock()

    def __enter__(self) -> McpStdioClient:
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def start(self) -> dict:
        if self._proc is not None:
            return {}
        entry = self.entry or default_mcp_entry()
        if entry is None or not Path(entry).exists():
            raise DistillError(
                "未找到 Ygdria MCP 入口。请设置 MUNINN_YGDRIA_MCP 或传入 --mcp-entry。"
            )
        node = shutil.which("node")
        if not node:
            raise DistillError("未找到 node。Ygdria MCP 需要 Node.js 18 或更高版本。")

        self._proc = subprocess.Popen(
            [node, str(entry)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

        init = self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "ygdria-knowledge-distill", "version": "0.1.0"},
            },
        )
        self._notify("notifications/initialized", {})
        return init

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.stdin:
                self._proc.stdin.close()
            self._proc.wait(timeout=3)
        except Exception:
            self._proc.kill()
        finally:
            self._proc = None

    def _read_stdout(self) -> None:
        assert self._proc and self._proc.stdout
        for line in self._proc.stdout:
            text = line.strip()
            if not text:
                continue
            try:
                self._queue.put(json.loads(text))
            except json.JSONDecodeError:
                continue

    def _read_stderr(self) -> None:
        assert self._proc and self._proc.stderr
        for line in self._proc.stderr:
            self._stderr.append(line.rstrip())

    def _notify(self, method: str, params: dict) -> None:
        assert self._proc and self._proc.stdin
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        self._proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    def _request(self, method: str, params: dict) -> Any:
        assert self._proc and self._proc.stdin
        with self._lock:
            req_id = self._next_id
            self._next_id += 1
            msg = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
            self._proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()

        deadline = time.monotonic() + self.timeout
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise DistillError(f"MCP 请求超时：{method}")
            try:
                resp = self._queue.get(timeout=min(rem, 0.5))
            except queue.Empty:
                if self._proc.poll() is not None:
                    err = "\n".join(self._stderr[-5:])
                    raise DistillError(f"MCP 进程已退出：{err}")
                continue
            if resp.get("id") != req_id:
                continue
            if "error" in resp:
                raise DistillError(f"MCP 错误（{method}）：{resp['error'].get('message')}")
            return resp.get("result")

    def call_tool(self, name: str, arguments: dict) -> Any:
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        if isinstance(result, dict):
            if result.get("isError"):
                texts = [c.get("text", "") for c in result.get("content", []) if isinstance(c, dict)]
                raise DistillError(f"工具调用失败（{name}）：{' '.join(texts)}")
            if "structuredContent" in result and result["structuredContent"] is not None:
                return result["structuredContent"]
            for item in result.get("content", []):
                if isinstance(item, dict) and item.get("type") == "text":
                    txt = item.get("text", "")
                    try:
                        return json.loads(txt)
                    except json.JSONDecodeError:
                        return txt
        return result


def resolve_folder_id(client: McpStdioClient, folder: str) -> str:
    """Resolve a slash-separated Ygdria tree folder path to its placementId."""
    parts = [p.strip() for p in folder.replace("\\", "/").split("/") if p.strip()]
    if not parts:
        raise DistillError("目标文件夹为空")
    roots = _all_pages(client, "list_tree_roots", {})
    node = _match_title(roots, parts[0], "根节点")
    for part in parts[1:]:
        children = _all_pages(client, "list_tree_children", {"placementId": node["placementId"]})
        node = _match_title(children, part, f"「{node.get('title')}」的子节点")
    return str(node["placementId"])


def _all_pages(client: McpStdioClient, tool: str, arguments: dict) -> list[dict]:
    items: list[dict] = []
    cursor = None
    for _ in range(50):
        params = dict(arguments)
        params.setdefault("limit", 100)
        if cursor:
            params["cursor"] = cursor
        payload = client.call_tool(tool, params)
        if isinstance(payload, list):
            items.extend(payload)
            break
        if isinstance(payload, dict):
            for key in ("items", "nodes"):
                if isinstance(payload.get(key), list):
                    items.extend(payload[key])
                    break
            cursor = payload.get("nextCursor")
            if not cursor:
                break
        else:
            break
    return items


def _match_title(nodes: list[dict], title: str, where: str) -> dict:
    exact = [n for n in nodes if str(n.get("title", "")).strip() == title]
    if not exact:
        exact = [n for n in nodes if str(n.get("title", "")).strip().lower() == title.lower()]
    if len(exact) == 1 and exact[0].get("placementId"):
        return exact[0]
    if len(exact) > 1:
        raise DistillError(f"{where}中存在多个同名节点「{title}」")
    raise DistillError(f"{where}中未找到「{title}」")
