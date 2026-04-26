"""European Call/Put options with simplified Black-Scholes pricing + Greeks.

This module is for *teaching*. Math correctness on Greeks direction matters more
than absolute precision. We use stdlib `math` for portability (no scipy).

MVP-5b adds:
- Seller side (write call/put with margin)
- Naked option seller liquidation
- Long/Short Straddle combo detection
"""
import math
import time
from collections import defaultdict
from typing import Literal, Optional

from config import settings
from logger import get_logger
import market
import storage


log = get_logger()

OptType = Literal["call", "put"]
Side = Literal["long", "short"]
SECONDS_PER_YEAR = 365 * 24 * 3600
SECONDS_PER_DAY = 24 * 3600


# 5 strike levels relative to spot at creation
STRIKE_PCTS = [0.90, 0.95, 1.00, 1.05, 1.10]


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def black_scholes(spot: float, strike: float, t_years: float, iv: float, r: float, opt_type: OptType) -> dict:
    if spot <= 0 or strike <= 0 or iv <= 0:
        return _zero_greeks(spot, strike, opt_type)
    if t_years <= 0:
        intrinsic = max(0.0, spot - strike) if opt_type == "call" else max(0.0, strike - spot)
        return {
            "mid_price": intrinsic, "delta": 1.0 if opt_type == "call" and spot > strike else (
                -1.0 if opt_type == "put" and spot < strike else 0.0
            ),
            "gamma": 0.0, "theta": 0.0, "vega": 0.0, "iv": iv,
            "intrinsic": intrinsic, "time_value": 0.0,
        }
    sqrt_t = math.sqrt(t_years)
    d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * t_years) / (iv * sqrt_t)
    d2 = d1 - iv * sqrt_t
    nd1 = _norm_cdf(d1)
    nd2 = _norm_cdf(d2)
    npd1 = _norm_pdf(d1)
    discount = math.exp(-r * t_years)
    if opt_type == "call":
        price = spot * nd1 - strike * discount * nd2
        delta = nd1
        theta = (-spot * npd1 * iv / (2 * sqrt_t) - r * strike * discount * nd2) / 365.0
        intrinsic = max(0.0, spot - strike)
    else:
        price = strike * discount * (1 - nd2) - spot * (1 - nd1)
        delta = nd1 - 1.0
        theta = (-spot * npd1 * iv / (2 * sqrt_t) + r * strike * discount * (1 - nd2)) / 365.0
        intrinsic = max(0.0, strike - spot)
    gamma = npd1 / (spot * iv * sqrt_t)
    vega = spot * npd1 * sqrt_t / 100.0
    return {
        "mid_price": max(intrinsic, price),
        "delta": delta, "gamma": gamma, "theta": theta, "vega": vega,
        "iv": iv, "intrinsic": intrinsic, "time_value": max(0.0, price - intrinsic),
    }


def _zero_greeks(spot: float, strike: float, opt_type: OptType) -> dict:
    intrinsic = max(0.0, spot - strike) if opt_type == "call" else max(0.0, strike - spot)
    return {"mid_price": intrinsic, "delta": 0.0, "gamma": 0.0, "theta": 0.0,
            "vega": 0.0, "iv": 0.0, "intrinsic": intrinsic, "time_value": 0.0}


def _months_label(ts: float) -> str:
    return time.strftime("%y%m", time.localtime(ts))


