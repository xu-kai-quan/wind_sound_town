"""Difficulty gating per DESIGN.md §0.2: progressive feature unlocking by player history."""
from typing import Literal

from logger import get_logger
import storage


log = get_logger()

Level = Literal["L1", "L2", "L3", "L4", "L5"]


_DESCRIPTIONS = {
    "L1": "入门 — 现货",
    "L2": "谨慎 — 现货 + 杠杆 ≤2x",
    "L3": "进阶 — + 期货模拟单",
    "L4": "高阶 — + 期货真仓",
    "L5": "大师 — + 期权买方",
}


def _trade_count(player_id: str) -> int:
    row = storage._conn().execute(
        "SELECT COUNT(*) AS n FROM trade WHERE player_id=?", (player_id,)
    ).fetchone()
    return int(row["n"]) if row else 0


def _liquidated_once(player_id: str) -> bool:
    row = storage._conn().execute(
        "SELECT 1 FROM trade WHERE player_id=? AND side='liquidate' LIMIT 1",
        (player_id,),
    ).fetchone()
    return row is not None


def _sim_grad_count(player_id: str) -> int:
    row = storage._conn().execute(
        "SELECT grad_count FROM sim_wallet WHERE player_id=?", (player_id,)
    ).fetchone()
    return int(row["grad_count"]) if row else 0


def _real_futures_trades(player_id: str) -> int:
    row = storage._conn().execute(
        "SELECT COUNT(*) AS n FROM futures_position WHERE player_id=? AND is_sim=0",
        (player_id,),
    ).fetchone()
    return int(row["n"]) if row else 0


def current_level(player_id: str = "player") -> Level:
    real_fut = _real_futures_trades(player_id)
    if real_fut >= 3:
        return "L5"
    grad = _sim_grad_count(player_id)
    if grad >= 5:
        return "L4"
    if _liquidated_once(player_id):
        return "L3"
    if _trade_count(player_id) >= 10:
        return "L2"
    return "L1"


def status(player_id: str = "player") -> dict:
    lvl = current_level(player_id)
    trades = _trade_count(player_id)
    liq = _liquidated_once(player_id)
    grad = _sim_grad_count(player_id)
    return {
        "level": lvl,
        "label": _DESCRIPTIONS[lvl],
        "progress": {
            "trades": trades,
            "trades_to_L2": max(0, 10 - trades),
            "liquidated": liq,
            "sim_grad_count": grad,
            "sim_grad_threshold": 5,
        },
        "unlocked": {
            "spot":           True,
            "spot_margin":    lvl in ("L2", "L3", "L4", "L5"),
            "futures_sim":    lvl in ("L3", "L4", "L5"),
            "futures_real":   lvl in ("L4", "L5"),
            "options_long":   lvl == "L5",
        },
    }


class GateError(ValueError):
    """Raised when a player tries an action above their current level."""


def require_spot_margin(player_id: str = "player") -> None:
    if not status(player_id)["unlocked"]["spot_margin"]:
        raise GateError("L2 未解锁：请先累计 10 笔交易（当前 L1）")


def require_futures_sim(player_id: str = "player") -> None:
    if not status(player_id)["unlocked"]["futures_sim"]:
        raise GateError("L3 未解锁：请先经历一次强平（任何标的，包括杠杆爆仓）")


def require_futures_real(player_id: str = "player") -> None:
    if not status(player_id)["unlocked"]["futures_real"]:
        raise GateError("L4 未解锁：请先在期货模拟单完成 5 笔成交（当前未毕业）")


def require_options_long(player_id: str = "player") -> None:
    if not status(player_id)["unlocked"]["options_long"]:
        raise GateError("L5 未解锁：请先用期货真仓累计 ≥3 笔成交")
