from unittest.mock import AsyncMock

from app.agents.conversation_gateway.ambiguity_gate import Candidate, PreflightDecision, decide_ambiguity


def _candidates() -> list[Candidate]:
    return [
        Candidate(
            id="bach-dang-938",
            label="938 — Ngô Quyền chống Nam Hán",
            description="Trận thủy chiến trên sông Bạch Đằng năm 938 do Ngô Quyền chỉ huy.",
            score=0.76,
        ),
        Candidate(
            id="bach-dang-981",
            label="981 — Lê Hoàn chống Tống",
            description="Trận thủy chiến trên sông Bạch Đằng năm 981 do Lê Hoàn chỉ huy.",
            score=0.74,
        ),
        Candidate(
            id="bach-dang-1288",
            label="1288 — Trần Quốc Tuấn chống Nguyên-Mông",
            description="Trận thủy chiến trên sông Bạch Đằng năm 1288 do Trần Quốc Tuấn chỉ huy.",
            score=0.73,
        ),
    ]


def test_clarifies_when_singular_request_has_close_event_candidates() -> None:
    decision = decide_ambiguity(
        "trận Bạch Đằng diễn biến thế nào",
        "factoid",
        _candidates(),
        family_label="Bạch Đằng",
    )
    assert decision.action == "clarify"
    assert decision.question == "Bạn muốn tìm hiểu trường hợp nào của Bạch Đằng?"
    assert [option["id"] for option in decision.options] == [
        "bach-dang-938",
        "bach-dang-981",
        "bach-dang-1288",
        "all",
    ]


def test_answers_all_candidates_for_overview_request() -> None:
    decision = decide_ambiguity("kể về Bạch Đằng đi", "synthesis", _candidates())

    assert decision.action == "answer_all"
    assert "938" in decision.enriched_query
    assert "981" in decision.enriched_query
    assert "1288" in decision.enriched_query



class _SemanticEmbedder:
    async def embed_async(self, texts):
        vectors = []
        for text in texts:
            if text == "query without the literal entity name":
                vectors.append([1.0, 0.0])
            elif "Bạch Đằng" in text and "938" not in text and "981" not in text and "1288" not in text:
                vectors.append([1.0, 0.0])
            elif "938" in text:
                vectors.append([0.9, 0.1])
            elif "981" in text:
                vectors.append([0.88, 0.12])
            else:
                vectors.append([0.86, 0.14])
        return vectors


async def test_resolves_candidates_from_semantic_similarity() -> None:
    from app.agents.conversation_gateway.ambiguity_gate import resolve_semantic_candidates

    resolved = await resolve_semantic_candidates(
        "query without the literal entity name",
        embedder=_SemanticEmbedder(),
    )

    assert resolved is not None
    assert resolved.family_label == "Bạch Đằng"
    assert [candidate.id for candidate in resolved.candidates] == [
        "bach-dang-938",
        "bach-dang-981",
        "bach-dang-1288",
    ]

def test_proceeds_when_one_candidate_is_semantically_dominant() -> None:
    candidates = _candidates()
    candidates[0] = Candidate(
        id=candidates[0].id,
        label=candidates[0].label,
        description=candidates[0].description,
        score=0.91,
    )

    decision = decide_ambiguity("trận Bạch Đằng của Ngô Quyền", "factoid", candidates)

    assert decision.action == "proceed"
    assert decision.enriched_query is None


async def test_react_stream_emits_structured_clarification_before_agent(monkeypatch) -> None:
    from app.agents.orchestrator import AgentOrchestrator

    decision = PreflightDecision(
        action="clarify",
        reason="close_competing_candidates",
        question="Bạn muốn tìm hiểu trường hợp nào của Bạch Đằng?",
        options=[{"id": "bach-dang-938", "label": "938 — Ngô Quyền chống Nam Hán"}],
    )
    monkeypatch.setattr(
        "app.agents.orchestrator._assess_react_query",
        AsyncMock(return_value=decision),
    )

    events = []
    async for event in AgentOrchestrator(enable_safety=False).answer_stream("trận Bạch Đằng", mode="react", db=None):
        events.append(event)

    assert [event["type"] for event in events] == ["stage", "clarification", "trace", "done"]
    assert events[1]["data"]["questions"][0]["options"][0]["id"] == "bach-dang-938"


