from pathlib import Path

from app.api.routes import query as query_routes


def test_query_route_never_logs_resolved_credential_values() -> None:
    source = Path(query_routes.__file__).read_text(encoding="utf-8")
    assert "router_key_value=router_key" not in source
