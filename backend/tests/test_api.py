"""HTTP integration tests via FastAPI TestClient.

We bypass the @app.on_event("startup") hook by manually seeding what each
test needs — the startup hook fires too many tick coroutines for unit tests.
"""
from __future__ import annotations

import pytest


@pytest.fixture
def client(fresh_db, stub_llm):
    """Build a TestClient against a fresh app, with deps seeded."""
    from fastapi.testclient import TestClient
    import market
    import portfolio
    import options
    import futures
    import identity
    import rumor_graph
    import state_manager
    from main import app

    market.seed_initial()
    portfolio.init_wallet("player")
    options.seed_initial()
    futures.seed_initial()
    identity.seed_attitudes()
    rumor_graph.seed_initial(list(state_manager.NPC_REGISTRY.values()))

    return TestClient(app)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_list_npcs(client):
    r = client.get("/npcs")
    assert r.status_code == 200
    npcs = r.json()
    assert len(npcs) >= 9  # at least the 9 originals; project has 12
    ids = {n["npc_id"] for n in npcs}
    assert "mentor_01" in ids
    assert "risk_01" in ids


def test_list_assets(client):
    r = client.get("/assets")
    assert r.status_code == 200
    assets = r.json()
    symbols = {a["symbol"] for a in assets}
    assert {"NVDA", "TSLA", "ETH", "HSI", "GOLD"} <= symbols


def test_portfolio_initial_state(client):
    r = client.get("/portfolio")
    assert r.status_code == 200
    p = r.json()
    assert p["cash"] > 0
    assert p["positions"] == []


def test_spot_order_buy(client, monkeypatch):
    import market
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0 if sym == "NVDA" else None)
    r = client.post("/spot/order", json={
        "symbol": "NVDA", "side": "buy", "qty": 5,
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["fill_price"] == 100.0
    assert body["is_first_buy"] is True


def test_spot_order_invalid_symbol_returns_400(client):
    r = client.post("/spot/order", json={
        "symbol": "NOT_A_SYMBOL", "side": "buy", "qty": 1,
    })
    assert r.status_code == 400


def test_spot_margin_blocked_at_L1(client):
    r = client.post("/spot/order", json={
        "symbol": "NVDA", "side": "buy", "qty": 1, "leverage": 2.0,
    })
    assert r.status_code == 403  # GateError → 403
    assert "L2" in r.json()["detail"]


def test_options_chain(client):
    r = client.get("/options/chain")
    assert r.status_code == 200
    chain = r.json()
    assert len(chain) > 0
    sample = chain[0]
    for key in ("id", "symbol", "opt_type", "strike", "expiry_ts"):
        assert key in sample


def test_options_chain_filtered_by_symbol(client):
    r = client.get("/options/chain?symbol=NVDA")
    assert r.status_code == 200
    chain = r.json()
    assert all(c["symbol"] == "NVDA" for c in chain)


def test_options_buy_blocked_below_L5(client):
    """L1 player should be gated out of options purchases."""
    r = client.get("/options/chain?symbol=NVDA")
    cid = r.json()[0]["id"]
    r2 = client.post("/options/buy", json={"contract_id": cid, "qty": 1})
    assert r2.status_code == 403


def test_identity_options_lists_four(client):
    r = client.get("/identity/options")
    assert r.status_code == 200
    opts = r.json()
    ids = {o["id"] for o in opts}
    assert ids == {"auditor", "kol", "intern", "true_self"}


def test_identity_choose_then_current(client):
    r = client.post("/identity/choose", json={"identity": "intern"})
    assert r.status_code == 200
    cur = client.get("/identity/current").json()
    assert cur["identity"] == "intern"


def test_identity_choose_invalid_returns_400(client):
    r = client.post("/identity/choose", json={"identity": "spy"})
    assert r.status_code == 400


def test_dialogue_uses_stubbed_llm(client, stub_llm):
    stub_llm.set_reply("（陈守拙）你好，有什么想问的？")
    r = client.post("/dialogue", json={
        "npc_id": "mentor_01", "message": "你好",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["npc_id"] == "mentor_01"
    assert "陈守拙" in body["reply"]


def test_dialogue_unknown_npc_returns_404(client):
    r = client.post("/dialogue", json={
        "npc_id": "ghost_007", "message": "hi",
    })
    assert r.status_code == 404


def test_eavesdrop_returns_a_belief(client):
    r = client.post("/eavesdrop", json={"npc_id": "mentor_01"})
    assert r.status_code == 200
    body = r.json()
    # Either has a belief or returned empty (NPC may not be belief origin)
    assert "rumor_id" in body


def test_rumors_list(client):
    r = client.get("/rumors")
    assert r.status_code == 200
    assert len(r.json()) >= 5


def test_level_starts_at_L1(client):
    r = client.get("/level")
    assert r.status_code == 200
    assert r.json()["level"] == "L1"


def test_knowledge_list_empty_at_start(client):
    r = client.get("/knowledge")
    assert r.status_code == 200
    assert r.json() == []
