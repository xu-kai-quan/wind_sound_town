"""Daily gazette: LLM-generated newspaper, editor selection, bribery.

MVP-7b adds per-NPC belief rewrite: each rumor's believer reacts to the gazette
based on their persona + current belief, replacing the mechanical ×1.2/×0.7.
"""
import json
import re
import time
from typing import Optional

from config import settings
from logger import get_logger
import market
import portfolio
import relationship_manager
import rumor_graph
import state_manager
import storage


log = get_logger()


ELIGIBLE_EDITORS = ["mentor_01", "analyst_01", "macro_01", "data_01"]
EDITOR_REP_DIM = "主笔威望"


# ---- world meta (game day reference) ---------------------------------------

def _get_meta(key: str) -> Optional[str]:
    row = storage._conn().execute("SELECT value FROM world_meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def _set_meta(key: str, value: str) -> None:
    c = storage._conn()
    c.execute(
        "INSERT INTO world_meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    c.commit()


def _world_start_ts() -> float:
    v = _get_meta("first_gazette_ts")
    if v is None:
        now = time.time()
        _set_meta("first_gazette_ts", str(now))
        return now
    return float(v)


def current_day() -> int:
    elapsed = time.time() - _world_start_ts()
    return int(elapsed // settings.gazette_day_seconds) + 1


# ---- editor selection -------------------------------------------------------

def current_editor(player_id: str = "player") -> str:
    best = ELIGIBLE_EDITORS[0]
    best_score = float("-inf")
    for npc_id in ELIGIBLE_EDITORS:
        rep = relationship_manager.get_reputation(npc_id, player_id)
        score = rep.get(EDITOR_REP_DIM, 0.0)
        if score > best_score:
            best, best_score = npc_id, score
    return best


def editor_summary(player_id: str = "player") -> dict:
    candidates = []
    for npc_id in ELIGIBLE_EDITORS:
        npc = state_manager.NPC_REGISTRY.get(npc_id)
        rep = relationship_manager.get_reputation(npc_id, player_id)
        candidates.append({
            "npc_id": npc_id,
            "name": npc.name if npc else npc_id,
            "role": npc.role if npc else "",
            "reputation": rep.get(EDITOR_REP_DIM, 0.0),
        })
    cur = current_editor(player_id)
    return {"current": cur, "candidates": candidates}


# ---- gazette retrieval ------------------------------------------------------

def _row_to_gazette(row) -> dict:
    d = dict(row)
    d["highlighted_rumors"] = json.loads(d.get("highlighted_rumors") or "[]")
    d["suppressed_rumors"] = json.loads(d.get("suppressed_rumors") or "[]")
    d["bribe_applied"] = bool(d.get("bribe_applied", 0))
    return d


def get_today() -> Optional[dict]:
    row = storage._conn().execute(
        "SELECT * FROM gazette WHERE day=? ORDER BY id DESC LIMIT 1", (current_day(),),
    ).fetchone()
    return _row_to_gazette(row) if row else None


def list_history(limit: int = 20) -> list[dict]:
    rows = storage._conn().execute(
        "SELECT * FROM gazette ORDER BY day DESC LIMIT ?", (max(1, min(100, limit)),),
    ).fetchall()
    return [_row_to_gazette(r) for r in rows]


# ---- bribery ----------------------------------------------------------------

def request_bribe(player_id: str, rumor_id: str, direction: str) -> dict:
    if direction not in ("highlight", "suppress", "omit"):
        raise ValueError(f"invalid direction: {direction}")
    c = storage._conn()
    rumor = c.execute("SELECT id FROM rumor WHERE id=?", (rumor_id,)).fetchone()
    if not rumor:
        raise ValueError(f"unknown rumor: {rumor_id}")

    editor = current_editor(player_id)
    rep = relationship_manager.get_reputation(editor, player_id)
    rep_score = rep.get(EDITOR_REP_DIM, 0.0)

    paid_cash = 0.0
    if rep_score >= settings.gazette_bribe_reputation:
        paid_via = "reputation"
    else:
        wallet = portfolio.get_wallet(player_id)
        if wallet["cash"] < settings.gazette_bribe_cash:
            raise ValueError(
                f"insufficient funds: need ¥{settings.gazette_bribe_cash:.0f} "
                f"(or 主笔威望≥{settings.gazette_bribe_reputation}, current {rep_score:.1f})"
            )
        paid_cash = settings.gazette_bribe_cash
        c.execute("UPDATE wallet SET cash = cash - ? WHERE player_id=?", (paid_cash, player_id))
        paid_via = "cash"

    target_day = current_day() + 1
    cur = c.execute(
        """INSERT INTO bribe_pending(player_id, rumor_id, direction, paid_cash, paid_via, target_day, created_ts)
             VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (player_id, rumor_id, direction, paid_cash, paid_via, target_day, time.time()),
    )
    bribe_id = cur.lastrowid
    c.commit()

    # bribery itself raises 主笔威望 by +1 (player has shown influence over editor)
    relationship_manager.update_reputation(editor, player_id, {EDITOR_REP_DIM: 1.0})

    log.info(
        "bribe #%s player=%s rumor=%s dir=%s paid=%s editor=%s target_day=%s",
        bribe_id, player_id, rumor_id, direction, paid_via, editor, target_day,
    )
    return {
        "bribe_id": bribe_id,
        "rumor_id": rumor_id,
        "direction": direction,
        "paid_via": paid_via,
        "paid_cash": paid_cash,
        "target_day": target_day,
        "editor": editor,
    }


# ---- daily publication ------------------------------------------------------

def _collect_today_events(day: int) -> dict:
    """Snapshot of what happened today, fed to the LLM as JSON context."""
    c = storage._conn()
    day_seconds = settings.gazette_day_seconds
    day_start = _world_start_ts() + (day - 1) * day_seconds
    day_end = day_start + day_seconds

    # Asset price changes
    assets = []
    for r in c.execute("SELECT symbol, name, price FROM asset"):
        sym = r["symbol"]
        cur_price = float(r["price"])
        # 取 day_start 时的价格作为参照；找不到就用最早的 tick
        prev = c.execute(
            "SELECT price FROM price_tick WHERE symbol=? AND ts<=? ORDER BY ts DESC LIMIT 1",
            (sym, day_start),
        ).fetchone()
        prev_price = float(prev["price"]) if prev else cur_price
        change = (cur_price - prev_price) / prev_price if prev_price > 0 else 0.0
        assets.append({"symbol": sym, "name": r["name"], "price": cur_price, "change_pct": change})

    # Top rumors by total believer score
    rumors_raw = c.execute("""
        SELECT r.id, r.claim, r.topic,
               COALESCE(SUM(rb.score), 0) AS total_score,
               COUNT(rb.npc_id) AS believers
        FROM rumor r LEFT JOIN rumor_belief rb ON rb.rumor_id = r.id
        GROUP BY r.id ORDER BY total_score DESC
    """).fetchall()
    rumors = [{"id": r["id"], "claim": r["claim"], "topic": r["topic"],
               "total_score": float(r["total_score"]), "believers": int(r["believers"])}
              for r in rumors_raw]

    # Player trades today
    trade_rows = c.execute(
        "SELECT symbol, side, qty, price FROM trade WHERE ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT 10",
        (day_start, day_end),
    ).fetchall()
    trades = [dict(r) for r in trade_rows]
    liquidations = [t for t in trades if t["side"] == "liquidate"]

    return {
        "day": day,
        "assets": assets,
        "top_rumors": rumors[:5],
        "n_trades": len(trades),
        "n_liquidations": len(liquidations),
        "trades": trades,
    }


def _resolve_pending_bribes(day: int) -> tuple[list[str], list[str], Optional[str]]:
    """Return (highlight_ids, suppress_ids, payer_player_id).

    Consume any pending bribes whose target_day <= current_day (in case the
    gazette tick skipped a day due to LLM latency).
    """
    c = storage._conn()
    rows = c.execute(
        "SELECT * FROM bribe_pending WHERE target_day<=? AND consumed=0",
        (day,),
    ).fetchall()
    highlights: list[str] = []
    suppresses: list[str] = []
    payer: Optional[str] = None
    for r in rows:
        d = r["direction"]
        if d in ("highlight",):
            highlights.append(r["rumor_id"])
        elif d in ("suppress", "omit"):
            suppresses.append(r["rumor_id"])
        if not payer:
            payer = r["player_id"]
    if rows:
        c.execute(
            "UPDATE bribe_pending SET consumed=1 WHERE target_day<=? AND consumed=0", (day,),
        )
        c.commit()
    return highlights, suppresses, payer


def _fallback_body(events: dict, editor_name: str, highlights: list, suppresses: list) -> str:
    lines = [f"【{editor_name} 速记】今日小镇市场综述（自动生成版）", ""]
    for a in events["assets"]:
        arrow = "▲" if a["change_pct"] > 0 else ("▼" if a["change_pct"] < 0 else "·")
        lines.append(f"{a['symbol']:5s} {arrow} {a['change_pct']*100:+.2f}%  现价 ¥{a['price']:.2f}")
    lines.append("")
    if events["top_rumors"]:
        lines.append("最热谣言：")
        for r in events["top_rumors"][:3]:
            lines.append(f"- [{r['topic']}] {r['claim']}（{r['believers']} 人在传）")
    if highlights:
        lines.append(f"\n（今日重点关注：{', '.join(highlights)}）")
    if suppresses:
        lines.append(f"（今日选择回避：{', '.join(suppresses)}）")
    if events["n_liquidations"]:
        lines.append(f"\n值得一提：今日发生 {events['n_liquidations']} 起强平。市场总会以最直接的方式提醒人们尊重风险。")
    return "\n".join(lines)


def _llm_compose(editor: dict, events: dict, highlights: list[str], suppresses: list[str]) -> tuple[str, str]:
    """Returns (title, body). Falls back to template on LLM failure."""
    import agents  # local import to avoid cycle
    npc = state_manager.NPC_REGISTRY.get(editor["npc_id"])
    if not npc:
        return ("小镇日报", _fallback_body(events, editor["npc_id"], highlights, suppresses))
    system = (
        f"你是「{npc.name}」（{npc.role}），性格：{npc.persona}\n"
        "请以你的人设撰写一份小镇财经日报，约 500 字。结构：\n"
        "1. 开篇 1-2 句导语\n"
        "2. 市场综述（含资产涨跌点评）\n"
        "3. 谣言/事件解读（带你自己的立场）\n"
        "4. 今日关注（3 条要点）\n"
        "可以略有立场，但不能编造数据。**禁止 markdown 标题**，分段即可。"
    )
    if highlights or suppresses:
        editor_directive = []
        if highlights:
            editor_directive.append(f"请在文中重点强调这些谣言（让读者印象深刻）：{highlights}")
        if suppresses:
            editor_directive.append(f"请刻意淡化或回避这些谣言（一笔带过、留白即可）：{suppresses}")
        system += "\n\n【主笔今日特别指示，照办】\n" + "\n".join(editor_directive)
    user = json.dumps(events, ensure_ascii=False)
    try:
        body = agents._llm.chat(system, [], user, max_tokens=1200)  # type: ignore
    except TypeError:
        # 老版 chat 不支持 max_tokens kwarg → 用默认值
        try:
            body = agents._llm.chat(system, [], user)
        except Exception as e:
            log.warning("gazette LLM fallback (default tokens) failed: %s", e)
            body = ""
    except Exception as e:
        log.warning("gazette LLM compose failed: %s", e)
        body = ""

    if not body or len(body.strip()) < 50:
        body = _fallback_body(events, npc.name, highlights, suppresses)
    title = f"小镇日报 · Day {events['day']} · {npc.name}主笔"
    return title, body


def _llm_npc_react(npc, rumor_claim: str, current_score: float, direction: str, gazette_excerpt: str) -> Optional[float]:
    """Ask one NPC: 'after reading the gazette, what's your new belief score (0-1)?'

    Returns the new score in [0, 1] or None if LLM unparseable.
    """
    import agents
    direction_label = {
        "highlight": "重点强调",
        "suppress":  "刻意淡化",
        "omit":      "完全回避",
    }.get(direction, "提到")
    system = (
        f"你是 NPC「{npc.name}」（{npc.role}），性格：{npc.persona}\n"
        f"此前你对以下谣言的相信度是 {current_score:.2f}（0=完全不信，1=深信不疑）：\n"
        f"  「{rumor_claim}」\n"
        f"今天小镇日报的主笔{direction_label}了这条消息。日报相关片段：\n"
        f"  {gazette_excerpt[:200]}\n\n"
        "请基于你的人设决定：读完日报后，你的新相信度是多少？"
        "只输出一个 0-1 之间的小数（保留 2 位），不要解释。"
        "记住：怀疑型人设变化幅度小；从众型人设变化幅度大；与你专长相关的话题你判断更独立。"
    )
    try:
        text = agents._llm.chat(system, [], "请输出新的相信度 0.00 - 1.00", max_tokens=20)
    except Exception as e:
        log.warning("npc react LLM failed for %s: %s", npc.npc_id, e)
        return None
    m = re.search(r"([01](?:\.\d+)?|0?\.\d+)", text or "")
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    return max(0.0, min(1.0, v))


def _apply_npc_reactions(rumor_ids: list[str], direction: str, gazette_excerpt: str) -> int:
    """For each (rumor, believer) pair, ask LLM for the new belief score.

    Falls back to mechanical ×1.2/×0.7 when LLM fails per-NPC.
    """
    if not rumor_ids:
        return 0
    factor_default = (
        settings.gazette_highlight_factor if direction == "highlight"
        else settings.gazette_suppress_factor
    )
    c = storage._conn()
    updated = 0
    for rumor_id in rumor_ids:
        rumor_row = c.execute("SELECT claim FROM rumor WHERE id=?", (rumor_id,)).fetchone()
        if not rumor_row:
            continue
        claim = rumor_row["claim"]
        believers = c.execute(
            "SELECT npc_id, score FROM rumor_belief WHERE rumor_id=?", (rumor_id,)
        ).fetchall()
        for b in believers:
            npc = state_manager.NPC_REGISTRY.get(b["npc_id"])
            cur_score = float(b["score"])
            new_score: Optional[float] = None
            if npc:
                new_score = _llm_npc_react(npc, claim, cur_score, direction, gazette_excerpt)
            if new_score is None:
                # fallback to mechanical multiplier
                new_score = max(0.0, min(1.0, cur_score * factor_default))
            c.execute(
                "UPDATE rumor_belief SET score=?, updated_ts=? WHERE rumor_id=? AND npc_id=?",
                (new_score, time.time(), rumor_id, b["npc_id"]),
            )
            updated += 1
            log.info(
                "npc_react %s rumor=%s %s: %.2f -> %.2f",
                b["npc_id"], rumor_id, direction, cur_score, new_score,
            )
    c.commit()
    return updated


def publish_today(player_id: str = "player") -> Optional[dict]:
    day = current_day()
    c = storage._conn()
    existing = c.execute("SELECT id FROM gazette WHERE day=?", (day,)).fetchone()
    if existing:
        log.info("gazette day=%d already published, skipping", day)
        return get_today()

    highlights, suppresses, payer = _resolve_pending_bribes(day)
    editor_id = current_editor(player_id)
    editor = {"npc_id": editor_id}
    events = _collect_today_events(day)

    title, body = _llm_compose(editor, events, highlights, suppresses)

    # MVP-7b: per-NPC belief rewrite, replacing the mechanical multiplier.
    # Use the gazette body as context excerpt for each NPC's LLM call.
    if highlights:
        n = _apply_npc_reactions(highlights, "highlight", body)
        log.info("gazette day=%d %d NPCs reacted to %d highlighted rumors", day, n, len(highlights))
    if suppresses:
        n = _apply_npc_reactions(suppresses, "suppress", body)
        log.info("gazette day=%d %d NPCs reacted to %d suppressed rumors", day, n, len(suppresses))

    cur = c.execute(
        """INSERT INTO gazette(day, author_npc, title, body, highlighted_rumors, suppressed_rumors,
                                bribe_applied, bribe_payer, created_ts)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (day, editor_id, title, body,
         json.dumps(highlights), json.dumps(suppresses),
         1 if (highlights or suppresses) else 0, payer, time.time()),
    )
    gid = cur.lastrowid
    c.commit()
    log.info("gazette publish day=%d author=%s highlights=%s suppresses=%s id=%s",
             day, editor_id, highlights, suppresses, gid)
    return get_today()
