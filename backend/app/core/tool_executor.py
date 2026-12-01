from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import Any, Literal

from pydantic import BaseModel, ValidationError


Capability = Literal["read", "case_write", "sensitive_read", "external_write"]


class ToolRejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Tool:
    schema: type[BaseModel]
    run: Callable[[Any, float], dict]
    capability: Capability = "read"


@dataclass(frozen=True)
class ToolEvent:
    tool: str | None
    capability: Capability | None
    outcome: str
    elapsed_ms: float


class ToolExecutor:
    """One bounded run. Callers bind handlers and permissions outside tool arguments."""

    def __init__(self, tools: dict[str, Tool], *, deadline: float, max_calls: int,
                 allowed: frozenset[Capability] = frozenset({"read"})):
        self._tools = dict(tools)
        self._deadline = deadline
        self._max_calls = max_calls
        self._allowed = allowed
        self.calls = 0
        self.events: list[ToolEvent] = []

    def execute(self, name: str, arguments: str | dict, *, timeout: float | None = None) -> dict:
        started = monotonic()
        deadline = self._deadline if timeout is None else min(self._deadline, started + timeout)
        tool = self._tools.get(name)
        outcome = "failed"
        try:
            if self.calls >= self._max_calls or monotonic() >= deadline:
                raise ToolRejected("budget_exhausted", "The tool budget or deadline has been reached.")
            self.calls += 1
            if tool is None:
                raise ToolRejected("tool_not_allowed", "The requested tool is unavailable.")
            if tool.capability not in self._allowed:
                raise ToolRejected("confirmation_required", "This action requires a citizen request.")
            try:
                args = (tool.schema.model_validate_json(arguments, strict=True) if isinstance(arguments, str)
                        else tool.schema.model_validate(arguments, strict=True))
            except ValidationError:
                raise ToolRejected("invalid_arguments", "Tool arguments must match the declared schema.") from None
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ToolRejected("budget_exhausted", "The tool deadline has been reached.")
            result = tool.run(args, remaining)
            outcome = "rejected" if "error" in result else "completed"
            return result
        except ToolRejected as exc:
            outcome = exc.code
            raise
        finally:
            # Neither model-provided names nor argument/result contents enter this trace.
            self.events.append(ToolEvent(name if tool else None, tool.capability if tool else None,
                                         outcome, round((monotonic() - started) * 1000, 2)))
