"""Quant strategy cards: player picks a card + params, backend ticks decisions.

Cards (MVP-6):
- grid:        网格交易（震荡市友好）
- mean_revert: 均值回归（统计套利风格）
- trend:       趋势动量（突破跟随）

期权卖方推到 MVP-6b。
"""
import json
import math
import time
from typing import Any, Optional

from config import settings
from logger import get_logger
import market
import storage


log = get_logger()


CARDS: dict[str, dict] = {
    "grid": {
        "name": "网格交易",
        "blurb": "在你设的上下限之间画 N 条网格线，价格穿越网格线就反向操作。震荡市友好。",
        "params_schema": {
            "lower": {"type": "float", "label": "下界（¥）", "required": True},
            "upper": {"type": "float", "label": "上界（¥）", "required": True},
            "grids": {"type": "int", "label": "网格数 (5-20)", "default": 10},
            "qty_per_grid": {"type": "float", "label": "每格股数", "default": 1},
        },
        "lecture_hint": "适合月线 ±10% 内震荡的标的。趋势单边市会一路加仓直到资金耗尽。",
    },
    "mean_revert": {
        "name": "均值回归",
        "blurb": "看均价 ± N 倍标准差。价格偏离过远 → 反向开仓；回归均线 → 平。",
        "params_schema": {
            "window": {"type": "int", "label": "均线窗口（个 tick）", "default": 20},
            "sigma_threshold": {"type": "float", "label": "偏离阈值（σ）", "default": 1.5},
            "qty": {"type": "float", "label": "每次开仓股数", "default": 5},
        },
        "lecture_hint": "在结构性突破时会持续亏（趋势打脸）。要配止损。",
    },
    "trend": {
        "name": "趋势动量",
        "blurb": "短期均线上穿长期均线 → 买入；下穿 → 卖出。捕捉趋势延续。",
        "params_schema": {
            "short_window": {"type": "int", "label": "短均线窗口", "default": 5},
            "long_window": {"type": "int", "label": "长均线窗口", "default": 20},
            "qty": {"type": "float", "label": "每次操作股数", "default": 5},
        },
        "lecture_hint": "震荡市会被来回扇耳光（whipsaw）。胜率低但单笔盈亏比高。",
    },
}


def list_cards() -> list[dict]:
    return [{"id": k, **v} for k, v in CARDS.items()]


