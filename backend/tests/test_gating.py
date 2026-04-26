"""Difficulty gating: level transitions and require_* gates."""
from __future__ import annotations

import time

import pytest


def _record_trade(side: str = "buy", n: int = 1):
    import storage
    c = storage._conn()
    for _ in range(n):
        c.execute(
            "INSERT INTO trade(player_id, symbol, side, qty, price, ts) VALUES (?, ?, ?, ?, ?, ?)",
            ("player", "NVDA", side, 1.0, 100.0, time.time()),
        )


def test_default_level_is_L1(fresh_db):
    import gating
    assert gating.current_level("player") == "L1"


def test_L2_requires_ten_trades(fresh_db):
    import gating
    _record_trade(n=9)
    assert gating.current_level("player") == "L1"
    _record_trade(n=1)
    assert gating.current_level("player") == "L2"


def test_L3_requires_a_liquidation(fresh_db):
    import gating
    _record_trade(n=10)
    assert gating.current_level("player") == "L2"
    _record_trade(side="liquidate", n=1)
    assert gating.current_level("player") == "L3"


def test_L4_requires_sim_grad_count(fresh_db):
    import gating
    import storage
    _record_trade(n=10)
    _record_trade(side="liquidate", n=1)
    storage._conn().execute(
        "INSERT INTO sim_wallet(player_id, cash, grad_count) VALUES (?, ?, ?)",
        ("player", 50000.0, 5),
    )
    assert gating.current_level("player") == "L4"


def test_require_spot_margin_at_L1_raises(fresh_db):
    import gating
    with pytest.raises(gating.GateError):
        gating.require_spot_margin("player")


def test_require_spot_margin_at_L2_passes(fresh_db):
    import gating
    _record_trade(n=10)
    gating.require_spot_margin("player")  # no raise


def test_require_futures_real_at_L3_raises(fresh_db):
    import gating
    _record_trade(n=10)
    _record_trade(side="liquidate", n=1)
    assert gating.current_level("player") == "L3"
    with pytest.raises(gating.GateError):
        gating.require_futures_real("player")


def test_status_dict_contains_unlocked_flags(fresh_db):
    import gating
    s = gating.status("player")
    assert s["level"] == "L1"
    assert s["unlocked"]["spot"] is True
    assert s["unlocked"]["spot_margin"] is False
    assert s["unlocked"]["options_long"] is False
