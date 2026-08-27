"""Action Space and Tool Registry for ReAct Agent."""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from app.core.logging import get_logger

logger = get_logger("react_tools")


class ToolResult(BaseModel):
    """Result of a tool execution within the ReAct loop."""

    success: bool = True
    data: Any = None
    error: str | None = None
    summary: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_observation(self) -> str:
        """Format the result as a text observation for the ReAct context."""
        if not self.success or self.error:
            return f"Error: {self.error or 'Tool execution failed'}"
        if self.data is None:
            return "No data returned."
        if isinstance(self.data, str):
            return self.data
        if isinstance(self.data, (dict, list)):
            return json.dumps(self.data, ensure_ascii=False, indent=2)
        return str(self.data)

    def to_dict(self) -> dict[str, Any]:
        """Convert result to dictionary representation."""
        return self.model_dump()


class ToolDefinition:
    """Definition of an executable tool in the ReAct action space."""

    def __init__(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any] | None = None,
        handler: Callable[..., Any] | None = None,
    ) -> None:
        self.name = name
        self.description = description
        self.parameters = parameters if parameters is not None else {"type": "object", "properties": {}}
        self.handler = handler or (lambda **kw: None)

    def to_schema(self) -> dict[str, Any]:
        """Return the OpenAI / Gemini function calling schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    async def execute(self, **kwargs: Any) -> ToolResult:
        """Execute the tool handler safely and package output into ToolResult."""
        try:
            if inspect.iscoroutinefunction(self.handler):
                res = await self.handler(**kwargs)
            else:
                res = self.handler(**kwargs)
                if inspect.isawaitable(res):
                    res = await res
            if isinstance(res, ToolResult):
                return res
            return ToolResult(success=True, data=res)
        except Exception as exc:
            logger.error("tool_execution_failed", tool_name=self.name, error=str(exc))
            return ToolResult(success=False, error=str(exc))


class ToolRegistry:
    """Registry holding available tools for ReAct reasoning and acting."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        """Register a ToolDefinition."""
        self._tools[tool.name] = tool

    def register_tool(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any],
        handler: Callable[..., Any],
    ) -> ToolDefinition:
        """Helper to create and register a ToolDefinition."""
        tool = ToolDefinition(
            name=name,
            description=description,
            parameters=parameters,
            handler=handler,
        )
        self.register(tool)
        return tool

    def get(self, name: str) -> ToolDefinition | None:
        """Retrieve a registered tool by name."""
        return self._tools.get(name)

    def has_tool(self, name: str) -> bool:
        """Check if a tool exists in the registry."""
        return name in self._tools

    def list_tools(self) -> list[ToolDefinition]:
        """Return all registered tool definitions."""
        return list(self._tools.values())
    def get_tool_names(self) -> list[str]:
        """Return list of all registered tool names."""
        return list(self._tools.keys())


    def get_schemas(self) -> list[dict[str, Any]]:
        """Return function calling schemas for all registered tools."""
        return [tool.to_schema() for tool in self._tools.values()]

    async def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        """Execute a registered tool by name with arguments."""
        tool = self.get(tool_name)
        if tool is None:
            logger.warning("tool_not_found", tool_name=tool_name)
            return ToolResult(
                success=False,
                error=f"Tool '{tool_name}' not found in registry",
            )

        call_args: dict[str, Any] = {}
        if arguments:
            call_args.update(arguments)
        call_args.update(kwargs)

        return await tool.execute(**call_args)


# ============================================================================
# Core Tool Handlers
# ============================================================================


async def search_history_corpus(
    query: str,
    year_from: int | None = None,
    year_to: int | None = None,
    entity_filter: str | None = None,
    project_id: str | None = None,
    *,
    query_service: Any = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Search the historical corpus using semantic and keyword hybrid retrieval."""
    if query_service is None:
        from app.services.retrieval.query_service import QueryService

        query_service = QueryService()

    filters: dict[str, Any] = {}
    if year_from is not None:
        filters["year_from"] = year_from
    if year_to is not None:
        filters["year_to"] = year_to
    if entity_filter is not None:
        filters["entity_filter"] = entity_filter
    if project_id is not None:
        filters["project_id"] = project_id

    return await query_service.hybrid_search(
        query=query,
        top_k=top_k,
        filters=filters if filters else None,
    )


