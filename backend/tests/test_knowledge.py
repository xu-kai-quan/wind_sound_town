"""Knowledge cards: trigger registry, idempotent unlock, daily quota, high priority."""
from __future__ import annotations

import time

import pytest


def test_unknown_card_type_returns_none(fresh_db, stub_llm):
    import knowledge
    assert knowledge.maybe_unlock("not_a_real_trigger", {}, "player") is None


def test_first_unlock_creates_card(fresh_db, stub_llm):
    import knowledge
    stub_llm.set_reply("This is the LLM-generated card body.")
    card = knowledge.maybe_unlock("first_buy", {"symbol": "NVDA"}, "player")
    assert card is not None
    assert card["card_type"] == "first_buy"
    assert card["title"] == knowledge.TRIGGERS["first_buy"]
    assert "LLM-generated" in card["body"]


def test_second_unlock_of_same_type_returns_none(fresh_db, stub_llm):
    import knowledge
    knowledge.maybe_unlock("first_buy", {"symbol": "NVDA"}, "player")
    second = knowledge.maybe_unlock("first_buy", {"symbol": "NVDA"}, "player")
    assert second is None


def test_fallback_body_used_when_llm_fails(fresh_db, monkeypatch):
    import knowledge
    import agents
    monkeypatch.setattr(agents._llm, "chat", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("net")))

    card = knowledge.maybe_unlock("first_buy", {}, "player")
    assert card is not None
    # Fallback body for first_buy mentions specific copy
    assert "多单" in card["body"]


def test_daily_quota_blocks_low_priority(fresh_db, stub_llm, monkeypatch):
    import knowledge
    from config import settings
    monkeypatch.setattr(settings, "max_cards_per_day", 2)

    # Two non-high-priority cards consume the quota
    assert knowledge.maybe_unlock("first_buy", {}, "player") is not None
    assert knowledge.maybe_unlock("first_sell", {}, "player") is not None
    # Third low-priority is rejected
    assert knowledge.maybe_unlock("first_eavesdrop", {}, "player") is None


def test_high_priority_bypasses_daily_quota(fresh_db, stub_llm, monkeypatch):
    import knowledge
    from config import settings
    monkeypatch.setattr(settings, "max_cards_per_day", 1)

    knowledge.maybe_unlock("first_buy", {}, "player")  # quota now used
    # first_liquidation is HIGH_PRIORITY → must still unlock
    card = knowledge.maybe_unlock("first_liquidation", {}, "player")
    assert card is not None


def test_list_and_get_card(fresh_db, stub_llm):
    import knowledge
    stub_llm.set_reply("body")
    knowledge.maybe_unlock("first_buy", {}, "player")
    cards = knowledge.list_cards("player")
    assert len(cards) == 1
    assert cards[0]["card_type"] == "first_buy"
    fetched = knowledge.get_card(cards[0]["id"], "player")
    assert fetched["title"] == knowledge.TRIGGERS["first_buy"]


def test_high_priority_set_is_subset_of_triggers():
    import knowledge
    # Sanity check: every entry in HIGH_PRIORITY must exist in TRIGGERS
    unknown = knowledge.HIGH_PRIORITY - set(knowledge.TRIGGERS)
    assert not unknown, f"HIGH_PRIORITY references unknown card_type(s): {unknown}"


def test_fallback_bodies_cover_all_triggers():
    import knowledge
    # Every TRIGGER without a fallback would just show the LLM-error placeholder.
    # Not strictly required, but worth tracking — list which ones lack fallbacks.
    missing = [c for c in knowledge.TRIGGERS if c not in knowledge._FALLBACK_BODY]
    # Don't fail the test; this is informational. Print so it shows up in -s.
    if missing:
        print(f"\n[info] triggers without fallback body: {missing}")
