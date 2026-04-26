"""NPC mood system: 3-axis (happy / angry / anxious) emotion state.

Triggered by:
- Player dialogue keywords (positive/negative)
- Sharp price moves on assets the NPC believes in (gain → happy, loss → angry/anxious)
- Being on the receiving end of a "share" gossip (mild +happy / +anxious)
- LLM call failure recovery (no LLM dependency for cost reasons)

Decays naturally each tick toward neutral (0).
"""
import time
from typing import Literal

from logger import get_logger
import storage


log = get_logger()

Axis = Literal["happy", "angry", "anxious"]
ALL_AXES: list[Axis] = ["happy", "angry", "anxious"]

DECAY_PER_HOUR = 0.5    # 每小时衰减一半
CLAMP = (0.0, 1.0)


def _now() -> float:
    return time.time()


def _ensure_row(npc_id: str) -> dict:
    c = storage._conn()
    row = c.execute("SELECT * FROM npc_mood WHERE npc_id=?", (npc_id,)).fetchone()
    if row is None:
        c.execute(
            "INSERT INTO npc_mood(npc_id, happy, angry, anxious, updated_ts) VALUES (?, 0, 0, 0, ?)",
            (npc_id, _now()),
        )
        return {"npc_id": npc_id, "happy": 0.0, "angry": 0.0, "anxious": 0.0, "updated_ts": _now()}
    return dict(row)


def _decay_in_place(row: dict) -> dict:
    """Apply exponential decay based on time elapsed since last update."""
    elapsed = max(0.0, _now() - float(row.get("updated_ts", _now())))
    if elapsed < 5:  # 不足 5s 不算
        return row
    hours = elapsed / 3600.0
    factor = DECAY_PER_HOUR ** hours
    for axis in ALL_AXES:
        row[axis] = max(0.0, float(row[axis]) * factor)
    return row


def get(npc_id: str) -> dict:
    row = _ensure_row(npc_id)
    row = _decay_in_place(row)
    return {axis: float(row[axis]) for axis in ALL_AXES}


def adjust(npc_id: str, deltas: dict[str, float]) -> dict:
    """Apply mood deltas (can be negative). Auto-decay before applying."""
    row = _ensure_row(npc_id)
    row = _decay_in_place(row)
    for axis in ALL_AXES:
        if axis in deltas:
            new_val = max(CLAMP[0], min(CLAMP[1], float(row[axis]) + float(deltas[axis])))
            row[axis] = new_val
    storage._conn().execute(
        "UPDATE npc_mood SET happy=?, angry=?, anxious=?, updated_ts=? WHERE npc_id=?",
        (row["happy"], row["angry"], row["anxious"], _now(), npc_id),
    )
    return {axis: float(row[axis]) for axis in ALL_AXES}


def dominant(mood: dict[str, float], threshold: float = 0.3) -> str | None:
    """Return the dominant axis name if any > threshold; else None (neutral)."""
    if not mood:
        return None
    best = max(mood.items(), key=lambda kv: kv[1])
    return best[0] if best[1] >= threshold else None


def emoji_for(mood: dict[str, float]) -> str:
    d = dominant(mood, threshold=0.3)
    return {"happy": "😊", "angry": "😡", "anxious": "😨"}.get(d, "")


# --- Trigger helpers (called from main.py / scheduler / etc) ----------------

POS_KEYWORDS = ("谢谢", "厉害", "牛", "赞", "服了", "高手", "学到", "受教")
NEG_KEYWORDS = ("呵呵", "废话", "扯淡", "笨", "傻", "滚", "闭嘴", "胡说", "骗")
ANXIOUS_KEYWORDS = ("崩盘", "爆仓", "黑天鹅", "完了", "跌停", "强平", "保证金不足")


def from_player_message(npc_id: str, message: str) -> dict:
    deltas: dict[str, float] = {}
    if any(w in message for w in POS_KEYWORDS):
        deltas["happy"] = 0.15
    if any(w in message for w in NEG_KEYWORDS):
        deltas["angry"] = 0.20
    if any(w in message for w in ANXIOUS_KEYWORDS):
        deltas["anxious"] = 0.10
    if not deltas:
        return get(npc_id)
    return adjust(npc_id, deltas)


def from_belief_pnl_change(npc_id: str, pct_change: float) -> dict:
    """When NPC believes a rumor and the related asset moves accordingly, adjust mood."""
    deltas: dict[str, float] = {}
    if pct_change > 0.03:
        deltas["happy"] = min(0.3, pct_change * 5)
    elif pct_change < -0.03:
        deltas["anxious"] = min(0.3, abs(pct_change) * 5)
        deltas["angry"] = min(0.2, abs(pct_change) * 3)
    if deltas:
        return adjust(npc_id, deltas)
    return get(npc_id)
