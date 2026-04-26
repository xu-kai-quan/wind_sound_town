"""Periodic review reports: weekly + seasonal data-driven retrospectives.

每周复盘：从 trade / position / knowledge / strategy 表抓真实数据，
LLM 用韩稳（风控视角）+ 林筱（数据视角）双视角写 ~600 字。

每季度复盘（4 周）：更深度，加上"应学未学"知识卡盘点。
"""
import json
import time
from typing import Optional

from config import settings
from logger import get_logger
import gazette
import knowledge
import storage


log = get_logger()


def current_week(player_id: str = "player") -> int:
    """游戏第几周（1-based）。基于 gazette 的 first_gazette_ts 计算。"""
    return (gazette.current_day() - 1) // settings.review_week_days + 1


def current_season(player_id: str = "player") -> int:
    return (current_week(player_id) - 1) // settings.review_season_weeks + 1


def _week_bounds(week: int) -> tuple[float, float]:
    start_day = (week - 1) * settings.review_week_days + 1
    end_day = week * settings.review_week_days
    start_ts = gazette._world_start_ts() + (start_day - 1) * settings.gazette_day_seconds
    end_ts = gazette._world_start_ts() + end_day * settings.gazette_day_seconds
    return start_ts, end_ts


def _collect_trade_metrics(player_id: str, ts_start: float, ts_end: float) -> dict:
    """Aggregate spot trades within the period."""
    c = storage._conn()
    rows = c.execute(
        "SELECT symbol, side, qty, price, ts FROM trade WHERE player_id=? AND ts BETWEEN ? AND ? ORDER BY ts",
        (player_id, ts_start, ts_end),
    ).fetchall()
    if not rows:
        return {"n_trades": 0, "by_symbol": {}, "n_liquidations": 0, "best_trade": None, "worst_trade": None}
    by_symbol: dict[str, dict] = {}
    n_liq = 0
    # 简化：按 symbol 配对买卖，未配对的留作浮仓（不算入 realized）
    for r in rows:
        sym = r["symbol"]
        b = by_symbol.setdefault(sym, {"buys": [], "sells": [], "realized_pnl": 0.0})
        if r["side"] == "buy":
            b["buys"].append({"qty": float(r["qty"]), "price": float(r["price"]), "ts": float(r["ts"])})
        elif r["side"] == "sell":
            b["sells"].append({"qty": float(r["qty"]), "price": float(r["price"]), "ts": float(r["ts"])})
        elif r["side"] == "liquidate":
            n_liq += 1
            b["sells"].append({"qty": float(r["qty"]), "price": float(r["price"]), "ts": float(r["ts"])})
    # FIFO 配对计 realized
    individual_pnls: list[dict] = []
    for sym, b in by_symbol.items():
        buys = b["buys"][:]
        for s in b["sells"]:
            qty_left = s["qty"]
            while qty_left > 0 and buys:
                bb = buys[0]
                use = min(qty_left, bb["qty"])
                pnl = (s["price"] - bb["price"]) * use
                b["realized_pnl"] += pnl
                individual_pnls.append({"symbol": sym, "pnl": pnl, "qty": use})
                bb["qty"] -= use
                qty_left -= use
                if bb["qty"] <= 0:
                    buys.pop(0)
    individual_pnls.sort(key=lambda x: x["pnl"])
    by_symbol_clean = {sym: round(b["realized_pnl"], 2) for sym, b in by_symbol.items()}
    return {
        "n_trades": len(rows),
        "n_liquidations": n_liq,
        "by_symbol": by_symbol_clean,
        "best_trade": individual_pnls[-1] if individual_pnls else None,
        "worst_trade": individual_pnls[0] if individual_pnls else None,
        "total_realized_pnl": round(sum(by_symbol_clean.values()), 2),
    }