async def lookup_timeline_sequence(
    topic: str,
    limit: int = 10,
    *,
    timeline_service: Any = None,
    db: Any = None,
) -> list[dict[str, Any]]:
    """Retrieve chronological timeline events for a topic or entity."""
    if timeline_service is None:
        from app.services.timeline.timeline_service import TimelineService

        timeline_service = TimelineService()

    async def _fetch(session: Any) -> list[dict[str, Any]]:
        res = await timeline_service.get_events(session, search=topic, page_size=limit)
        events = res[0] if isinstance(res, tuple) else res
        out: list[dict[str, Any]] = []
        for ev in events:
            if isinstance(ev, dict):
                out.append(ev)
            else:
                out.append(
                    {
                        "id": str(getattr(ev, "id", "")),
                        "event_name": getattr(ev, "event_name", None) or getattr(ev, "title", None) or str(ev),
                        "slug": getattr(ev, "slug", None),
                        "summary": getattr(ev, "summary", None) or getattr(ev, "description", None),
                        "start_year": getattr(ev, "start_year", None) or getattr(ev, "year", None),
                        "end_year": getattr(ev, "end_year", None),
                        "period": getattr(ev, "period", None),
                        "event_type": getattr(ev, "event_type", None),
                        "importance_level": getattr(ev, "importance_level", None),
                    }
                )
        return out

    if db is not None:
        return await _fetch(db)

    from app.core.database import get_db_context

    async with get_db_context() as session:
        return await _fetch(session)


async def query_entity_relations(
    entity_name: str,
    *,
    neo4j_service: Any = None,
) -> dict[str, Any]:
    """Query knowledge graph for connections and relationships of an entity."""
    if neo4j_service is None:
        from app.services.graph.neo4j_service import Neo4jService

        neo4j_service = Neo4jService()

    from app.services.graph.neo4j_service import _slugify

    slug = _slugify(entity_name)
    try:
        res = await neo4j_service.get_neighbors(slug, depth=1)
        if isinstance(res, dict):
            return res
        return {"entity": entity_name, "slug": slug, "neighbors": res or []}
    except Exception as exc:
        logger.warning(
            "query_entity_relations_failed",
            entity=entity_name,
            slug=slug,
            error=str(exc),
        )
        return {"entity": entity_name, "slug": slug, "neighbors": [], "error": str(exc)}


async def search_external_web(
    query: str,
    *,
    web_search_service: Any = None,
) -> list[dict[str, Any]]:
    """Search external web for supplementary facts or context."""
    if web_search_service is None:
        from app.services.retrieval.web_search import WebSearchService

        web_search_service = WebSearchService()

    return await web_search_service.search(query)


async def handle_ask_clarification(
    questions: list[dict[str, Any]],
    **kwargs: Any,
) -> ToolResult:
    """Validate and format structured clarification questions for user interaction."""
    if not isinstance(questions, list) or not questions:
        return ToolResult(
            success=False,
            error="`questions` must be a non-empty list of clarification question objects.",
        )

    validated_questions: list[dict[str, Any]] = []
    for idx, q in enumerate(questions):
        if not isinstance(q, dict):
            continue

        q_id = str(q.get("id") or f"q_{idx + 1}")
        q_text = str(q.get("question") or "").strip()
        if not q_text:
            continue

        raw_options = q.get("options", [])
        validated_options: list[dict[str, str]] = []
        if isinstance(raw_options, list):
            for opt in raw_options:
                if isinstance(opt, dict):
                    lbl = str(opt.get("label", "")).strip()
                    desc = str(opt.get("description", "")).strip()
                    if lbl:
                        validated_options.append({"label": lbl, "description": desc})
                elif isinstance(opt, str) and opt.strip():
                    validated_options.append({"label": opt.strip(), "description": ""})

        recommended = q.get("recommended", 0)
        try:
            recommended_int = int(recommended)
        except (ValueError, TypeError):
            recommended_int = 0

        multi = bool(q.get("multi", False))

        validated_questions.append({
            "id": q_id,
            "question": q_text,
            "options": validated_options,
            "recommended": recommended_int,
            "multi": multi,
        })

    if not validated_questions:
        return ToolResult(
            success=False,
            error="No valid clarification questions provided.",
        )

    summary = f"Clarification requested with {len(validated_questions)} question(s)."
    return ToolResult(
        success=True,
        data={"questions": validated_questions},
        summary=summary,
        metadata={
            "is_clarification": True,
            "questions": validated_questions,
        },
    )

# ============================================================================
# Default Registry Factory
# ============================================================================


