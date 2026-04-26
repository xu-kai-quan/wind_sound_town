from models import RelationLevel
import storage


LEVELS: list[tuple[int, RelationLevel]] = [
    (0, "stranger"),
    (20, "acquaintance"),
    (50, "friend"),
    (100, "close_friend"),
    (200, "best_friend"),
]


def level_for(score: int) -> RelationLevel:
    current: RelationLevel = "stranger"
    for threshold, name in LEVELS:
        if score >= threshold:
            current = name
    return current


def score_delta(player_msg: str, npc_reply: str) -> int:
    text = player_msg.lower()
    positive = any(w in text for w in ("谢谢", "喜欢", "好的", "thank", "love", "great"))
    negative = any(w in text for w in ("讨厌", "滚", "笨", "hate", "stupid"))
    if negative:
        return -3
    if positive:
        return 2
    return 1


def update(npc_id: str, player_id: str, player_msg: str, npc_reply: str) -> tuple[int, RelationLevel, int]:
    delta = score_delta(player_msg, npc_reply)
    score = max(-50, storage.get_affinity(npc_id, player_id) + delta)
    storage.set_affinity(npc_id, player_id, score)
    return score, level_for(score), delta


# --- MVP-2: reputation vector + suspicion -------------------------------------

import time
import sqlite3


DIMS_PER_NPC: dict[str, list[str]] = {
    "risk_01":     ["可靠", "合规"],
    "quant_01":    ["有料", "时效"],
    "analyst_01":  ["严谨", "基本面"],
    "defi_01":     ["链上证据", "新颖"],
    "mentor_01":   ["严谨", "可靠"],
}
DEFAULT_DIMS = ["诚信", "可靠"]


def dims_for(npc_id: str) -> list[str]:
    return DIMS_PER_NPC.get(npc_id, DEFAULT_DIMS)


def update_reputation(npc_id: str, player_id: str, deltas: dict[str, float]) -> dict[str, float]:
    if not deltas:
        return get_reputation(npc_id, player_id)
    c: sqlite3.Connection = storage._conn()
    for dim, d in deltas.items():
        row = c.execute(
            "SELECT score FROM reputation WHERE npc_id=? AND player_id=? AND dim=?",
            (npc_id, player_id, dim),
        ).fetchone()
        new_score = (float(row["score"]) if row else 0.0) + float(d)
        new_score = max(-100.0, min(100.0, new_score))
        c.execute(
            """INSERT INTO reputation(npc_id, player_id, dim, score) VALUES (?, ?, ?, ?)
                 ON CONFLICT(npc_id, player_id, dim) DO UPDATE SET score=excluded.score""",
            (npc_id, player_id, dim, new_score),
        )
    c.commit()
    return get_reputation(npc_id, player_id)


def get_reputation(npc_id: str, player_id: str) -> dict[str, float]:
    rows = storage._conn().execute(
        "SELECT dim, score FROM reputation WHERE npc_id=? AND player_id=?",
        (npc_id, player_id),
    ).fetchall()
    out = {dim: 0.0 for dim in dims_for(npc_id)}
    for r in rows:
        out[r["dim"]] = float(r["score"])
    return out


def update_suspicion(npc_id: str, player_id: str, delta: float) -> float:
    c = storage._conn()
    row = c.execute(
        "SELECT score FROM suspicion WHERE npc_id=? AND player_id=?",
        (npc_id, player_id),
    ).fetchone()
    new_score = (float(row["score"]) if row else 0.0) + float(delta)
    new_score = max(0.0, min(100.0, new_score))
    c.execute(
        """INSERT INTO suspicion(npc_id, player_id, score) VALUES (?, ?, ?)
             ON CONFLICT(npc_id, player_id) DO UPDATE SET score=excluded.score""",
        (npc_id, player_id, new_score),
    )
    c.commit()
    return new_score


def get_suspicion(npc_id: str, player_id: str) -> float:
    row = storage._conn().execute(
        "SELECT score FROM suspicion WHERE npc_id=? AND player_id=?", (npc_id, player_id),
    ).fetchone()
    return float(row["score"]) if row else 0.0
