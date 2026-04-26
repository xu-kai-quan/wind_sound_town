import random
import time
from typing import Optional

from logger import get_logger
import storage


log = get_logger()


SEED_ASSETS: list[dict] = [
    {"symbol": "NVDA", "name": "英伟达",       "price": 480.0,  "sigma": 0.020, "topic": "NVDA"},
    {"symbol": "TSLA", "name": "特斯拉",       "price": 220.0,  "sigma": 0.030, "topic": "Macro"},
    {"symbol": "ETH",  "name": "以太坊",       "price": 3500.0, "sigma": 0.040, "topic": "ETH"},
    {"symbol": "HSI",  "name": "恒生指数 ETF", "price": 18.0,   "sigma": 0.015, "topic": "Macro"},
    {"symbol": "GOLD", "name": "黄金 ETF",     "price": 540.0,  "sigma": 0.008, "topic": "Regulation"},
]

ALPHA = 0.005   # rumor belief pressure coefficient
BETA  = 0.001   # player flow pressure coefficient

POSITIVE_WORDS = ("涨", "获批", "超预期", "利好", "暴涨", "看多", "突破", "牛")
NEGATIVE_WORDS = ("跌", "不及", "严查", "暴跌", "崩", "看空", "辞职", "减仓", "熊")


def seed_initial() -> int:
    c = storage._conn()
    n = 0
    for a in SEED_ASSETS:
        existing = c.execute("SELECT 1 FROM asset WHERE symbol=?", (a["symbol"],)).fetchone()
        if existing:
            continue
        c.execute(
            "INSERT INTO asset(symbol, name, price, sigma, topic) VALUES (?, ?, ?, ?, ?)",
            (a["symbol"], a["name"], a["price"], a["sigma"], a["topic"]),
        )
        c.execute(
            "INSERT INTO price_tick(symbol, ts, price) VALUES (?, ?, ?)",
            (a["symbol"], time.time(), a["price"]),
        )
        n += 1
    c.commit()
    return n


def list_assets() -> list[dict]:
    rows = storage._conn().execute(
        "SELECT symbol, name, price, sigma, topic FROM asset ORDER BY symbol"
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        change = _change_pct(r["symbol"], r["price"], window_seconds=24 * 3600)
        out.append({
            "symbol": r["symbol"], "name": r["name"], "price": float(r["price"]),
            "sigma": float(r["sigma"]), "topic": r["topic"], "change_pct": change,
        })
    return out


def get_price(symbol: str) -> Optional[float]:
    row = storage._conn().execute("SELECT price FROM asset WHERE symbol=?", (symbol,)).fetchone()
    return float(row["price"]) if row else None


def history(symbol: str, limit: int = 120) -> list[dict]:
    rows = storage._conn().execute(
        "SELECT ts, price FROM price_tick WHERE symbol=? ORDER BY ts DESC LIMIT ?",
        (symbol, limit),
    ).fetchall()
    return [{"ts": float(r["ts"]), "price": float(r["price"])} for r in reversed(rows)]


def _change_pct(symbol: str, current: float, window_seconds: float) -> float:
    cutoff = time.time() - window_seconds
    row = storage._conn().execute(
        "SELECT price FROM price_tick WHERE symbol=? AND ts<=? ORDER BY ts DESC LIMIT 1",
        (symbol, cutoff),
    ).fetchone()
    if not row:
        return 0.0
    base = float(row["price"])
    if base == 0:
        return 0.0
    return (current - base) / base


def sentiment_for(claim: str) -> float:
    if not claim:
        return 0.0
    s = 0.0
    if any(w in claim for w in POSITIVE_WORDS):
        s += 0.5
    if any(w in claim for w in NEGATIVE_WORDS):
        s -= 0.5
    return s


def belief_pressure(topic: str) -> float:
    rows = storage._conn().execute(
        """SELECT r.claim, b.score FROM rumor r
             LEFT JOIN rumor_belief b ON b.rumor_id = r.id
             WHERE r.topic = ?""",
        (topic,),
    ).fetchall()
    if not rows:
        return 0.0
    pressure = 0.0
    for r in rows:
        if r["score"] is None:
            continue
        pressure += sentiment_for(r["claim"]) * float(r["score"])
    return max(-1.0, min(1.0, pressure / 3.0))


def _recent_player_flow(symbol: str, window_seconds: float = 60.0) -> float:
    cutoff = time.time() - window_seconds
    row = storage._conn().execute(
        """SELECT COALESCE(SUM(CASE side WHEN 'buy' THEN qty ELSE -qty END), 0) AS net
             FROM trade WHERE symbol=? AND ts>=?""",
        (symbol, cutoff),
    ).fetchone()
    return float(row["net"]) if row else 0.0


def step_one_tick() -> dict[str, float]:
    c = storage._conn()
    rows = c.execute("SELECT symbol, price, sigma, topic FROM asset").fetchall()
    now = time.time()
    out: dict[str, float] = {}
    for r in rows:
        symbol = r["symbol"]
        price = float(r["price"])
        sigma = float(r["sigma"])
        topic = r["topic"]
        bp = belief_pressure(topic)
        flow = _recent_player_flow(symbol)
        delta = (
            ALPHA * bp * price
            + BETA * flow
            + random.gauss(0.0, sigma * price)
        )
        new_price = max(0.01, price + delta)
        c.execute("UPDATE asset SET price=? WHERE symbol=?", (new_price, symbol))
        c.execute(
            "INSERT INTO price_tick(symbol, ts, price) VALUES (?, ?, ?)",
            (symbol, now, new_price),
        )
        out[symbol] = new_price
    c.commit()
    return out
