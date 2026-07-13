"""Unit tests for Historical Conflict Resolution prompt integration."""

import pytest
from app.agents.synthesizer import AnswerSynthesizer


def test_system_prompt_contains_conflict_instructions() -> None:
    """Ensure that the synthesizer's system prompt explicitly includes the conflict resolution rule."""
    synthesizer = AnswerSynthesizer()
    sys_prompt = synthesizer._system_prompt()
    
    # Assert that conflict resolution keywords are present
    assert "nguồn mâu thuẫn" in sys_prompt