def _collect_knowledge_progress(player_id: str, ts_start: float, ts_end: float) -> dict:
    """How many cards unlocked this period, and which expected ones are still missing."""
    c = storage._conn()
    unlocked_in_period = c.execute(
        "SELECT card_type, title FROM knowledge_card WHERE player_id=? AND unlocked_ts BETWEEN ? AND ?",
        (player_id, ts_start, ts_end),
    ).fetchall()
    all_unlocked = {row["card_type"] for row in c.execute(
        "SELECT card_type FROM knowledge_seen WHERE player_id=?", (player_id,)
    ).fetchall()}
    # 应学未学：根据玩家做过的事推断
    should = []
    has_trades = c.execute("SELECT 1 FROM trade WHERE player_id=? LIMIT 1", (player_id,)).fetchone()
    has_margin = c.execute("SELECT 1 FROM position WHERE player_id=? AND leverage > 1 LIMIT 1", (player_id,)).fetchone()
    has_futures = c.execute("SELECT 1 FROM futures_position WHERE player_id=? LIMIT 1", (player_id,)).fetchone()
    has_options = c.execute("SELECT 1 FROM option_position WHERE player_id=? LIMIT 1", (player_id,)).fetchone()
    has_options_short = c.execute(
        "SELECT 1 FROM option_position WHERE player_id=? AND side='short' LIMIT 1", (player_id,)
    ).fetchone()
    has_strategy = c.execute("SELECT 1 FROM strategy_instance WHERE player_id=? LIMIT 1", (player_id,)).fetchone()
    expected = []
    if has_trades:
        expected += ["first_buy", "first_sell"]
    if has_margin:
        expected += ["first_margin_buy"]
    if has_futures:
        expected += ["first_futures_open"]
    if has_options:
        expected += ["first_option_buy", "first_otm"]
    if has_options_short:
        expected += ["first_option_sell"]
    if has_strategy:
        expected += ["first_strategy"]
    should = [k for k in expected if k not in all_unlocked]
    return {
        "unlocked_this_period": [{"type": r["card_type"], "title": r["title"]} for r in unlocked_in_period],
        "should_have_learned": should,
        "total_unlocked": len(all_unlocked),
    }


def _collect_strategy_metrics(player_id: str, ts_start: float, ts_end: float) -> dict:
    rows = storage._conn().execute(
        "SELECT id, card_type, symbol, status, realized_pnl, n_trades FROM strategy_instance "
        "WHERE player_id=? AND created_ts <= ?",
        (player_id, ts_end),
    ).fetchall()
    return {
        "n_strategies": len(rows),
        "active": [dict(r) for r in rows if r["status"] == "running"],
        "stopped": [dict(r) for r in rows if r["status"] == "stopped"],
    }


def _collect_metrics(player_id: str, ts_start: float, ts_end: float) -> dict:
    return {
        "trades": _collect_trade_metrics(player_id, ts_start, ts_end),
        "knowledge": _collect_knowledge_progress(player_id, ts_start, ts_end),
        "strategies": _collect_strategy_metrics(player_id, ts_start, ts_end),
    }


def _fallback_body(period: str, week: int, metrics: dict) -> str:
    t = metrics["trades"]
    k = metrics["knowledge"]
    lines = [f"【{period} 复盘 · 第 {week} 周（系统模板版）】", ""]
    lines.append(f"本周成交: {t['n_trades']} 笔；强平: {t['n_liquidations']} 次")
    lines.append(f"实现盈亏: ¥{t['total_realized_pnl']:+.2f}")
    if t["by_symbol"]:
        lines.append("按标的分解：")
        for sym, pnl in t["by_symbol"].items():
            lines.append(f"  {sym}: ¥{pnl:+.2f}")
    if t["best_trade"]:
        lines.append(f"最赚的一笔: {t['best_trade']['symbol']} ¥{t['best_trade']['pnl']:+.2f}")
    if t["worst_trade"]:
        lines.append(f"最亏的一笔: {t['worst_trade']['symbol']} ¥{t['worst_trade']['pnl']:+.2f}")
    lines.append("")
    lines.append(f"知识卡: 本周新解锁 {len(k['unlocked_this_period'])} 张，累计 {k['total_unlocked']} 张")
    if k["should_have_learned"]:
        lines.append("⚠ 应学未学的卡片：")
        for c in k["should_have_learned"]:
            lines.append(f"  - {c}")
    return "\n".join(lines)


