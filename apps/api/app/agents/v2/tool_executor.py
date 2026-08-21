"""Budgeted, timeout-safe parallel execution for deterministic tools."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from time import perf_counter
from typing import Any

from app.agents.v2.budgets import TOOL_TIMEOUT_SECONDS

ToolHandler = Callable[[dict[str, Any]], Awaitable[list[dict[str, Any]]]]


class ToolExecutor:
    def __init__(
        self,
        tools: dict[str, ToolHandler],
        *,
        timeout_seconds: dict[str, float] | None = None,
        max_concurrency: int = 3,
    ) -> None:
        self._tools = tools
        self._timeouts = timeout_seconds or TOOL_TIMEOUT_SECONDS
        self._semaphore = asyncio.Semaphore(max_concurrency)

    async def _execute_one(self, call: dict[str, Any]) -> dict[str, Any]:
        started = perf_counter()
        tool_name = str(call.get("tool_name", ""))
        handler = self._tools.get(tool_name)
        if handler is None:
            return self._result(call, "error", [], started, "invalid_tool")
        try:
            async with self._semaphore:
                data = await asyncio.wait_for(
                    handler(dict(call.get("arguments") or {})),
                    timeout=self._timeouts.get(tool_name, 4.0),
                )
            return self._result(call, "success" if data else "empty", data, started, None)
        except TimeoutError:
            return self._result(call, "timeout", [], started, "tool_timeout")
        except Exception as exc:
            return self._result(call, "error", [], started, type(exc).__name__)

    @staticmethod
    def _result(call, status, data, started, error_code):
        return {
            "call_id": str(call.get("call_id", "")),
            "tool_name": str(call.get("tool_name", "")),
            "status": status,
            "data": data,
            "duration_ms": int((perf_counter() - started) * 1000),
            "error_code": error_code,
        }

    async def execute(self, calls: list[dict[str, Any]], *, remaining_budget: int) -> list[dict[str, Any]]:
        accepted = calls[: max(remaining_budget, 0)]
        if not accepted:
            return []
        return list(await asyncio.gather(*(self._execute_one(call) for call in accepted)))
