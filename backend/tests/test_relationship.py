"""Relationship: affinity scoring, level mapping, reputation, suspicion."""
from __future__ import annotations

import pytest


def test_level_for_thresholds():
    from relationship_manager import level_for
    assert level_for(0) == "stranger"
    assert level_for(19) == "stranger"
    assert level_for(20) == "acquaintance"
    assert level_for(49) == "acquaintance"
    assert level_for(50) == "friend"
    assert level_for(100) == "close_friend"
    assert level_for(200) == "best_friend"
    assert level_for(9999) == "best_friend"


def test_score_delta_positive_keywords():
    from relationship_manager import score_delta
    assert score_delta("谢谢你！", "") == 2
    assert score_delta("thank you", "") == 2


def test_score_delta_negative_keywords():
    from relationship_manager import score_delta
    assert score_delta("讨厌死了", "") == -3
    assert score_delta("hate it", "") == -3


def test_score_delta_neutral():
    from relationship_manager import score_delta
    assert score_delta("今天天气怎么样", "") == 1


def test_update_floors_at_minus_50(fresh_db):
    import relationship_manager as rm
    # Hammer it with insults
    for _ in range(50):
        rm.update("npc_a", "player", "hate", "")
    score, _, _ = rm.update("npc_a", "player", "hate", "")
    assert score == -50


def test_reputation_starts_at_zero(fresh_db):
    import relationship_manager as rm
    rep = rm.get_reputation("risk_01", "player")
    # All known dimensions exist with score 0
    for v in rep.values():
        assert v == 0.0


def test_reputation_update_clamps(fresh_db):
    import relationship_manager as rm
    rm.update_reputation("risk_01", "player", {"可靠": 200.0})
    rep = rm.get_reputation("risk_01", "player")
    assert rep["可靠"] == 100.0  # capped
    rm.update_reputation("risk_01", "player", {"可靠": -500.0})
    rep = rm.get_reputation("risk_01", "player")
    assert rep["可靠"] == -100.0


def test_suspicion_clamps_to_unit(fresh_db):
    import relationship_manager as rm
    rm.update_suspicion("npc_a", "player", 200.0)
    assert rm.get_suspicion("npc_a", "player") == 100.0
    rm.update_suspicion("npc_a", "player", -500.0)
    assert rm.get_suspicion("npc_a", "player") == 0.0


def test_dims_for_known_npc():
    from relationship_manager import dims_for
    assert "可靠" in dims_for("risk_01")
    assert "合规" in dims_for("risk_01")
    # Unknown NPC falls back to default dims
    assert dims_for("unknown_npc") == ["诚信", "可靠"]