def create_default_tool_registry(
    *,
    query_service: Any = None,
    timeline_service: Any = None,
    neo4j_service: Any = None,
    web_search_service: Any = None,
    db: Any = None,
) -> ToolRegistry:
    """Create and initialize a ToolRegistry with the core ReAct tools."""
    registry = ToolRegistry()
    async def _handle_search_history(
        query: str,
        year_from: int | None = None,
        year_to: int | None = None,
        entity_filter: str | None = None,
        project_id: str | None = None,
        **kw: Any,
    ) -> list[dict[str, Any]]:
        return await search_history_corpus(
            query=query,
            year_from=year_from,
            year_to=year_to,
            entity_filter=entity_filter,
            project_id=project_id,
            query_service=query_service,
            **kw,
        )

    async def _handle_lookup_timeline(
        topic: str,
        limit: int = 10,
        **kw: Any,
    ) -> list[dict[str, Any]]:
        return await lookup_timeline_sequence(
            topic=topic,
            limit=limit,
            timeline_service=timeline_service,
            db=db,
            **kw,
        )

    async def _handle_query_entity_relations(
        entity_name: str,
        **kw: Any,
    ) -> dict[str, Any]:
        return await query_entity_relations(
            entity_name=entity_name,
            neo4j_service=neo4j_service,
            **kw,
        )

    async def _handle_search_external_web(
        query: str,
        **kw: Any,
    ) -> list[dict[str, Any]]:
        return await search_external_web(
            query=query,
            web_search_service=web_search_service,
            **kw,
        )

    async def _handle_ask_clarification(
        questions: list[dict[str, Any]],
        **kw: Any,
    ) -> ToolResult:
        return await handle_ask_clarification(questions=questions, **kw)

    # 1. search_history_corpus
    registry.register(
        ToolDefinition(
            name="search_history_corpus",
            description=(
                "Search the Vietnamese history corpus for documents and text passages "
                "using semantic vector search and BM25 hybrid retrieval, with optional "
                "year range and entity filtering."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query keywords or question to search the historical corpus.",
                    },
                    "year_from": {
                        "type": "integer",
                        "description": "Optional starting year filter (e.g. 1945).",
                    },
                    "year_to": {
                        "type": "integer",
                        "description": "Optional ending year filter (e.g. 1975).",
                    },
                    "entity_filter": {
                        "type": "string",
                        "description": "Optional entity name or category to filter or boost relevant documents.",
                    },
                    "project_id": {
                        "type": "string",
                        "description": "Runtime scope for the selected project; do not broaden it.",
                    },
                },
                "required": ["query"],
            },
            handler=_handle_search_history,
        )
    )

    # 2. lookup_timeline_sequence
    registry.register(
        ToolDefinition(
            name="lookup_timeline_sequence",
            description="Retrieve a chronological sequence of historical events related to a topic or entity.",
            parameters={
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "The historical topic, era, or entity to retrieve timeline events for.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of chronological events to return. Defaults to 10.",
                    },
                },
                "required": ["topic"],
            },
            handler=_handle_lookup_timeline,
        )
    )

    # 3. query_entity_relations
    registry.register(
        ToolDefinition(
            name="query_entity_relations",
            description="Query the knowledge graph for relationships, connections, and neighboring entities related to a historical entity.",
            parameters={
                "type": "object",
                "properties": {
                    "entity_name": {
                        "type": "string",
                        "description": "Name of the historical person, event, organization, or location.",
                    },
                },
                "required": ["entity_name"],
            },
            handler=_handle_query_entity_relations,
        )
    )

    # 4. search_external_web
    registry.register(
        ToolDefinition(
            name="search_external_web",
            description="Search the external web for supplementary historical information, international context, or facts outside the local corpus.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query to look up on the web.",
                    },
                },
                "required": ["query"],
            },
            handler=_handle_search_external_web,
        )
    )

    # 5. ask_clarification
    registry.register(
        ToolDefinition(
            name="ask_clarification",
            description=(
                "Ask the user for clarification or preferences when a query is ambiguous, broad, "
                "or requires specific choices. Returns structured questions with recommended options and an escape hatch."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "questions": {
                        "type": "array",
                        "description": "List of clarification questions to ask the user.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {
                                    "type": "string",
                                    "description": "Unique identifier for the clarification question.",
                                },
                                "question": {
                                    "type": "string",
                                    "description": "The clarification question text.",
                                },
                                "options": {
                                    "type": "array",
                                    "description": "List of candidate choices/options for the user.",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "label": {
                                                "type": "string",
                                                "description": "Short label or title of the choice.",
                                            },
                                            "description": {
                                                "type": "string",
                                                "description": "Optional detailed context or explanation for this choice.",
                                            },
                                        },
                                        "required": ["label"],
                                    },
                                },
                                "recommended": {
                                    "type": "integer",
                                    "description": "Zero-based index of the recommended default option (default 0).",
                                },
                                "multi": {
                                    "type": "boolean",
                                    "description": "Whether multiple choices can be selected (default false).",
                                },
                            },
                            "required": ["id", "question", "options"],
                        },
                    },
                },
                "required": ["questions"],
            },
            handler=_handle_ask_clarification,
        )
    )
    return registry


default_tool_registry = create_default_tool_registry()
