"""Core ReAct (Reasoning + Acting) Execution Engine for HistoriAI."""

from __future__ import annotations

import asyncio
from datetime import date
import re
from typing import Any, AsyncIterator
import uuid

from app.agents.react.prompts import (
    build_react_synthesis_prompt,
    build_react_system_prompt,
)
from app.agents.react.repair import verify_and_repair_answer
from app.agents.react.state import AgentEvent, AgentScratchpad
from app.agents.react.tools import (
    ToolRegistry,
    ToolResult,
    default_tool_registry,
)
from app.core.logging import get_logger
from app.services.llm.client import BaseLLMClient, get_llm_client

logger = get_logger("react_engine")


def _has_relevant_web_evidence(query: str, data: Any) -> bool:
    """Require at least one non-generic query anchor in web evidence."""
    if not isinstance(data, list) or not data:
        return False

    from app.services.retrieval.historical_utils import normalize_vietnamese_text

    query_terms = set(re.findall(r"[a-z0-9]+", normalize_vietnamese_text(query)))
    generic_terms = {"nam", "năm", "co", "có", "vo", "vô", "dich", "đich", "ko", "khong", "không"}
    specific_terms = {term for term in query_terms if len(term) >= 3 and term not in generic_terms}
    evidence = normalize_vietnamese_text(
        " ".join(
            str(item.get("title") or item.get("document_title") or "")
            + " "
            + str(item.get("content") or "")
            for item in data
            if isinstance(item, dict)
        )
    )
    return bool(specific_terms) and any(term in evidence for term in specific_terms)


