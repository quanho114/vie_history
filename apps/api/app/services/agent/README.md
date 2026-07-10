# Agent Services

Support services used by the Agentic RAG workflow.

Main responsibilities:

- `tool_registry.py`: stable planner tool names and graph node mapping.
- `query_analyzer.py`, `planner.py`, `tool_selector.py`: query analysis and
  planning helpers.
- `historical_reasoning_engine.py`: causal and historical reasoning support.
- `workflows/`: lightweight deterministic workflows used by non-LangGraph paths
  and tests.
- `safety/`: runtime safety wrappers and anomaly controls.

The primary LangGraph execution loop lives in `apps/api/app/agents/agent_graph.py`.
Keep this directory focused on reusable services, not API response assembly.

