"""Fixed MCP error codes (01-interfaces.md §5, C33).

Errors reach the model as {"error": "<code>"} and nothing else: request content is never
echoed, because error text is an injection channel back into a model.
"""

from typing import Literal

ErrorCode = Literal[
    "E_AUTH",
    "E_AUDIENCE",
    "E_SCOPE",
    "E_NOT_FOUND",
    "E_INVALID_ARGS",
    "E_RANGE",
    "E_PAUSED",
    "E_RATE",
    "E_INTERNAL",
]


class ToolError(Exception):
    """Raised inside a tool to return one fixed code. Carries no message by design."""

    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code)
        self.code: ErrorCode = code


def error_body(code: ErrorCode) -> dict[str, str]:
    return {"error": code}