class ReActEngine:
    """Core ReAct execution engine coordinating reasoning, tool calls, and evidence synthesis.

    Attributes:
        tools: ToolRegistry containing available tools for the agent.
        max_steps: Maximum reasoning and tool-calling iterations allowed.
        timeout_seconds: Timeout per individual step / LLM call.
    """

    def __init__(
        self,
        tool_registry: ToolRegistry | None = None,
        max_steps: int = 4,
        timeout_seconds: float = 15.0,
        llm_client: BaseLLMClient | None = None,
        enable_verification: bool = True,
    ) -> None:
        """Initialize the ReAct execution engine."""
        self.tools: ToolRegistry = tool_registry if tool_registry is not None else default_tool_registry
        self.max_steps: int = max_steps
        self.timeout_seconds: float = timeout_seconds
        self._llm_client: BaseLLMClient | None = llm_client
        self.enable_verification: bool = enable_verification

    async def _execute_single_tool(
        self,
        call_id: str,
        tool_name: str,
        tool_args: dict[str, Any],
        filters: dict[str, Any] | None = None,
    ) -> tuple[str, str, ToolResult]:
        """Execute a single tool call with timeout protection and error handling.

        Args:
            call_id: Unique identifier for the tool call.
            tool_name: Name of the registered tool to invoke.
            tool_args: Dictionary of arguments for the tool.
            filters: Optional search filters to apply to history corpus searches.

        Returns:
            Tuple of (call_id, tool_name, tool_result).
        """
        try:
            call_params = dict(tool_args)
            if filters and tool_name == "search_history_corpus":
                for k, v in filters.items():
                    if k in ("year_from", "year_to", "entity_filter", "project_id") and k not in call_params:
                        call_params[k] = v

            if self.timeout_seconds > 0:
                tool_result = await asyncio.wait_for(
                    self.tools.execute(tool_name, arguments=call_params),
                    timeout=self.timeout_seconds,
                )
            else:
                tool_result = await self.tools.execute(tool_name, arguments=call_params)
        except asyncio.TimeoutError:
            logger.warning(
                "react_tool_timeout",
                tool=tool_name,
                timeout=actual_timeout if 'actual_timeout' in locals() else self.timeout_seconds,
            )
            tool_result = ToolResult(
                success=False,
                error=f"Tool '{tool_name}' timed out after {self.timeout_seconds}s",
            )
        except Exception as exc:
            logger.warning(
                "react_tool_execution_failed",
                tool=tool_name,
                error=str(exc),
            )
            tool_result = ToolResult(success=False, error=str(exc))

        return call_id, tool_name, tool_result
    async def stream_execute(
        self,
        query: str,
        session_context: dict[str, Any] | None = None,
        filters: dict[str, Any] | None = None,
        state: AgentScratchpad | None = None,
        required_tool_calls: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Stream execution events throughout the ReAct loop until final answer.

        Args:
            query: The user prompt or research question.
            session_context: Optional session metadata (e.g. session_id, user_id).
            filters: Optional search filters (e.g. year_from, year_to, entity_filter).
            state: Optional pre-existing or target AgentScratchpad instance.

        Yields:
            AgentEvent instances for thought, action, observation, final_answer, and done.
        """
        if state is None:
            state = AgentScratchpad(user_query=query, max_steps=self.max_steps)

        if session_context and "session_id" in session_context:
            state.session_id = str(session_context["session_id"])

        system_prompt = build_react_system_prompt(available_tools=self.tools.list_tools())
        if required_tool_calls:
            system_prompt += (
                "\n\n## WEB VERIFICATION POLICY:\n"
                "This request requires external web evidence. Use only facts explicitly supported by the web observation. "
                "Do not present predictions, estimates, or outdated snippets as confirmed outcomes. "
                "If the web evidence does not directly establish the requested result, say that it cannot be verified. "
                f"The system date is {date.today().isoformat()}. "
                "A source saying an event is scheduled or will happen is stale if its date has already passed; "
                "when sources conflict, prefer the source that reports the completed result and its final score. "
                "Answer the user's actual question directly after checking the web evidence."
            )
        if not state.messages:
            state.messages.append({"role": "system", "content": system_prompt})

            if session_context and "history" in session_context:
                raw_history = session_context["history"]
                formatted_history = ""
                if isinstance(raw_history, list) and raw_history:
                    turns = []
                    history_items = list(raw_history)
                    if (
                        history_items
                        and isinstance(history_items[-1], dict)
                        and history_items[-1].get("role") == "user"
                        and history_items[-1].get("content") == query
                    ):
                        history_items = history_items[:-1]

                    for item in history_items:
                        if isinstance(item, dict):
                            role = item.get("role", "user")
                            content = item.get("content", "")
                            role_label = "Người dùng" if role == "user" else "Trợ lý"
                            turns.append(f"{role_label}: {content}")
                        elif isinstance(item, str):
                            turns.append(item)
                    if turns:
                        formatted_history = "\n".join(turns)
                elif isinstance(raw_history, str) and raw_history.strip():
                    formatted_history = raw_history.strip()

                if formatted_history:
                    state.messages.append({
                        "role": "system",
                        "content": f"[LỊCH SỬ HỘI THOẠI TRƯỚC ĐÓ]:\n{formatted_history}",
                    })

            state.messages.append({"role": "user", "content": query})

        client = self._llm_client or get_llm_client()

        for required_call in required_tool_calls or []:
            tool_name = str(required_call.get("name") or "")
            tool_args = required_call.get("args") or {}
            call_id = str(required_call.get("id") or f"required_{uuid.uuid4().hex[:8]}")
            _, _, tool_result = await self._execute_single_tool(
                call_id=call_id,
                tool_name=tool_name,
                tool_args=tool_args,
                filters=filters,
            )
            state.record_action(tool_name=tool_name, tool_args=tool_args, tool_call_id=call_id)
            yield AgentEvent(type="action", tool=tool_name, args=tool_args, step=0)
            state.record_observation(tool_call_id=call_id, result=tool_result)
            yield AgentEvent(
                type="observation",
                tool=tool_name,
                summary=tool_result.summary or tool_result.error or "Required tool completed.",
                step=0,
            )
            if not tool_result.success or (
                tool_name == "search_external_web"
                and not _has_relevant_web_evidence(str(tool_args.get("query") or query), tool_result.data)
            ):
                yield AgentEvent(
                    type="error",
                    content=(
                        tool_result.error
                        or "Không tìm thấy nguồn web đủ trực tiếp để xác minh câu hỏi hiện tại."
                    ),
                    step=0,
                )
                return


        # ReAct iterative loop
        while state.can_continue():
            state.increment_step()

            try:
                tool_schemas = self.tools.get_schemas()
                if self.timeout_seconds > 0:
                    llm_response = await asyncio.wait_for(
                        client.generate_with_tools(
                            messages=state.messages,
                            tools=tool_schemas,
                            temperature=0.1,
                            system=system_prompt,
                        ),
                        timeout=self.timeout_seconds,
                    )
                else:
                    llm_response = await client.generate_with_tools(
                        messages=state.messages,
                        tools=tool_schemas,
                        temperature=0.1,
                        system=system_prompt,
                    )
            except asyncio.TimeoutError:
                logger.warning(
                    "react_step_timeout",
                    step=state.step_count,
                    timeout=self.timeout_seconds,
                )
                break
            except Exception as exc:
                logger.error(
                    "react_llm_step_failed",
                    error=str(exc),
                    step=state.step_count,
                )
                break

            # 1. Process thought
            thought = llm_response.get("thought")
            if thought:
                state.record_thought(thought)
                yield AgentEvent(
                    type="thought",
                    content=thought,
                    step=state.step_count,
                )

            # 2. Process tool calls / actions
            tool_calls = llm_response.get("tool_calls") or []
            if tool_calls:
                # Validate clarification payload before ending the run. A malformed tool call
                # must return an answer instead of leaving the UI's assistant placeholder empty.
                clarification_call = next(
                    (
                        call
                        for call in tool_calls
                        if (call.get("name") if isinstance(call, dict) else getattr(call, "name", None))
                        == "ask_clarification"
                    ),
                    None,
                )
                if clarification_call is not None:
                    c_args = (
                        clarification_call.get("args")
                        if isinstance(clarification_call, dict)
                        else getattr(clarification_call, "args", {})
                    ) or {}
                    if not isinstance(c_args, dict):
                        try:
                            c_args = json.loads(str(c_args))
                        except Exception:
                            c_args = {}

                    questions = c_args.get("questions") if isinstance(c_args, dict) else None
                    if isinstance(questions, list) and questions:
                        state.is_finished = True
                        yield AgentEvent(
                            type="clarification",
                            tool="ask_clarification",
                            args=c_args,
                            step=state.step_count,
                            trace={"thoughts": state.thoughts},
                        )
                        return

                    call_id = (
                        clarification_call.get("id")
                        if isinstance(clarification_call, dict)
                        else getattr(clarification_call, "id", None)
                    ) or f"call_{state.step_count}_{uuid.uuid4().hex[:6]}"
                    invalid_result = ToolResult(
                        success=False,
                        error="`ask_clarification` returned no questions; continue without clarification.",
                    )
                    state.record_action(
                        tool_name="ask_clarification",
                        tool_args=c_args if isinstance(c_args, dict) else {},
                        tool_call_id=call_id,
                    )
                    yield AgentEvent(
                        type="action",
                        tool="ask_clarification",
                        args=c_args if isinstance(c_args, dict) else {},
                        step=state.step_count,
                    )
                    state.record_observation(tool_call_id=call_id, result=invalid_result)
                    yield AgentEvent(
                        type="observation",
                        tool="ask_clarification",
                        summary=invalid_result.error,
                        step=state.step_count,
                    )
                    continue


                prepared_calls: list[tuple[str, str, dict[str, Any]]] = []
                for call in tool_calls:
                    call_id = call.get("id") or f"call_{state.step_count}_{uuid.uuid4().hex[:6]}"
                    tool_name = call.get("name") or ""
                    tool_args = call.get("args") or {}
                    if not isinstance(tool_args, dict):
                        try:
                            tool_args = json.loads(str(tool_args))
                        except Exception:
                            tool_args = {}

                    # Record action into message trajectory and yield action event
                    state.record_action(
                        tool_name=tool_name,
                        tool_args=tool_args,
                        tool_call_id=call_id,
                    )
                    yield AgentEvent(
                        type="action",
                        tool=tool_name,
                        args=tool_args,
                        step=state.step_count,
                    )
                    prepared_calls.append((call_id, tool_name, tool_args))

                # Execute all tool calls concurrently via asyncio.gather
                results = await asyncio.gather(
                    *[
                        self._execute_single_tool(
                            call_id=call_id,
                            tool_name=tool_name,
                            tool_args=tool_args,
                            filters=filters,
                        )
                        for call_id, tool_name, tool_args in prepared_calls
                    ]
                )

                # Ingest observation into scratchpad and yield observation event
                for call_id, tool_name, tool_result in results:
                    state.record_observation(tool_call_id=call_id, result=tool_result)

                    summary = tool_result.summary
                    if not summary:
                        if tool_result.success:
                            summary = f"Thực thi công cụ '{tool_name}' thành công."
                        else:
                            summary = f"Lỗi khi thực thi công cụ '{tool_name}': {tool_result.error}"

                    yield AgentEvent(
                        type="observation",
                        tool=tool_name,
                        summary=summary,
                        step=state.step_count,
                    )
            else:
                # No tool calls: model reached final draft answer
                content = llm_response.get("content")
                if content:
                    state.draft_answer = content
                    break
                else:
                    break
        # Finalize response synthesis if draft_answer is missing
        if not state.draft_answer:
            if state.final_answer:
                state.draft_answer = state.final_answer
            elif state.evidence_pool:
                try:
                    synth_prompt = build_react_synthesis_prompt(
                        user_query=state.user_query,
                        evidence_text=state.format_evidence_for_synthesis(),
                    )
                    if self.timeout_seconds > 0:
                        synth_timeout = max(self.timeout_seconds, 60.0)
                        synth_res = await asyncio.wait_for(
                            client.generate(synth_prompt, temperature=0.1, system=system_prompt),
                            timeout=synth_timeout,
                        )
                    else:
                        synth_res = await client.generate(synth_prompt, temperature=0.1, system=system_prompt)
                    state.draft_answer = synth_res
                except Exception as exc:
                    logger.error("react_synthesis_failed", error=str(exc))
                    # Fallback to direct question answering instead of a generic empty string
                    try:
                        fallback_direct = await client.generate(
                            f"Hãy trả lời trực tiếp câu hỏi sau bằng tiếng Việt, kết luận trước, chỉ dùng thông tin trong bằng chứng đã thu thập và không lặp ý: {state.user_query}",
                            temperature=0.1,
                            system=system_prompt,
                        )
                        state.draft_answer = fallback_direct
                    except Exception:
                        state.draft_answer = "Dựa trên các tài liệu đã thu thập trong quá trình tra cứu lịch sử."
            else:
                try:
                    if self.timeout_seconds > 0:
                        direct_res = await asyncio.wait_for(
                            client.generate(query, temperature=0.1, system=system_prompt),
                            timeout=self.timeout_seconds,
                        )
                    else:
                        direct_res = await client.generate(query, temperature=0.1, system=system_prompt)
                    state.draft_answer = direct_res
                except Exception as exc:
                    logger.error("react_fallback_generate_failed", error=str(exc))
                    state.draft_answer = "Hệ thống chưa tìm thấy thông tin phù hợp cho câu hỏi này."

        # NLI Verification and 1-pass Self-Correction
        if self.enable_verification:
            repaired_answer, repair_info = await verify_and_repair_answer(state=state, client=client)
            if repair_info.get("repaired"):
                yield AgentEvent(
                    type="repair",
                    content=repaired_answer,
                    summary="Đã tự hiệu chỉnh câu trả lời theo nguồn kiểm chứng NLI.",
                    step=state.step_count,
                    trace=repair_info,
                )
            state.finish(repaired_answer)
        else:
            state.finish(state.draft_answer or "")
        final_answer = state.final_answer or ""
        citations = state.get_citations()

        yield AgentEvent(
            type="final_answer",
            content=final_answer,
            citations=citations,
            trace={
                "steps": state.step_count,
                "thoughts": state.thoughts,
                "repair_count": state.repair_count,
            },
        )

        yield AgentEvent(
            type="done",
            content=final_answer,
            citations=citations,
        )

    async def execute(
        self,
        query: str,
        session_context: dict[str, Any] | None = None,
        filters: dict[str, Any] | None = None,
    ) -> AgentScratchpad:
        """Execute the ReAct reasoning loop to completion and return the final scratchpad.

        Args:
            query: The user prompt or research question.
            session_context: Optional session metadata.
            filters: Optional search filters.

        Returns:
            Fully populated AgentScratchpad containing messages, evidence, thoughts, and answer.
        """
        state = AgentScratchpad(user_query=query, max_steps=self.max_steps)
        async for _ in self.stream_execute(
            query=query,
            session_context=session_context,
            filters=filters,
            state=state,
        ):
            pass
        return state