def _llm_compose(period_type: str, week: int, metrics: dict) -> tuple[str, str]:
    """LLM 双视角撰写：韩稳风控 + 林筱数据。"""
    import agents
    period_label = "本周" if period_type == "week" else "本季度"
    persona = (
        "你需要扮演两位 NPC 联袂为玩家写一份交易复盘报告：\n"
        "- **韩稳**（风控合规总监）：从仓位管理、风险敞口、止损纪律角度评论\n"
        "- **林筱**（量化研究员）：从数据、概率、统计显著性角度评论\n\n"
        f"这是玩家{period_label}的真实交易数据。请根据数据写复盘，"
        "不要编造数字。结构：\n"
        "1. 一句话总评（韩稳口吻）\n"
        "2. 数据摘要（林筱口吻）\n"
        "3. 最赚一笔/最亏一笔的归因（两人交替）\n"
        "4. 应学未学的知识卡提醒（韩稳口吻）\n"
        "5. 下周建议（林筱口吻）\n\n"
        "约 500 字。两人对话/称呼可清楚区分（如「韩稳：……」「林筱：……」）。"
        "禁止说『稳赚』『一定』。"
    )
    try:
        body = agents._llm.chat(persona, [], json.dumps(metrics, ensure_ascii=False), max_tokens=1200)
    except Exception as e:
        log.warning("review LLM compose failed: %s", e)
        body = ""
    if not body or len(body.strip()) < 100:
        body = _fallback_body(period_label, week, metrics)
    title = f"{period_label}复盘 · 第 {week} {'周' if period_type == 'week' else '季度'}"
    return title, body


def get_report(player_id: str, period_type: str, period_index: int) -> Optional[dict]:
    row = storage._conn().execute(
        "SELECT * FROM review_report WHERE player_id=? AND period_type=? AND period_index=?",
        (player_id, period_type, period_index),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
    d["should_have_learned"] = json.loads(d.pop("should_have_learned") or "[]")
    return d


def list_reports(player_id: str = "player", limit: int = 20) -> list[dict]:
    rows = storage._conn().execute(
        "SELECT id, period_type, period_index, title, created_ts FROM review_report "
        "WHERE player_id=? ORDER BY created_ts DESC LIMIT ?",
        (player_id, max(1, min(100, limit))),
    ).fetchall()
    return [dict(r) for r in rows]


def publish_weekly(player_id: str = "player") -> Optional[dict]:
    """Generate report for the most recently completed week (current_week - 1)."""
    cur_week = current_week(player_id)
    target_week = max(1, cur_week - 1)  # 上一周已结束的
    c = storage._conn()
    existing = c.execute(
        "SELECT id FROM review_report WHERE player_id=? AND period_type='week' AND period_index=?",
        (player_id, target_week),
    ).fetchone()
    if existing:
        log.info("weekly review week=%d already exists", target_week)
        return get_report(player_id, "week", target_week)
    ts_start, ts_end = _week_bounds(target_week)
    metrics = _collect_metrics(player_id, ts_start, ts_end)
    title, body = _llm_compose("week", target_week, metrics)
    cur = c.execute(
        """INSERT INTO review_report(player_id, period_type, period_index, title, body, metrics_json, should_have_learned, created_ts)
             VALUES (?, 'week', ?, ?, ?, ?, ?, ?)""",
        (player_id, target_week, title, body,
         json.dumps(metrics, ensure_ascii=False),
         json.dumps(metrics["knowledge"]["should_have_learned"]),
         time.time()),
    )
    log.info("weekly review published week=%d id=%s", target_week, cur.lastrowid)
    c.commit()
    return get_report(player_id, "week", target_week)


def publish_seasonal(player_id: str = "player") -> Optional[dict]:
    cur_season = current_season(player_id)
    target_season = max(1, cur_season - 1)
    c = storage._conn()
    existing = c.execute(
        "SELECT id FROM review_report WHERE player_id=? AND period_type='season' AND period_index=?",
        (player_id, target_season),
    ).fetchone()
    if existing:
        return get_report(player_id, "season", target_season)
    # 季度 = 4 周
    season_start_week = (target_season - 1) * settings.review_season_weeks + 1
    season_end_week = target_season * settings.review_season_weeks
    ts_start, _ = _week_bounds(season_start_week)
    _, ts_end = _week_bounds(season_end_week)
    metrics = _collect_metrics(player_id, ts_start, ts_end)
    title, body = _llm_compose("season", target_season, metrics)
    cur = c.execute(
        """INSERT INTO review_report(player_id, period_type, period_index, title, body, metrics_json, should_have_learned, created_ts)
             VALUES (?, 'season', ?, ?, ?, ?, ?, ?)""",
        (player_id, target_season, title, body,
         json.dumps(metrics, ensure_ascii=False),
         json.dumps(metrics["knowledge"]["should_have_learned"]),
         time.time()),
    )
    log.info("seasonal review published season=%d id=%s", target_season, cur.lastrowid)
    c.commit()
    return get_report(player_id, "season", target_season)
