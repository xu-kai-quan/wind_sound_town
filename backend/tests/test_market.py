"""Market: seeding, price retrieval, sentiment, single-tick step."""
from __future__ import annotations

import random


def test_seed_initial_creates_assets(fresh_db):
    import market
    n = market.seed_initial()
    assert n == len(market.SEED_ASSETS)
    # Idempotent: second call adds nothing.
    assert market.seed_initial() == 0
    assets = market.list_assets()
    assert {a["symbol"] for a in assets} == {a["symbol"] for a in market.SEED_ASSETS}


def test_get_price_known_and_unknown(fresh_db):
    import market
    market.seed_initial()
    assert market.get_price("NVDA") == 480.0
    assert market.get_price("FAKE_SYMBOL") is None


def test_sentiment_words():
    from market import sentiment_for
    assert sentiment_for("英伟达暴涨利好") > 0
    assert sentiment_for("恒生暴跌看空") < 0
    assert sentiment_for("一段不带情绪的中性描述") == 0.0
    assert sentiment_for("") == 0.0


def test_step_one_tick_keeps_price_positive(fresh_db, monkeypatch):
    import market
    market.seed_initial()

    # Force gauss noise to a large negative; price must clamp at 0.01.
    monkeypatch.setattr(random, "gauss", lambda mu, sigma: -1e9)
    out = market.step_one_tick()
    for sym, price in out.items():
        assert price >= 0.01, f"{sym} dropped below floor: {price}"


def test_step_one_tick_inserts_history_row(fresh_db):
    import market
    import storage
    market.seed_initial()
    before = storage._conn().execute("SELECT COUNT(*) AS n FROM price_tick").fetchone()["n"]
    market.step_one_tick()
    after = storage._conn().execute("SELECT COUNT(*) AS n FROM price_tick").fetchone()["n"]
    # 5 seeded assets get one new tick each, plus the seed insert row already
    # there. So delta should equal the number of seeded assets.
    assert after - before == len(market.SEED_ASSETS)


def test_history_returns_in_chronological_order(fresh_db):
    import market
    market.seed_initial()
    for _ in range(3):
        market.step_one_tick()
    rows = market.history("NVDA", limit=10)
    timestamps = [r["ts"] for r in rows]
    assert timestamps == sorted(timestamps), "history must be ascending by ts"