def seed_initial() -> int:
    c = storage._conn()
    rows = c.execute("SELECT symbol, price FROM asset").fetchall()
    now = time.time()
    expiry = now + settings.options_expiry_days * SECONDS_PER_DAY
    n_added = 0
    for r in rows:
        symbol = r["symbol"]
        spot = float(r["price"])
        for pct in STRIKE_PCTS:
            strike = round(spot * pct, 2)
            for opt_type in ("call", "put"):
                cid = f"{symbol}-{_months_label(expiry)}-{int(strike*100)}-{opt_type[0].upper()}"
                existing = c.execute("SELECT 1 FROM option_contract WHERE id=?", (cid,)).fetchone()
                if existing:
                    continue
                c.execute(
                    """INSERT INTO option_contract(id, symbol, opt_type, strike, expiry_ts, iv, created_ts)
                         VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (cid, symbol, opt_type, strike, expiry, settings.options_default_iv, now),
                )
                n_added += 1
    c.commit()
    return n_added


def list_chain(symbol: Optional[str] = None) -> list[dict]:
    sql = "SELECT * FROM option_contract WHERE expiry_ts > ?"
    args: tuple = (time.time(),)
    if symbol:
        sql += " AND symbol=?"
        args = (time.time(), symbol)
    sql += " ORDER BY symbol, opt_type, strike"
    rows = storage._conn().execute(sql, args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        spot = market.get_price(d["symbol"]) or 0.0
        t_years = max(0.0, (d["expiry_ts"] - time.time()) / SECONDS_PER_YEAR)
        bs = black_scholes(spot, float(d["strike"]), t_years, float(d["iv"]),
                           settings.options_risk_free_rate, d["opt_type"])
        d["spot"] = spot
        d["days_to_expiry"] = max(0.0, (d["expiry_ts"] - time.time()) / SECONDS_PER_DAY)
        d.update(bs)
        out.append(d)
    return out


def get_contract(contract_id: str) -> Optional[dict]:
    row = storage._conn().execute("SELECT * FROM option_contract WHERE id=?", (contract_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    spot = market.get_price(d["symbol"]) or 0.0
    t_years = max(0.0, (d["expiry_ts"] - time.time()) / SECONDS_PER_YEAR)
    bs = black_scholes(spot, float(d["strike"]), t_years, float(d["iv"]),
                       settings.options_risk_free_rate, d["opt_type"])
    d["spot"] = spot
    d["days_to_expiry"] = max(0.0, (d["expiry_ts"] - time.time()) / SECONDS_PER_DAY)
    d.update(bs)
    return d


def _seller_margin(spot: float, strike: float, premium: float, opt_type: str) -> float:
    """OCC-style simplified margin for naked option write.

    margin = max(0.2 × strike - OTM_amount, 0.1 × strike) + premium

    OTM amount: distance the option is currently out-of-the-money. The deeper
    OTM, the lower the required margin (less risky). At ATM and ITM, the floor
    of 10% × strike kicks in.
    """
    if opt_type == "call":
        otm = max(0.0, strike - spot)
    else:
        otm = max(0.0, spot - strike)
    base = strike * settings.options_seller_margin_ratio
    floor_amt = strike * settings.options_seller_min_floor
    return max(base - otm, floor_amt) + premium


def _get_position(player_id: str, contract_id: str) -> Optional[dict]:
    row = storage._conn().execute(
        "SELECT * FROM option_position WHERE player_id=? AND contract_id=?",
        (player_id, contract_id),
    ).fetchone()
    return dict(row) if row else None


def buy(player_id: str, contract_id: str, qty: float, side: str = "long") -> dict:
    """Open or add to an option position.

    side="long":  Pay premium, accumulate long position (current behavior).
    side="short": Collect premium, lock seller margin, accumulate short position.
    """
    if side not in ("long", "short"):
        raise ValueError(f"invalid side: {side}")
    if qty <= 0:
        raise ValueError("qty must be positive")
    contract = get_contract(contract_id)
    if not contract:
        raise ValueError(f"unknown contract: {contract_id}")
    if contract["expiry_ts"] <= time.time():
        raise ValueError(f"contract expired: {contract_id}")
    premium = contract["mid_price"]
    if premium <= 0:
        raise ValueError("invalid premium")

    c = storage._conn()
    wallet_row = c.execute("SELECT cash FROM wallet WHERE player_id=?", (player_id,)).fetchone()
    cash = float(wallet_row["cash"]) if wallet_row else 0.0

    pos = _get_position(player_id, contract_id)
    if pos and pos.get("side", "long") != side:
        raise ValueError(
            f"already have a {pos['side']} position on {contract_id}; close it first"
        )

    if side == "long":
        cost = premium * qty
        if cost > cash:
            raise ValueError(f"insufficient cash: need {cost:.2f}, have {cash:.2f}")
        if pos:
            new_qty = float(pos["qty"]) + qty
            new_avg = (float(pos["qty"]) * float(pos["avg_premium"]) + qty * premium) / new_qty
            new_margin = float(pos.get("seller_margin", 0.0))
        else:
            new_qty, new_avg, new_margin = qty, premium, 0.0
        cash -= cost
        cash_delta = -cost
    else:  # short
        per_unit_margin = _seller_margin(
            contract["spot"], float(contract["strike"]), premium, contract["opt_type"]
        )
        added_margin = per_unit_margin * qty
        proceeds = premium * qty
        # Seller receives premium but must lock margin from cash. Net cash impact:
        # cash += premium*qty - margin*qty (in our simplified model, margin
        # comes out of cash). For typical OTM put, margin ~ 0.1*strike + premium,
        # so net is negative.
        if added_margin > cash + proceeds:
            raise ValueError(
                f"insufficient margin to write: need {added_margin:.2f}, "
                f"premium {proceeds:.2f}, cash {cash:.2f}"
            )
        if pos:
            new_qty = float(pos["qty"]) + qty
            new_avg = (float(pos["qty"]) * float(pos["avg_premium"]) + qty * premium) / new_qty
            new_margin = float(pos.get("seller_margin", 0.0)) + added_margin
        else:
            new_qty, new_avg, new_margin = qty, premium, added_margin
        cash += proceeds - added_margin
        cash_delta = proceeds - added_margin

    if pos:
        c.execute(
            """UPDATE option_position SET qty=?, avg_premium=?, side=?, seller_margin=?
                 WHERE player_id=? AND contract_id=?""",
            (new_qty, new_avg, side, new_margin, player_id, contract_id),
        )
    else:
        c.execute(
            """INSERT INTO option_position(player_id, contract_id, qty, avg_premium, opened_ts, side, seller_margin)
                 VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (player_id, contract_id, qty, premium, time.time(), side, new_margin),
        )
    c.execute("UPDATE wallet SET cash=? WHERE player_id=?", (cash, player_id))
    c.commit()
    log.info(
        "OPT %s %s %s qty=%g premium=%.4f cash_delta=%+.2f margin=%.2f",
        "WRITE" if side == "short" else "BUY", player_id, contract_id, qty, premium, cash_delta, new_margin,
    )
    return {
        "contract_id": contract_id, "side": side, "qty": new_qty, "avg_premium": new_avg,
        "premium_paid": premium, "cost": premium * qty, "cash_after": cash,
        "seller_margin": new_margin,
        "greeks": {k: contract[k] for k in ("delta", "gamma", "theta", "vega", "iv")},
    }


