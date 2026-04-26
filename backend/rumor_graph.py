import random
import re
import sqlite3
import time
from typing import Optional

from logger import get_logger
from models import NPCState
import storage


log = get_logger()


SEED_RUMORS: list[dict] = [
    {"id": "rmr_nvda_q4", "topic": "NVDA",       "claim": "英伟达Q4数据中心收入会不及预期", "truth": 0.4},
    {"id": "rmr_eth_etf", "topic": "ETH",        "claim": "ETH现货ETF下季度可能获批",       "truth": 0.6},
    {"id": "rmr_audit",   "topic": "Regulation", "claim": "证监会下周要严查量化高频",       "truth": 0.3},
    {"id": "rmr_bigfund", "topic": "Macro",      "claim": "某千亿私募在悄悄减仓科技股",     "truth": 0.7},
    {"id": "rmr_ceo",     "topic": "Gossip",     "claim": "某AI明星公司CEO准备辞职",        "truth": 0.2},
]


def _conn() -> sqlite3.Connection:
    return storage._conn()


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def seed_initial(npcs: list[NPCState]) -> int:
    if not npcs:
        return 0
    c = _conn()
    seeded = 0
    now = time.time()
    for r in SEED_RUMORS:
        exists = c.execute("SELECT 1 FROM rumor WHERE id=?", (r["id"],)).fetchone()
        if exists:
            continue
        origin = random.choice(npcs)
        c.execute(
            "INSERT INTO rumor(id, claim, topic, origin_npc, truth, created_ts) VALUES (?, ?, ?, ?, ?, ?)",
            (r["id"], r["claim"], r["topic"], origin.npc_id, r["truth"], now),
        )
        c.execute(
            """INSERT INTO rumor_belief(rumor_id, npc_id, score, variant_claim, updated_ts)
                 VALUES (?, ?, ?, ?, ?)""",
            (r["id"], origin.npc_id, 0.9, r["claim"], now),
        )
        seeded += 1
    c.commit()
    return seeded


def random_pair(npcs: list[NPCState]) -> Optional[tuple[NPCState, NPCState]]:
    if len(npcs) < 2:
        return None
    a, b = random.sample(npcs, 2)
    return a, b


def pick_strongest_belief(speaker_id: str) -> Optional[sqlite3.Row]:
    return _conn().execute(
        "SELECT rumor_id, score, variant_claim FROM rumor_belief WHERE npc_id=? ORDER BY score DESC LIMIT 1",
        (speaker_id,),
    ).fetchone()


def absorb(listener_id: str, rumor_id: str, new_variant: str, speaker_score: float) -> float:
    c = _conn()
    now = time.time()
    row = c.execute(
        "SELECT score FROM rumor_belief WHERE rumor_id=? AND npc_id=?",
        (rumor_id, listener_id),
    ).fetchone()
    if row is None:
        new_score = _clamp(speaker_score * 0.6 + 0.2)
        c.execute(
            """INSERT INTO rumor_belief(rumor_id, npc_id, score, variant_claim, updated_ts)
                 VALUES (?, ?, ?, ?, ?)""",
            (rumor_id, listener_id, new_score, new_variant, now),
        )
    else:
        old = float(row["score"])
        new_score = _clamp(old * 0.5 + speaker_score * 0.6)
        c.execute(
            "UPDATE rumor_belief SET score=?, variant_claim=?, updated_ts=? WHERE rumor_id=? AND npc_id=?",
            (new_score, new_variant, now, rumor_id, listener_id),
        )
    c.commit()
    # Index the listener's variant in vector memory for retrieval.
    try:
        import memory as _memory
        topic_row = c.execute("SELECT topic FROM rumor WHERE id=?", (rumor_id,)).fetchone()
        topic = topic_row["topic"] if topic_row else ""
        _memory.index_rumor(rumor_id, new_variant, listener_id, topic)
    except Exception:
        pass  # 索引失败不影响游戏
    return new_score


def list_all_rumors() -> list[dict]:
    c = _conn()
    rumors = c.execute("SELECT id, claim, topic, origin_npc, truth, created_ts FROM rumor").fetchall()
    out: list[dict] = []
    for r in rumors:
        believers = c.execute(
            "SELECT npc_id, score, variant_claim, updated_ts FROM rumor_belief WHERE rumor_id=? ORDER BY score DESC",
            (r["id"],),
        ).fetchall()
        out.append({
            "id": r["id"],
            "claim": r["claim"],
            "topic": r["topic"],
            "origin_npc": r["origin_npc"],
            "created_ts": r["created_ts"],
            "believers": [
                {
                    "npc_id": b["npc_id"],
                    "score": b["score"],
                    "variant_claim": b["variant_claim"],
                    "updated_ts": b["updated_ts"],
                }
                for b in believers
            ],
        })
    return out


