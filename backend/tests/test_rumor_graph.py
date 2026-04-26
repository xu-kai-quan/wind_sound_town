"""Rumor graph: seeding, belief absorption, batch adjustment, broadcast."""
from __future__ import annotations

import pytest


def test_seed_initial_creates_rumors(fresh_db):
    import rumor_graph
    import state_manager
    npcs = list(state_manager.NPC_REGISTRY.values())
    n = rumor_graph.seed_initial(npcs)
    assert n == len(rumor_graph.SEED_RUMORS)
    # Idempotent
    assert rumor_graph.seed_initial(npcs) == 0
    rumors = rumor_graph.list_all_rumors()
    assert len(rumors) == n
    # Each rumor has at least one believer (the origin NPC)
    for r in rumors:
        assert len(r["believers"]) >= 1


def test_seed_initial_with_no_npcs_returns_zero(fresh_db):
    import rumor_graph
    assert rumor_graph.seed_initial([]) == 0


def test_pick_strongest_belief_returns_highest_score(fresh_db):
    import rumor_graph
    import state_manager
    npcs = list(state_manager.NPC_REGISTRY.values())
    rumor_graph.seed_initial(npcs)
    # Find an NPC who has at least one belief, then check pick returns it
    rumors = rumor_graph.list_all_rumors()
    origin = rumors[0]["origin_npc"]
    belief = rumor_graph.pick_strongest_belief(origin)
    assert belief is not None
    assert 0.0 <= float(belief["score"]) <= 1.0


def test_absorb_creates_belief_for_new_listener(fresh_db, monkeypatch):
    import rumor_graph
    import state_manager
    # Skip vector indexing (which would import qdrant)
    import memory
    monkeypatch.setattr(memory, "index_rumor", lambda *a, **k: False)

    npcs = list(state_manager.NPC_REGISTRY.values())
    rumor_graph.seed_initial(npcs)
    rumor_id = rumor_graph.SEED_RUMORS[0]["id"]
    listener = "intern_01"

    new_score = rumor_graph.absorb(listener, rumor_id, "新变体声明", speaker_score=0.8)
    assert 0.0 <= new_score <= 1.0
    beliefs = rumor_graph.list_npc_beliefs(listener)
    assert any(b["rumor_id"] == rumor_id for b in beliefs)


def test_absorb_clamps_to_unit_interval(fresh_db, monkeypatch):
    import rumor_graph
    import state_manager
    import memory
    monkeypatch.setattr(memory, "index_rumor", lambda *a, **k: False)

    npcs = list(state_manager.NPC_REGISTRY.values())
    rumor_graph.seed_initial(npcs)
    rumor_id = rumor_graph.SEED_RUMORS[0]["id"]

    score = rumor_graph.absorb("intern_01", rumor_id, "claim", speaker_score=999.0)
    assert score <= 1.0
    score = rumor_graph.absorb("intern_01", rumor_id, "claim", speaker_score=-999.0)
    assert score >= 0.0


def test_batch_adjust_belief_multiplies_score(fresh_db):
    import rumor_graph
    import state_manager
    npcs = list(state_manager.NPC_REGISTRY.values())
    rumor_graph.seed_initial(npcs)
    rumor_ids = [r["id"] for r in rumor_graph.SEED_RUMORS]
    # All seeded believers start at 0.9; multiplying by 0.5 should give 0.45
    n = rumor_graph.batch_adjust_belief(rumor_ids, 0.5)
    assert n >= len(rumor_ids)
    rumors = rumor_graph.list_all_rumors()
    for r in rumors:
        for b in r["believers"]:
            assert b["score"] <= 0.9


def test_batch_adjust_clamps_above_one(fresh_db):
    import rumor_graph
    import state_manager
    npcs = list(state_manager.NPC_REGISTRY.values())
    rumor_graph.seed_initial(npcs)
    rumor_ids = [r["id"] for r in rumor_graph.SEED_RUMORS]
    rumor_graph.batch_adjust_belief(rumor_ids, 100.0)
    for r in rumor_graph.list_all_rumors():
        for b in r["believers"]:
            assert b["score"] <= 1.0


def test_player_broadcast_falls_back_when_llm_fails(fresh_db, monkeypatch):
    import rumor_graph
    import state_manager
    import agents
    npcs = list(state_manager.NPC_REGISTRY.values())
    rumor_graph.seed_initial(npcs)
    rumor_id = rumor_graph.SEED_RUMORS[0]["id"]

    def boom(*a, **k):
        raise RuntimeError("network down")
    monkeypatch.setattr(agents._llm, "chat", boom)

    out = rumor_graph.player_broadcast("intern_01", rumor_id)
    assert out is not None
    # Fallback bumps prev_score by +0.2 (capped at 1.0)
    assert out["new_score"] <= 1.0
    assert out["new_score"] >= out["prev_score"]


def test_player_broadcast_parses_llm_score(fresh_db, monkeypatch):
    import rumor_graph
    import state_manager
    import agents
    npcs = list(state_manager.NPC_REGISTRY.values())
    rumor_graph.seed_initial(npcs)
    rumor_id = rumor_graph.SEED_RUMORS[0]["id"]

    monkeypatch.setattr(agents._llm, "chat", lambda *a, **k: "0.42")
    out = rumor_graph.player_broadcast("intern_01", rumor_id)
    assert out["new_score"] == pytest.approx(0.42)


def test_player_broadcast_unknown_rumor_returns_none(fresh_db):
    import rumor_graph
    import state_manager
    npcs = list(state_manager.NPC_REGISTRY.values())
    rumor_graph.seed_initial(npcs)
    assert rumor_graph.player_broadcast("intern_01", "rmr_NONEXISTENT") is None