def close(player_id: str, contract_id: str, qty: float) -> dict:
    """Close part or all of an option position. Works for both long and short.

    For long: sell back at current premium. PnL = (current - avg) × qty.
    For short: buy back at current premium, release margin. PnL = (avg - current) × qty.
    """
    pos = _get_position(player_id, contract_id)
    if not pos:
        raise ValueError(f"no position on {contract_id}")
    side = pos.get("side", "long")
    cur_qty = float(pos["qty"])
    if qty <= 0 or qty > cur_qty:
        raise ValueError(f"qty must be in (0, {cur_qty}]")
    contract = get_contract(contract_id)
    if not contract:
        raise ValueError("contract gone")
    premium = contract["mid_price"]
    avg = float(pos["avg_premium"])
    seller_margin = float(pos.get("seller_margin", 0.0))

    c = storage._conn()
    cash_row = c.execute("SELECT cash FROM wallet WHERE player_id=?", (player_id,)).fetchone()
    cash = float(cash_row["cash"]) if cash_row else 0.0

    if side == "long":
        proceeds = premium * qty
        realized_pnl = (premium - avg) * qty
        cash += proceeds
        new_margin = 0.0
    else:  # short: buy back, release margin
        cost = premium * qty
        realized_pnl = (avg - premium) * qty
        ratio = qty / cur_qty
        released_margin = seller_margin * ratio
        cash += released_margin - cost
        new_margin = seller_margin - released_margin

    new_qty = cur_qty - qty
    if new_qty <= 0:
        c.execute("DELETE FROM option_position WHERE player_id=? AND contract_id=?",
                  (player_id, contract_id))
    else:
        c.execute(
            "UPDATE option_position SET qty=?, seller_margin=? WHERE player_id=? AND contract_id=?",
            (new_qty, new_margin, player_id, contract_id),
        )
    c.execute("UPDATE wallet SET cash=? WHERE player_id=?", (cash, player_id))
    c.commit()
    log.info(
        "OPT CLOSE %s %s %s qty=%g premium=%.4f pnl=%+.2f", side, player_id, contract_id, qty, premium, realized_pnl,
    )
    return {
        "contract_id": contract_id, "side": side, "qty_closed": qty, "fill_premium": premium,
        "realized_pnl": realized_pnl, "cash_after": cash, "remaining_qty": new_qty,
    }


def _force_close_short(pos: dict) -> dict:
    """Internal: close a short position at current price, regardless of cost/loss."""
    cid = pos["contract_id"]
    qty = float(pos["qty"])
    return close(pos["player_id"], cid, qty)


