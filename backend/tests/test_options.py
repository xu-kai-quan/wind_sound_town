"""Options: Black-Scholes price/Greeks, seeding, contract retrieval.

These tests pin down the *direction* and *sign* of the Greeks. Per DESIGN.md
§9 rule 7: "希腊字母方向必须对，否则教学反作用."
"""
from __future__ import annotations

import pytest


def test_call_delta_in_unit_range_and_positive():
    from options import black_scholes
    res = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="call")
    assert 0.0 < res["delta"] < 1.0


def test_put_delta_in_negative_unit_range():
    from options import black_scholes
    res = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="put")
    assert -1.0 < res["delta"] < 0.0


def test_gamma_positive_for_both_call_and_put():
    from options import black_scholes
    c = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="call")
    p = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="put")
    assert c["gamma"] > 0
    assert p["gamma"] > 0


def test_theta_negative_for_long_atm_options():
    from options import black_scholes
    c = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="call")
    p = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="put")
    # Long ATM options decay in value as time passes → theta should be negative.
    assert c["theta"] < 0
    assert p["theta"] < 0


def test_vega_positive():
    from options import black_scholes
    c = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="call")
    assert c["vega"] > 0


def test_call_intrinsic_when_itm():
    from options import black_scholes
    res = black_scholes(spot=110, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="call")
    assert res["intrinsic"] == pytest.approx(10.0)
    assert res["mid_price"] >= res["intrinsic"]  # never below intrinsic


def test_put_intrinsic_when_itm():
    from options import black_scholes
    res = black_scholes(spot=90, strike=100, t_years=0.25, iv=0.3, r=0.03, opt_type="put")
    assert res["intrinsic"] == pytest.approx(10.0)
    assert res["mid_price"] >= res["intrinsic"]


def test_zero_time_returns_intrinsic_only():
    from options import black_scholes
    res = black_scholes(spot=110, strike=100, t_years=0, iv=0.3, r=0.03, opt_type="call")
    assert res["mid_price"] == pytest.approx(10.0)
    assert res["time_value"] == 0.0
    assert res["theta"] == 0.0


def test_zero_iv_returns_zero_greeks():
    from options import black_scholes
    res = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.0, r=0.03, opt_type="call")
    assert res["gamma"] == 0.0
    assert res["vega"] == 0.0


def test_higher_iv_gives_higher_call_price():
    from options import black_scholes
    low = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.20, r=0.03, opt_type="call")
    high = black_scholes(spot=100, strike=100, t_years=0.25, iv=0.50, r=0.03, opt_type="call")
    assert high["mid_price"] > low["mid_price"]


def test_higher_strike_lowers_call_value():
    from options import black_scholes
    low_strike = black_scholes(spot=100, strike=90, t_years=0.25, iv=0.3, r=0.03, opt_type="call")
    high_strike = black_scholes(spot=100, strike=110, t_years=0.25, iv=0.3, r=0.03, opt_type="call")
    assert low_strike["mid_price"] > high_strike["mid_price"]


def test_seed_initial_creates_chain(fresh_db):
    import market
    import options
    market.seed_initial()
    n = options.seed_initial()
    # 5 strikes × 2 types × N assets
    assert n == len(options.STRIKE_PCTS) * 2 * len(market.SEED_ASSETS)
    chain = options.list_chain()
    assert len(chain) == n


def test_seed_initial_idempotent(fresh_db):
    import market
    import options
    market.seed_initial()
    options.seed_initial()
    assert options.seed_initial() == 0
