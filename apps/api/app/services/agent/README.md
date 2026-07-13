# Agent support services

Used by the V2 orchestrator:

| Module | Role |
|--------|------|
| `safety/` | Kill-switch, budgets, tool I/O filters |
| `safety_integration.py` | Session safety facade for orchestrator |
| `workflows/out_of_scope.py` | Standard out-of-domain refusal |

Agent graph logic lives in `app/agents/v2/`, not here.