def _get_recent_prices(symbol: str, limit: int) -> list[float]:
    rows = storage._conn().execute(
        "SELECT price FROM price_tick WHERE symbol=? ORDER BY ts DESC LIMIT ?",
        (symbol, limit),
    ).fetchall()
    return [float(r["price"]) for r in reversed(rows)]


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _std(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def create(player_id: str, card_type: str, symbol: str, params: dict, allocated_cash: float) -> dict:
    if card_type not in CARDS:
        raise ValueError(f"unknown card_type: {card_type}")
    if market.get_price(symbol) is None:
        raise ValueError(f"unknown symbol: {symbol}")
    if allocated_cash <= 0:
        raise ValueError("allocated_cash must be positive")
    c = storage._conn()
    n_active = c.execute(
        "SELECT COUNT(*) AS n FROM strategy_instance WHERE player_id=? AND status='running'",
        (player_id,),
    ).fetchone()["n"]
    if n_active >= settings.strategy_max_active:
        raise ValueError(f"too many active strategies (max {settings.strategy_max_active})")
    cur = c.execute(
        """INSERT INTO strategy_instance(player_id, card_type, symbol, params_json, status, allocated_cash, created_ts, state_json)
             VALUES (?, ?, ?, ?, 'running', ?, ?, '{}')""",
        (player_id, card_type, symbol, json.dumps(params, ensure_ascii=False), allocated_cash, time.time()),
    )
    sid = cur.lastrowid
    c.commit()
    log.info("strategy created #%s %s on %s allocated=%.2f", sid, card_type, symbol, allocated_cash)
    return get(sid, player_id) or {}


def list_instances(player_id: str = "player") -> list[dict]:
    rows = storage._conn().execute(
        "SELECT * FROM strategy_instance WHERE player_id=? ORDER BY created_ts DESC",
        (player_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["params"] = json.loads(d.pop("params_json") or "{}")
        d["state"] = json.loads(d.pop("state_json") or "{}")
        d["current_price"] = market.get_price(d["symbol"]) or 0.0
        d["unrealized_pnl"] = d["position_qty"] * (d["current_price"] - d["position_avg"])
        out.append(d)
    return out


def get(sid: int, player_id: str = "player") -> Optional[dict]:
    row = storage._conn().execute(
        "SELECT * FROM strategy_instance WHERE id=? AND player_id=?", (sid, player_id),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["params"] = json.loads(d.pop("params_json") or "{}")
    d["state"] = json.loads(d.pop("state_json") or "{}")
    d["current_price"] = market.get_price(d["symbol"]) or 0.0
    d["unrealized_pnl"] = d["position_qty"] * (d["current_price"] - d["position_avg"])
    return d


def set_status(sid: int, status: str, player_id: str = "player") -> bool:
    if status not in ("running", "paused", "stopped"):
        raise ValueError(f"invalid status: {status}")
    c = storage._conn()
    res = c.execute(
        "UPDATE strategy_instance SET status=? WHERE id=? AND player_id=?",
        (status, sid, player_id),
    )
    c.commit()
    return res.rowcount > 0


def _save_strategy_state(sid: int, **fields) -> None:
    if not fields:
        return
    sets = ", ".join(f"{k}=?" for k in fields)
    args = list(fields.values()) + [sid]
    c = storage._conn()
    c.execute(f"UPDATE strategy_instance SET {sets} WHERE id=?", args)
    c.commit()


def _execute_trade(s: dict, side: str, qty: float, price: float) -> None:
    """Internal book-keep: update position + realized_pnl + cash_used.

    Strategies have an isolated cash budget (allocated_cash). They don't touch
    the player's main wallet. Realized PnL accumulates separately and can be
    'cashed out' when the strategy is stopped (MVP-6b). For now it's just
    bookkeeping for display.
    """
    sid = s["id"]
    cur_qty = float(s["position_qty"])
    cur_avg = float(s["position_avg"])
    cash_used = float(s["cash_used"])
    realized = float(s["realized_pnl"])
    n_trades = int(s["n_trades"])

    cost = price * qty
    if side == "buy":
        if cash_used + cost > s["allocated_cash"]:
            log.info("strategy #%s skip buy: budget exhausted", sid)
            return
        new_qty = cur_qty + qty
        new_avg = (cur_qty * cur_avg + qty * price) / new_qty if new_qty > 0 else price
        cash_used += cost
    else:  # sell
        if qty > cur_qty:
            qty = cur_qty
            if qty <= 0:
                return
        realized += (price - cur_avg) * qty
        cash_used -= price * qty
        new_qty = cur_qty - qty
        new_avg = cur_avg if new_qty > 0 else 0.0

    n_trades += 1
    _save_strategy_state(
        sid,
        position_qty=new_qty, position_avg=new_avg,
        cash_used=cash_used, realized_pnl=realized,
        n_trades=n_trades, last_action_ts=time.time(),
    )
    log.info("strategy #%s %s %g @ %.4f pos=%g pnl=%+.2f", sid, side, qty, price, new_qty, realized)


# ----- Strategy logic per card --------------------------------------------------

def _tick_grid(s: dict, price: float) -> None:
    p = s["params"]
    lower = float(p.get("lower", price * 0.9))
    upper = float(p.get("upper", price * 1.1))
    grids = max(2, int(p.get("grids", 10)))
    qty_per_grid = float(p.get("qty_per_grid", 1))
    grid_size = (upper - lower) / grids
    if grid_size <= 0:
        return
    state = s["state"]
    last_grid = state.get("last_grid")
    cur_grid = int((price - lower) / grid_size)
    if last_grid is None:
        _save_strategy_state(s["id"], state_json=json.dumps({"last_grid": cur_grid}))
        return
    if cur_grid > last_grid:
        # 价格穿过更高的网格线 → 卖
        for _ in range(cur_grid - last_grid):
            _execute_trade(s, "sell", qty_per_grid, price)
    elif cur_grid < last_grid:
        for _ in range(last_grid - cur_grid):
            _execute_trade(s, "buy", qty_per_grid, price)
    _save_strategy_state(s["id"], state_json=json.dumps({"last_grid": cur_grid}))


def _tick_mean_revert(s: dict, price: float) -> None:
    p = s["params"]
    window = max(5, int(p.get("window", 20)))
    threshold = float(p.get("sigma_threshold", 1.5))
    qty = float(p.get("qty", 5))
    history = _get_recent_prices(s["symbol"], window)
    if len(history) < window:
        return
    mu = _mean(history)
    sigma = _std(history)
    if sigma <= 0:
        return
    z = (price - mu) / sigma
    pos = float(s["position_qty"])
    # 偏离过远 → 反向开仓
    if z > threshold and pos >= 0:
        _execute_trade(s, "sell", qty, price)  # 高估，卖（也允许做空 → 负仓位）
    elif z < -threshold and pos <= 0:
        _execute_trade(s, "buy", qty, price)
    # 回归 → 平仓
    elif abs(z) < 0.3 and pos != 0:
        side = "sell" if pos > 0 else "buy"
        _execute_trade(s, side, abs(pos), price)


def _tick_trend(s: dict, price: float) -> None:
    p = s["params"]
    short_w = max(2, int(p.get("short_window", 5)))
    long_w = max(short_w + 1, int(p.get("long_window", 20)))
    qty = float(p.get("qty", 5))
    history = _get_recent_prices(s["symbol"], long_w)
    if len(history) < long_w:
        return
    ma_short = _mean(history[-short_w:])
    ma_long = _mean(history)
    state = s["state"]
    last_signal = state.get("last_signal", "neutral")
    new_signal = "long" if ma_short > ma_long else "short"
    if new_signal == last_signal:
        return
    pos = float(s["position_qty"])
    if new_signal == "long":
        # 金叉 → 买（先平空再开多）
        if pos < 0:
            _execute_trade(s, "buy", abs(pos), price)
        _execute_trade(s, "buy", qty, price)
    else:
        # 死叉 → 卖
        if pos > 0:
            _execute_trade(s, "sell", pos, price)
        _execute_trade(s, "sell", qty, price)  # 也允许做空
    _save_strategy_state(s["id"], state_json=json.dumps({"last_signal": new_signal}))


_TICKERS = {
    "grid": _tick_grid,
    "mean_revert": _tick_mean_revert,
    "trend": _tick_trend,
}


def run_one_strategy_tick() -> int:
    """Step every running strategy once. Returns number of strategies ticked."""
    rows = storage._conn().execute(
        "SELECT * FROM strategy_instance WHERE status='running'"
    ).fetchall()
    n = 0
    for r in rows:
        s = dict(r)
        s["params"] = json.loads(s.pop("params_json") or "{}")
        s["state"] = json.loads(s.pop("state_json") or "{}")
        ticker = _TICKERS.get(s["card_type"])
        if not ticker:
            continue
        price = market.get_price(s["symbol"])
        if price is None:
            continue
        try:
            ticker(s, price)
            n += 1
        except Exception:
            log.exception("strategy tick failed for #%s", s["id"])
    return n
