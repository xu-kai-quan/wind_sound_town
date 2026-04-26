import re
import time
from typing import Optional

from logger import get_logger
from models import NPCState
import storage


log = get_logger()


IDENTITIES: dict[str, dict] = {
    "auditor": {
        "name": "离职审计师",
        "blurb": "你刚从一家四大会计师事务所离职，对账目和合规有职业病般的敏感。",
        "buff_hint": "合规系 NPC（韩稳）天然信任你；DeFi/量化系（Vita、老K）警惕。",
    },
    "kol": {
        "name": "加密 KOL",
        "blurb": "你是一个有 5 万粉的链上 KOL，言必称 yield、TVL、restaking。",
        "buff_hint": "DeFi 阵营（Vita）热情拥抱；价值派（周维特、林导师）懒得理你。",
    },
    "intern": {
        "name": "私募实习生",
        "blurb": "你是一家中型私募的暑期实习生，谁也不太把你当回事，因此可以问蠢问题。",
        "buff_hint": "通用低警惕，独家信息门槛高。适合纯新手。",
    },
    "true_self": {
        "name": "真身（hard）",
        "blurb": "你不伪装。这意味着没人天然信任你，但你也不必担心被识破。",
        "buff_hint": "无 buff 无 debuff。最高难度，体验最纯粹。",
    },
}

ATTITUDE_SEED: dict[tuple[str, str], float] = {
    ("risk_01", "auditor"): +30,
    ("mentor_01", "auditor"): +10,
    ("defi_01", "auditor"): -20,
    ("quant_01", "auditor"): -10,

    ("defi_01", "kol"): +40,
    ("intern_01", "kol"): +15,
    ("analyst_01", "kol"): -30,
    ("mentor_01", "kol"): -20,
    ("risk_01", "kol"): -10,

    ("intern_01", "intern"): +20,
    ("mentor_01", "intern"): +10,
    ("barista_01", "intern"): +15,
}


def list_options() -> list[dict]:
    return [{"id": k, **v} for k, v in IDENTITIES.items()]


def seed_attitudes() -> int:
    c = storage._conn()
    n = 0
    for (npc_id, identity), delta in ATTITUDE_SEED.items():
        c.execute(
            """INSERT INTO identity_attitude(npc_id, identity, attitude_delta) VALUES (?, ?, ?)
                 ON CONFLICT(npc_id, identity) DO UPDATE SET attitude_delta=excluded.attitude_delta""",
            (npc_id, identity, delta),
        )
        n += 1
    c.commit()
    return n


def choose(identity: str, player_id: str = "player") -> None:
    if identity not in IDENTITIES:
        raise ValueError(f"unknown identity: {identity}")
    c = storage._conn()
    c.execute(
        """INSERT INTO cover_identity(player_id, identity, chosen_ts) VALUES (?, ?, ?)
             ON CONFLICT(player_id) DO UPDATE SET identity=excluded.identity, chosen_ts=excluded.chosen_ts""",
        (player_id, identity, time.time()),
    )
    c.commit()


def current(player_id: str = "player") -> Optional[str]:
    row = storage._conn().execute(
        "SELECT identity FROM cover_identity WHERE player_id=?", (player_id,),
    ).fetchone()
    return row["identity"] if row else None


def attitude_to(npc_id: str, player_id: str = "player") -> float:
    ident = current(player_id)
    if ident is None:
        return 0.0
    row = storage._conn().execute(
        "SELECT attitude_delta FROM identity_attitude WHERE npc_id=? AND identity=?",
        (npc_id, ident),
    ).fetchone()
    return float(row["attitude_delta"]) if row else 0.0


def judge_message(npc: NPCState, identity_id: str, message: str) -> float:
    """Return a 0..1 score: how well `message` fits the cover identity from npc's POV.

    1.0 = perfectly in-character; 0.0 = strongly contradicts the identity.
    Falls back to 0.5 (neutral) on any LLM failure.
    """
    if identity_id not in IDENTITIES:
        return 0.5
    import agents  # local import to avoid cycle

    persona = IDENTITIES[identity_id]
    system = (
        f"你是 NPC「{npc.name}」（{npc.role}），背景：{npc.persona}\n"
        f"现在玩家在你面前自称是「{persona['name']}」（{persona['blurb']}）。\n"
        "请判断玩家这句话与该自称身份的匹配度，"
        "只回复一个 0 到 1 之间的小数（保留 2 位）。1=完全像该身份说的，0=明显不像。"
        "不要解释，不要任何额外文字，只输出数字。"
    )
    try:
        text = agents._llm.chat(system, [], message)
    except Exception as e:
        log.warning("judge_message LLM failed: %s", e)
        return 0.5
    m = re.search(r"([01](?:\.\d+)?|0?\.\d+)", text or "")
    if not m:
        return 0.5
    try:
        v = float(m.group(1))
    except ValueError:
        return 0.5
    return max(0.0, min(1.0, v))
