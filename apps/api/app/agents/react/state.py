"""ReAct Agent State, Working Memory, and Event Model."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Literal

from app.agents.react.tools import ToolResult

MAX_OBSERVATION_CHARS = 1200


def _compute_content_hash(text: str) -> str:
    """Compute normalized SHA-256 hash for deduplicating text content."""
    normalized = " ".join(text.strip().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


EventType = Literal[
    "thought",
    "action",
    "observation",
    "token",
    "citations",
    "repair",
    "clarification",
    "final_answer",
    "done",
]


@dataclass
class AgentEvent:
    """Event emitted during ReAct agent reasoning and execution loop.

    Attributes:
        type: Event classification ("thought", "action", "observation", "token", "citations", "repair", "done").
        content: Text content or message payload.
        tool: Name of the tool invoked (for "action" and "observation").
        args: Tool call arguments (for "action").
        summary: Short human-readable summary of the step.
        step: Current execution step / iteration counter.
        citations: List of structured source citations (for "citations" or "done").
        trace: Optional telemetry or debug metadata.
    """

    type: EventType | str
    content: str | None = None
    tool: str | None = None
    args: dict[str, Any] | None = None
    summary: str | None = None
    step: int = 0
    citations: list[dict[str, Any]] | None = None
    trace: dict[str, Any] | None = None

    def to_dict(self, exclude_none: bool = False) -> dict[str, Any]:
        """Convert event to dictionary representation."""
        res: dict[str, Any] = {
            "type": self.type,
            "content": self.content,
            "tool": self.tool,
            "args": self.args,
            "summary": self.summary,
            "step": self.step,
            "citations": self.citations,
            "trace": self.trace,
        }
        if exclude_none:
            return {k: v for k, v in res.items() if v is not None}
        return res

    def to_sse_data(self) -> str:
        """Format event payload as JSON for Server-Sent Events."""
        return json.dumps(self.to_dict(exclude_none=True), ensure_ascii=False)


@dataclass
class AgentScratchpad:
    """Working memory and state tracker for a single ReAct reasoning loop.

    Maintains the full conversation trajectory, collected evidence pool,
    intermediate thoughts, steps budget, and answer synthesis state.

    Attributes:
        user_query: The original question or research prompt.
        session_id: Optional tracking identifier for the conversation session.
        messages: Sequence of OpenAI/Gemini compatible message dictionaries.
        evidence_pool: Cumulative dictionary mapping chunk_id -> chunk dictionary.
        thoughts: List of intermediate reasoning thoughts emitted by the model.
        step_count: Current step iteration index (0-indexed or 1-indexed).
        max_steps: Hard budget limit on reasoning/action iterations (default 4).
        draft_answer: Interim synthesized response before verification/repair.
        final_answer: Grounded response produced by the agent.
        is_finished: Whether the agent has concluded its reasoning loop.
        repair_count: Number of hallucination/citation repair attempts made.
    """

    user_query: str
    session_id: str | None = None
    messages: list[dict[str, Any]] = field(default_factory=list)
    evidence_pool: dict[str, dict[str, Any]] = field(default_factory=dict)
    thoughts: list[str] = field(default_factory=list)
    step_count: int = 0
    max_steps: int = 4
    draft_answer: str | None = None
    final_answer: str | None = None
    is_finished: bool = False
    repair_count: int = 0

    def record_thought(self, thought: str) -> None:
        """Record an intermediate reasoning thought and update message history."""
        self.thoughts.append(thought)
        self.messages.append({
            "role": "assistant",
            "content": thought,
        })

    def record_action(
        self,
        tool_name: str,
        tool_args: dict[str, Any],
        tool_call_id: str | None = None,
    ) -> None:
        """Record an action / tool call in the message trajectory."""
        call_id = tool_call_id or f"call_{len(self.messages) + 1}"
        self.messages.append({
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": tool_name,
                        "arguments": json.dumps(tool_args, ensure_ascii=False),
                    },
                }
            ],
        })

    def record_observation(self, tool_call_id: str, result: ToolResult) -> None:
        """Ingest evidence chunks from tool execution and append tool response message."""
        # 1. Ingest chunks into evidence pool with deduplication
        if result.success and result.data is not None:
            self._ingest_data_to_evidence_pool(result.data)

        # 2. Append tool observation message (pruned if exceeding MAX_OBSERVATION_CHARS)
        observation_text = result.to_observation() if hasattr(result, "to_observation") else str(result)
        if len(observation_text) > MAX_OBSERVATION_CHARS:
            observation_text = (
                observation_text[:MAX_OBSERVATION_CHARS]
                + "\n... [Đã lược bớt phần dư thừa]"
            )

        self.messages.append({
            "role": "tool",
            "tool_call_id": tool_call_id,
            "content": observation_text,
        })

    def _ingest_data_to_evidence_pool(self, data: Any) -> None:
        """Helper to extract and normalize evidence items into evidence_pool."""
        if isinstance(data, list):
            for item in data:
                self._ingest_single_item(item)
        elif isinstance(data, dict):
            # If dict contains nested list of chunks or results
            if "chunks" in data and isinstance(data["chunks"], list):
                for item in data["chunks"]:
                    self._ingest_single_item(item)
            elif "results" in data and isinstance(data["results"], list):
                for item in data["results"]:
                    self._ingest_single_item(item)
            else:
                self._ingest_single_item(data)
        elif isinstance(data, str) and data.strip():
            self._ingest_single_item(data)

    def _ingest_single_item(self, item: Any) -> None:
        """Ingest a single dictionary or string item into evidence_pool with deduplication."""
        if isinstance(item, dict):
            # 1. Determine explicit chunk ID if present
            raw_cid = (
                item.get("chunk_id")
                or item.get("id")
                or item.get("doc_id")
                or item.get("document_id")
                or item.get("event_id")
            )
            cid = str(raw_cid) if raw_cid is not None else None

            # 2. Check if chunk_id already exists in evidence_pool
            if cid and cid in self.evidence_pool:
                return

            # 3. Extract content for content-hash deduplication
            content = str(
                item.get("content")
                or item.get("text")
                or item.get("snippet")
                or item.get("excerpt")
                or ""
            ).strip()

            if not content:
                content = json.dumps(item, ensure_ascii=False).strip()

            c_hash = _compute_content_hash(content)
            for existing in self.evidence_pool.values():
                existing_content = str(
                    existing.get("content")
                    or existing.get("text")
                    or existing.get("snippet")
                    or existing.get("excerpt")
                    or ""
                ).strip()
                if not existing_content:
                    existing_content = json.dumps(existing, ensure_ascii=False).strip()
                if existing_content and _compute_content_hash(existing_content) == c_hash:
                    return

            # 4. Generate ID if not provided
            if not cid:
                cid = f"chunk_{len(self.evidence_pool) + 1}"

            item_copy = dict(item)
            item_copy.setdefault("chunk_id", cid)
            self.evidence_pool[cid] = item_copy

        elif isinstance(item, str) and item.strip():
            text = item.strip()
            c_hash = _compute_content_hash(text)
            for existing in self.evidence_pool.values():
                existing_content = str(
                    existing.get("content")
                    or existing.get("text")
                    or existing.get("snippet")
                    or existing.get("excerpt")
                    or ""
                ).strip()
                if existing_content and _compute_content_hash(existing_content) == c_hash:
                    return

            cid = f"chunk_{len(self.evidence_pool) + 1}"
            self.evidence_pool[cid] = {
                "chunk_id": cid,
                "content": text,
                "document_title": "Tài liệu không tiêu đề",
            }
    def get_citations(self) -> list[dict[str, Any]]:
        """Format accumulated evidence into a structured citation list with [S1], [S2] tags."""
        citations: list[dict[str, Any]] = []
        for idx, (chunk_id, chunk) in enumerate(self.evidence_pool.items(), start=1):
            tag = f"[S{idx}]"
            title = (
                chunk.get("document_title")
                or chunk.get("title")
                or chunk.get("entity")
                or "Tài liệu không tiêu đề"
            )
            url = chunk.get("source_url") or chunk.get("url") or ""
            section = chunk.get("section_title") or chunk.get("section") or ""
            content = (
                chunk.get("content")
                or chunk.get("text")
                or chunk.get("snippet")
                or chunk.get("excerpt")
                or ""
            )
            excerpt = str(content)[:200].strip() if content else ""
            score = chunk.get("rerank_score", chunk.get("score", 0.0))

            citations.append({
                "source_index": idx,
                "tag": tag,
                "chunk_id": chunk_id,
                "id": chunk_id,
                "document_id": str(chunk.get("document_id") or ""),
                "document_title": title,
                "title": title,
                "source_url": url,
                "url": url,
                "section_title": section,
                "excerpt": excerpt,
                "content": str(content),
                "score": score,
                "metadata": chunk.get("metadata", {}),
            })
        return citations

    def format_evidence_for_synthesis(self) -> str:
        """Format all accumulated evidence chunks into labeled blocks for LLM prompt context."""
        citations = self.get_citations()
        if not citations:
            return ""

        blocks: list[str] = []
        for cit in citations:
            tag = cit["tag"]
            title = cit["title"]
            section = cit["section_title"]
            url = cit["url"]
            content = cit["content"]

            parts = [f"{tag}"]
            if title:
                parts.append(f"Tiêu đề: {title}")
            if section:
                parts.append(f"Mục: {section}")
            if url:
                parts.append(f"URL: {url}")
            parts.append(f"Văn bản: {content}")
            blocks.append("\n".join(parts))

        return "\n\n".join(blocks)

    def can_continue(self) -> bool:
        """Check if agent can proceed to next step within budget."""
        return not self.is_finished and self.step_count < self.max_steps

    def increment_step(self) -> int:
        """Increment step counter and return new value."""
        self.step_count += 1
        return self.step_count

    def increment_repair(self) -> int:
        """Increment repair counter and return new value."""
        self.repair_count += 1
        return self.repair_count

    def finish(self, final_answer: str) -> None:
        """Mark reasoning loop finished with final answer."""
        self.final_answer = final_answer
        self.is_finished = True

    def to_dict(self) -> dict[str, Any]:
        """Convert scratchpad state to dictionary."""
        return {
            "user_query": self.user_query,
            "session_id": self.session_id,
            "messages": self.messages,
            "evidence_count": len(self.evidence_pool),
            "thoughts": self.thoughts,
            "step_count": self.step_count,
            "max_steps": self.max_steps,
            "draft_answer": self.draft_answer,
            "final_answer": self.final_answer,
            "is_finished": self.is_finished,
            "repair_count": self.repair_count,
            "citations": self.get_citations(),
        }

    def get_token_estimate(self) -> int:
        """Provide a quick character/token estimate for working memory.

        Uses the standard heuristic of ~4 characters per token across
        the conversation messages, user query, thoughts, and evidence pool.
        """
        total_chars = len(self.user_query)
        if self.draft_answer:
            total_chars += len(self.draft_answer)
        if self.final_answer:
            total_chars += len(self.final_answer)

        for thought in self.thoughts:
            total_chars += len(thought)

        for msg in self.messages:
            content = msg.get("content")
            if isinstance(content, str):
                total_chars += len(content)
            if "tool_calls" in msg and isinstance(msg["tool_calls"], list):
                for tc in msg["tool_calls"]:
                    func = tc.get("function", {})
                    total_chars += len(str(func.get("name", ""))) + len(str(func.get("arguments", "")))

        for chunk in self.evidence_pool.values():
            chunk_content = str(
                chunk.get("content")
                or chunk.get("text")
                or chunk.get("snippet")
                or chunk.get("excerpt")
                or ""
            )
            total_chars += len(chunk_content)

        return max(1, total_chars // 4) if total_chars > 0 else 0