def batch_adjust_belief(rumor_ids: list[str], factor: float) -> int:
    """Multiply belief score for all believers of given rumors by `factor`, clamped to [0, 1]."""
    if not rumor_ids:
        return 0
    c = _conn()
    placeholders = ",".join("?" * len(rumor_ids))
    cur = c.execute(
        f"UPDATE rumor_belief SET score = MAX(0.0, MIN(1.0, score * ?)) "
        f"WHERE rumor_id IN ({placeholders})",
        (factor, *rumor_ids),
    )
    c.commit()
    return cur.rowcount


def player_broadcast(npc_id: str, rumor_id: str) -> Optional[dict]:
    """Player tells an NPC about an existing rumor.

    NPC decides whether to believe based on persona via LLM. Returns:
    {npc_id, rumor_id, prev_score, new_score, reaction_text}.
    LLM failure: NPC accepts at score=0.4 by default.
    """
    import agents
    import state_manager

    c = _conn()
    rumor = c.execute("SELECT claim, topic, truth FROM rumor WHERE id=?", (rumor_id,)).fetchone()
    if not rumor:
        return None
    npc = state_manager.NPC_REGISTRY.get(npc_id)
    if not npc:
        return None

    cur_row = c.execute(
        "SELECT score, variant_claim FROM rumor_belief WHERE rumor_id=? AND npc_id=?",
        (rumor_id, npc_id),
    ).fetchone()
    prev_score = float(cur_row["score"]) if cur_row else 0.0

    system = (
        f"你是 NPC「{npc.name}」（{npc.role}），性格：{npc.persona}\n"
        f"刚才一个不太熟的人凑过来跟你说：「{rumor['claim']}」\n"
        f"你之前对这件事的相信度是 {prev_score:.2f}（0=完全不信，1=深信不疑）。\n"
        "请基于你的人设决定：听完之后，你的新相信度是多少？\n"
        "怀疑型/严谨型 NPC 不会因为一个外人的话就大幅提升相信度；八卦型/从众型则容易被影响。\n"
        "只输出一个 0-1 之间的小数（保留 2 位），不要解释。"
    )
    new_score: Optional[float] = None
    try:
        text = agents._llm.chat(system, [], "新相信度 0.00 - 1.00", max_tokens=20)
        m = re.search(r"([01](?:\.\d+)?|0?\.\d+)", text or "")
        if m:
            new_score = max(0.0, min(1.0, float(m.group(1))))
    except Exception as e:
        log.warning("player_broadcast LLM failed: %s", e)
    if new_score is None:
        # Fallback: cautious bump
        new_score = min(1.0, prev_score + 0.2)

    now = time.time()
    if cur_row:
        c.execute(
            "UPDATE rumor_belief SET score=?, updated_ts=? WHERE rumor_id=? AND npc_id=?",
            (new_score, now, rumor_id, npc_id),
        )
    else:
        c.execute(
            """INSERT INTO rumor_belief(rumor_id, npc_id, score, variant_claim, updated_ts)
                 VALUES (?, ?, ?, ?, ?)""",
            (rumor_id, npc_id, new_score, rumor["claim"], now),
        )
    c.commit()
    log.info(
        "player_broadcast %s -> %s rumor=%s: %.2f -> %.2f",
        "player", npc_id, rumor_id, prev_score, new_score,
    )
    return {
        "npc_id": npc_id,
        "rumor_id": rumor_id,
        "prev_score": prev_score,
        "new_score": new_score,
        "claim": rumor["claim"],
    }


def list_npc_beliefs(npc_id: str) -> list[dict]:
    rows = _conn().execute(
        """SELECT rb.rumor_id, rb.score, rb.variant_claim, rb.updated_ts, r.topic, r.claim AS original_claim
             FROM rumor_belief rb JOIN rumor r ON r.id = rb.rumor_id
             WHERE rb.npc_id=? ORDER BY rb.score DESC""",
        (npc_id,),
    ).fetchall()
    return [dict(r) for r in rows]