def check_seller_liquidations(player_id: str = "player") -> list[dict]:
    """Liquidate naked short positions whose floating loss exceeds margin × liq_ratio."""
    rows = storage._conn().execute(
        "SELECT * FROM option_position WHERE player_id=? AND qty > 0 AND side='short'",
        (player_id,),
    ).fetchall()
    triggered: list[dict] = []
    for r in rows:
        contract = get_contract(r["contract_id"])
        if not contract:
            continue
        qty = float(r["qty"])
        avg = float(r["avg_premium"])
        margin = float(r["seller_margin"])
        cur_premium = contract["mid_price"]
        # short PnL = (avg - cur) × qty; loss when negative
        unrealized_pnl = (avg - cur_premium) * qty
        loss_threshold = -margin * settings.options_seller_liq_ratio
        if unrealized_pnl < loss_threshold:
            log.warning(
                "OPT SELLER LIQ %s %s pnl=%+.2f margin=%.2f threshold=%.2f",
                player_id, r["contract_id"], unrealized_pnl, margin, loss_threshold,
            )
            result = close(player_id, r["contract_id"], qty)
            result["liquidated"] = True
            triggered.append(result)
    return triggered


def list_positions(player_id: str = "player") -> list[dict]:
    rows = storage._conn().execute(
        "SELECT * FROM option_position WHERE player_id=? AND qty > 0", (player_id,),
    ).fetchall()
    out = []
    for r in rows:
        contract = get_contract(r["contract_id"])
        if not contract:
            continue
        cur_premium = contract["mid_price"]
        side = r["side"] if "side" in r.keys() else "long"
        qty = float(r["qty"])
        avg = float(r["avg_premium"])
        # PnL: long = (cur - avg) × qty;  short = (avg - cur) × qty
        if side == "short":
            unrealized = (avg - cur_premium) * qty
            seller_margin = float(r["seller_margin"]) if "seller_margin" in r.keys() else 0.0
        else:
            unrealized = (cur_premium - avg) * qty
            seller_margin = 0.0
        out.append({
            "contract_id": r["contract_id"], "symbol": contract["symbol"],
            "opt_type": contract["opt_type"], "strike": contract["strike"],
            "side": side,
            "qty": qty, "avg_premium": avg,
            "current_premium": cur_premium, "unrealized_pnl": unrealized,
            "seller_margin": seller_margin,
            "days_to_expiry": contract["days_to_expiry"],
            "delta": contract["delta"], "gamma": contract["gamma"],
            "theta": contract["theta"], "vega": contract["vega"],
            "iv": contract["iv"], "intrinsic": contract["intrinsic"],
            "time_value": contract["time_value"],
        })
    return out


def total_seller_margin(player_id: str = "player") -> float:
    row = storage._conn().execute(
        "SELECT COALESCE(SUM(seller_margin), 0) AS m FROM option_position "
        "WHERE player_id=? AND qty > 0 AND side='short'",
        (player_id,),
    ).fetchone()
    return float(row["m"]) if row else 0.0


def detect_combos(player_id: str = "player") -> list[dict]:
    """Identify Long/Short Straddle: same (symbol, expiry, strike) with one call and one put on the same side."""
    positions = list_positions(player_id)
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for p in positions:
        # 同一行权价 + 同到期日（用 days_to_expiry 取整）
        key = (p["symbol"], float(p["strike"]), int(round(p["days_to_expiry"])))
        grouped[key].append(p)
    combos: list[dict] = []
    for (symbol, strike, d2e), legs in grouped.items():
        if len(legs) != 2:
            continue
        types = sorted(p["opt_type"] for p in legs)
        sides = {p["side"] for p in legs}
        if types != ["call", "put"]:
            continue
        if len(sides) != 1:
            continue   # 多空混合不算 straddle
        the_side = legs[0]["side"]
        combo_type = "long_straddle" if the_side == "long" else "short_straddle"
        combos.append({
            "combo_type": combo_type,
            "symbol": symbol,
            "strike": strike,
            "days_to_expiry": d2e,
            "legs": [p["contract_id"] for p in legs],
            "total_premium": sum(p["avg_premium"] * p["qty"] for p in legs),
            "current_value": sum(p["current_premium"] * p["qty"] for p in legs),
            "unrealized_pnl": sum(p["unrealized_pnl"] for p in legs),
        })
    return combos
