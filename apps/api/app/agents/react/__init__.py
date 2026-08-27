"""ReAct (Reasoning + Acting) Agent Action Space, Tools, and State."""

from __future__ import annotations

from app.agents.react.state import (
    AgentEvent,
    AgentScratchpad,
    EventType,
)
from app.agents.react.repair import verify_and_repair_answer
from app.agents.react.engine import ReActEngine
from app.agents.react.tools import (
    ToolDefinition,
    ToolRegistry,
    ToolResult,
    create_default_tool_registry,
    default_tool_registry,
    handle_ask_clarification,
    lookup_timeline_sequence,
    query_entity_relations,
    search_external_web,
    search_history_corpus,
)
from app.agents.react.prompts import (
    HISTORIAI_PERSONA,
    REACT_CLARIFICATION_GUIDELINES,
    REACT_REASONING_GUIDELINES,
    REACT_STOP_VS_TOOL_GUIDELINES,
    REACT_ZERO_HALLUCINATION_RULES,
    build_react_repair_prompt,
    build_react_synthesis_prompt,
    build_react_system_prompt,
    format_evidence_blocks,
)

__all__ = [
    "AgentEvent",
    "AgentScratchpad",
    "EventType",
    "ReActEngine",
    "ToolDefinition",
    "ToolRegistry",
    "ToolResult",
    "create_default_tool_registry",
    "default_tool_registry",
    "handle_ask_clarification",
    "lookup_timeline_sequence",
    "query_entity_relations",
    "search_external_web",
    "search_history_corpus",
    "HISTORIAI_PERSONA",
    "REACT_CLARIFICATION_GUIDELINES",
    "REACT_REASONING_GUIDELINES",
    "REACT_STOP_VS_TOOL_GUIDELINES",
    "REACT_ZERO_HALLUCINATION_RULES",
    "build_react_synthesis_prompt",
    "build_react_system_prompt",
    "format_evidence_blocks",
    "verify_and_repair_answer",
]
