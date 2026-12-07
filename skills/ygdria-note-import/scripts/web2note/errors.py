from __future__ import annotations


class MuninnError(RuntimeError):
    """Base error with a stable process exit code."""

    exit_code = 2


class ConfigError(MuninnError):
    exit_code = 2


class FetchError(MuninnError):
    exit_code = 3


class ExtractionError(MuninnError):
    exit_code = 3


class TranslationError(MuninnError):
    exit_code = 4


class GateError(MuninnError):
    exit_code = 4


class StateError(MuninnError):
    exit_code = 5


class McpError(MuninnError):
    exit_code = 5


class ToolError(McpError):
    def __init__(self, tool: str, message: str, payload: object | None = None):
        super().__init__(message)
        self.tool = tool
        self.payload = payload


class ImageError(MuninnError):
    exit_code = 5


class WriteError(MuninnError):
    exit_code = 5