async def test_react_stream_forces_web_tool_for_current_query(monkeypatch) -> None:
    from app.agents.orchestrator import AgentOrchestrator

    decision = PreflightDecision(
        action="web_required",
        reason="explicit_current_year",
        web_query="World Cup năm 2026",
    )
    captured = {}

    monkeypatch.setattr(
        "app.agents.orchestrator._assess_react_query",
        AsyncMock(return_value=decision),
    )

    async def fake_react_stream(self, **kwargs):
        captured["required_tool_calls"] = kwargs["required_tool_calls"]
        yield {"type": "done"}

    monkeypatch.setattr(AgentOrchestrator, "run_react_agent_stream", fake_react_stream)

    events = []
    async for event in AgentOrchestrator(enable_safety=False).answer_stream("World Cup năm 2026", mode="react", db=None):
        events.append(event)

    assert captured["required_tool_calls"] == [
        {
            "id": "required_web_search",
            "name": "search_external_web",
            "args": {"query": "World Cup năm 2026"},
        }
    ]
    assert events[0] == {"type": "stage", "stage": "classifying"}


async def test_react_engine_executes_required_tool_before_llm(monkeypatch) -> None:
    from app.agents.react.engine import ReActEngine
    from app.agents.react.tools import ToolRegistry

    registry = ToolRegistry()
    calls = []
    captured = {}

    async def web_search(query):
        calls.append(query)
        return [{"title": "World Cup 2026", "content": "Verified web result"}]

    registry.register_tool(
        "search_external_web",
        "Search the web.",
        {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        web_search,
    )

    class FinalLLM:
        async def generate_with_tools(self, **kwargs):
            captured["system"] = kwargs["system"]
            return {"thought": "Use the verified result.", "tool_calls": [], "content": "Verified answer."}

    engine = ReActEngine(tool_registry=registry, llm_client=FinalLLM(), enable_verification=False)
    events = []
    async for event in engine.stream_execute(
        "World Cup năm 2026",
        required_tool_calls=[{"name": "search_external_web", "args": {"query": "World Cup năm 2026"}}],
    ):
        events.append(event)

    assert calls == ["World Cup năm 2026"]
    assert [event.type for event in events[:3]] == ["action", "observation", "thought"]
    assert "The system date is" in captured["system"]
    assert "A source saying an event is scheduled" in captured["system"]


async def test_react_engine_stops_when_required_web_tool_fails() -> None:
    from app.agents.react.engine import ReActEngine
    from app.agents.react.tools import ToolRegistry

    class UnusedLLM:
        async def generate_with_tools(self, **kwargs):
            raise AssertionError("LLM must not run after required web failure")

    engine = ReActEngine(tool_registry=ToolRegistry(), llm_client=UnusedLLM(), enable_verification=False)
    events = []
    async for event in engine.stream_execute(
        "World Cup năm 2026",
        required_tool_calls=[{"name": "search_external_web", "args": {"query": "World Cup năm 2026"}}],
    ):
        events.append(event)

    assert [event.type for event in events] == ["action", "observation", "error"]


async def test_react_engine_rejects_irrelevant_required_web_results() -> None:
    from app.agents.react.engine import ReActEngine
    from app.agents.react.tools import ToolRegistry

    registry = ToolRegistry()

    async def web_search(query):
        return [{"title": "Unrelated article", "content": "A general article without the requested subject."}]

    registry.register_tool(
        "search_external_web",
        "Search the web.",
        {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        web_search,
    )

    class UnusedLLM:
        async def generate_with_tools(self, **kwargs):
            raise AssertionError("LLM must not synthesize from irrelevant web evidence")

    engine = ReActEngine(tool_registry=registry, llm_client=UnusedLLM(), enable_verification=False)
    events = []
    async for event in engine.stream_execute(
        "Messi vô địch World Cup 2026?",
        required_tool_calls=[{"name": "search_external_web", "args": {"query": "Messi World Cup 2026"}}],
    ):
        events.append(event)

    assert [event.type for event in events] == ["action", "observation", "error"]
