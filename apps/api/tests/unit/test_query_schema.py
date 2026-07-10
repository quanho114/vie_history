from pydantic import ValidationError

from app.schemas.query import QueryRequest


def test_query_request_accepts_single_character_greeting() -> None:
    request = QueryRequest(query="ê")

    assert request.query == "ê"


def test_query_request_rejects_blank_query() -> None:
    try:
        QueryRequest(query=" ")
    except ValidationError as exc:
        assert "at least 1 character" in str(exc)
    else:
        raise AssertionError("blank query should be rejected")
