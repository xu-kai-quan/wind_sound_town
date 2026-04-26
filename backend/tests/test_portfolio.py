"""Portfolio: spot orders, average price, realized PnL, margin, liquidation."""
from __future__ import annotations

import pytest


def _seed(fresh_db):
    import market
    import portfolio
    market.seed_initial()
    portfolio.init_wallet("player")


def test_init_wallet_starts_with_initial_cash(fresh_db):
    _seed(fresh_db)
    import portfolio
    from config import settings
    assert portfolio.get_wallet("player")["cash"] == settings.initial_cash


def test_buy_then_sell_realizes_pnl(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    # Lock NVDA to a deterministic price
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0 if sym == "NVDA" else None)

    r1 = portfolio.place_order("player", "NVDA", "buy", 10)
    assert r1["is_first_buy"] is True
    assert r1["fill_price"] == 100.0

    # Now lift price
    monkeypatch.setattr(market, "get_price", lambda sym: 110.0 if sym == "NVDA" else None)

    r2 = portfolio.place_order("player", "NVDA", "sell", 10)
    assert r2["is_first_sell"] is True
    assert r2["realized_pnl"] == pytest.approx(100.0)  # (110-100) * 10


def test_buy_increments_average_price_correctly(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0)
    portfolio.place_order("player", "NVDA", "buy", 10)
    monkeypatch.setattr(market, "get_price", lambda sym: 200.0)
    res = portfolio.place_order("player", "NVDA", "buy", 10)
    # avg = (10*100 + 10*200) / 20 = 150
    assert res["position"]["avg_price"] == pytest.approx(150.0)


def test_invalid_side_raises(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0)
    with pytest.raises(ValueError, match="invalid side"):
        portfolio.place_order("player", "NVDA", "hold", 1)


def test_negative_qty_raises(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0)
    with pytest.raises(ValueError, match="qty must be positive"):
        portfolio.place_order("player", "NVDA", "buy", -1)


def test_unknown_symbol_raises(fresh_db, monkeypatch):
    _seed(fresh_db)
    import portfolio
    with pytest.raises(ValueError, match="unknown symbol"):
        portfolio.place_order("player", "ZZZ_DOES_NOT_EXIST", "buy", 1)


def test_oversell_raises(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0)
    portfolio.place_order("player", "NVDA", "buy", 5)
    with pytest.raises(ValueError, match="insufficient position"):
        portfolio.place_order("player", "NVDA", "sell", 10)


def test_leverage_above_max_raises(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    from config import settings
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0)
    with pytest.raises(ValueError, match="leverage must be in"):
        portfolio.place_order("player", "NVDA", "buy", 1, leverage=settings.max_leverage + 0.1)


def test_margin_buy_borrows_and_records_maintenance(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    from config import settings
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0)
    res = portfolio.place_order("player", "NVDA", "buy", 10, leverage=2.0)
    assert res["is_margin"] is True
    notional = 1000.0  # 10 * 100
    expected_borrowed = notional - notional / 2.0  # 500
    expected_maint = notional * settings.maintenance_margin_ratio
    assert res["position"]["borrowed"] == pytest.approx(expected_borrowed)
    # Maintenance margin lives in the row, fetch it back
    pos = portfolio.get_positions("player")[0]
    assert pos["maintenance_margin"] == pytest.approx(expected_maint)


def test_force_liquidate_zero_position_returns_zero(fresh_db, monkeypatch):
    _seed(fresh_db)
    import portfolio
    out = portfolio.force_liquidate("player", "NVDA")
    assert out["qty_closed"] == 0.0


def test_force_liquidate_repays_borrowed(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0)
    portfolio.place_order("player", "NVDA", "buy", 10, leverage=2.0)
    # Crash the price → equity below maintenance
    monkeypatch.setattr(market, "get_price", lambda sym: 40.0)
    out = portfolio.force_liquidate("player", "NVDA")
    assert out["qty_closed"] == 10
    assert out["fill_price"] == 40.0
    # Position is gone
    assert portfolio.get_positions("player") == []


def test_check_liquidations_fires_when_equity_below_maintenance(fresh_db, monkeypatch):
    _seed(fresh_db)
    import market
    import portfolio
    monkeypatch.setattr(market, "get_price", lambda sym: 100.0)
    portfolio.place_order("player", "NVDA", "buy", 10, leverage=2.0)
    # Put price low enough that equity (qty*price - borrowed) < maintenance
    monkeypatch.setattr(market, "get_price", lambda sym: 30.0)
    triggered = portfolio.check_liquidations("player")
    assert len(triggered) == 1
    assert triggered[0]["symbol"] == "NVDA"
