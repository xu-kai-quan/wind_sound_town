import sqlite3
import threading
import time
from typing import Iterable

from config import settings


_LOCAL = threading.local()


def _conn() -> sqlite3.Connection:
    c = getattr(_LOCAL, "conn", None)
    if c is None:
        c = sqlite3.connect(
            settings.db_path,
            check_same_thread=False,
            timeout=10.0,           # 等待锁释放 10s 而非立刻报错
            isolation_level=None,   # autocommit 模式，避免长事务持锁
        )
        c.row_factory = sqlite3.Row
        # WAL：读写并发不互斥，多线程友好
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA busy_timeout=10000")
        _LOCAL.conn = c
    return c


def init_db() -> None:
    c = _conn()
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            npc_id TEXT NOT NULL,
            player_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            ts REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_memory_npc_player ON memory(npc_id, player_id, ts);

        CREATE TABLE IF NOT EXISTS affinity (
            npc_id TEXT NOT NULL,
            player_id TEXT NOT NULL,
            score INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL,
            PRIMARY KEY (npc_id, player_id)
        );

        CREATE TABLE IF NOT EXISTS rumor (
            id TEXT PRIMARY KEY,
            claim TEXT NOT NULL,
            topic TEXT NOT NULL,
            origin_npc TEXT NOT NULL,
            truth REAL NOT NULL,
            created_ts REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS rumor_belief (
            rumor_id TEXT NOT NULL,
            npc_id TEXT NOT NULL,
            score REAL NOT NULL,
            variant_claim TEXT NOT NULL,
            updated_ts REAL NOT NULL,
            PRIMARY KEY (rumor_id, npc_id)
        );
        CREATE INDEX IF NOT EXISTS idx_belief_npc ON rumor_belief(npc_id, updated_ts);
        CREATE INDEX IF NOT EXISTS idx_belief_rumor ON rumor_belief(rumor_id);

        CREATE TABLE IF NOT EXISTS cover_identity (
            player_id TEXT PRIMARY KEY,
            identity TEXT NOT NULL,
            chosen_ts REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS identity_attitude (
            npc_id TEXT NOT NULL,
            identity TEXT NOT NULL,
            attitude_delta REAL NOT NULL,
            PRIMARY KEY (npc_id, identity)
        );

        CREATE TABLE IF NOT EXISTS reputation (
            npc_id TEXT NOT NULL,
            player_id TEXT NOT NULL,
            dim TEXT NOT NULL,
            score REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (npc_id, player_id, dim)
        );
        CREATE TABLE IF NOT EXISTS suspicion (
            npc_id TEXT NOT NULL,
            player_id TEXT NOT NULL,
            score REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (npc_id, player_id)
        );

        CREATE TABLE IF NOT EXISTS asset (
            symbol TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            sigma REAL NOT NULL,
            topic TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS price_tick (
            symbol TEXT NOT NULL,
            ts REAL NOT NULL,
            price REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_price_tick ON price_tick(symbol, ts);

        CREATE TABLE IF NOT EXISTS wallet (
            player_id TEXT PRIMARY KEY,
            cash REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS position (
            player_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            qty REAL NOT NULL,
            avg_price REAL NOT NULL,
            PRIMARY KEY (player_id, symbol)
        );
        CREATE TABLE IF NOT EXISTS trade (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL,
            qty REAL NOT NULL,
            price REAL NOT NULL,
            ts REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_trade_player ON trade(player_id, ts);

        CREATE TABLE IF NOT EXISTS knowledge_card (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id TEXT NOT NULL,
            card_type TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            unlocked_ts REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS knowledge_seen (
            player_id TEXT NOT NULL,
            card_type TEXT NOT NULL,
            PRIMARY KEY (player_id, card_type)
        );

        CREATE TABLE IF NOT EXISTS futures_contract (
            id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            month TEXT NOT NULL,
            multiplier REAL NOT NULL,
            margin_rate REAL NOT NULL,
            initial_basis REAL NOT NULL,
            created_ts REAL NOT NULL,
            expiry_ts REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_fut_symbol ON futures_contract(symbol, month);

        CREATE TABLE IF NOT EXISTS futures_position (
            player_id TEXT NOT NULL,
            contract_id TEXT NOT NULL,
            side TEXT NOT NULL,
            qty REAL NOT NULL,
            avg_price REAL NOT NULL,
            margin REAL NOT NULL,
            is_sim INTEGER NOT NULL DEFAULT 0,
            opened_ts REAL NOT NULL,
            PRIMARY KEY (player_id, contract_id, is_sim)
        );

        CREATE TABLE IF NOT EXISTS sim_wallet (
            player_id TEXT PRIMARY KEY,
            cash REAL NOT NULL,
            grad_count INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS option_contract (
            id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            opt_type TEXT NOT NULL,         -- 'call' or 'put'
            strike REAL NOT NULL,
            expiry_ts REAL NOT NULL,
            iv REAL NOT NULL DEFAULT 0.30,
            created_ts REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_opt_symbol ON option_contract(symbol, expiry_ts);

        CREATE TABLE IF NOT EXISTS option_position (
            player_id TEXT NOT NULL,
            contract_id TEXT NOT NULL,
            qty REAL NOT NULL,
            avg_premium REAL NOT NULL,
            opened_ts REAL NOT NULL,
            PRIMARY KEY (player_id, contract_id)
        );

        CREATE TABLE IF NOT EXISTS strategy_instance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id TEXT NOT NULL,
            card_type TEXT NOT NULL,        -- grid / mean_revert / trend
            symbol TEXT NOT NULL,
            params_json TEXT NOT NULL,
            status TEXT NOT NULL,           -- running / paused / stopped
            allocated_cash REAL NOT NULL,
            cash_used REAL NOT NULL DEFAULT 0,
            position_qty REAL NOT NULL DEFAULT 0,
            position_avg REAL NOT NULL DEFAULT 0,
            realized_pnl REAL NOT NULL DEFAULT 0,
            n_trades INTEGER NOT NULL DEFAULT 0,
            last_action_ts REAL NOT NULL DEFAULT 0,
            created_ts REAL NOT NULL,
            state_json TEXT NOT NULL DEFAULT '{}'  -- per-strategy mutable state
        );
        CREATE INDEX IF NOT EXISTS idx_strat_player ON strategy_instance(player_id, status);

        CREATE TABLE IF NOT EXISTS gazette (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day INTEGER NOT NULL,
            author_npc TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            highlighted_rumors TEXT NOT NULL DEFAULT '[]',
            suppressed_rumors TEXT NOT NULL DEFAULT '[]',
            bribe_applied INTEGER NOT NULL DEFAULT 0,
            bribe_payer TEXT,
            created_ts REAL NOT NULL,
            UNIQUE(day)
        );
        CREATE INDEX IF NOT EXISTS idx_gazette_day ON gazette(day);

        CREATE TABLE IF NOT EXISTS bribe_pending (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id TEXT NOT NULL,
            rumor_id TEXT NOT NULL,
            direction TEXT NOT NULL,
            paid_cash REAL NOT NULL,
            paid_via TEXT NOT NULL,
            target_day INTEGER NOT NULL,
            consumed INTEGER NOT NULL DEFAULT 0,
            created_ts REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_bribe_target ON bribe_pending(target_day, consumed);

        CREATE TABLE IF NOT EXISTS world_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS npc_mood (
            npc_id TEXT PRIMARY KEY,
            happy REAL NOT NULL DEFAULT 0.0,
            angry REAL NOT NULL DEFAULT 0.0,
            anxious REAL NOT NULL DEFAULT 0.0,
            updated_ts REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS npc_conversation (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            speaker_id TEXT NOT NULL,
            listener_id TEXT NOT NULL,
            rumor_id TEXT,
            text TEXT NOT NULL,
            ts REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_npc_conv_session ON npc_conversation(session_id);
        CREATE INDEX IF NOT EXISTS idx_npc_conv_ts ON npc_conversation(ts DESC);

        CREATE TABLE IF NOT EXISTS review_report (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id TEXT NOT NULL,
            period_type TEXT NOT NULL,      -- 'week' / 'season'
            period_index INTEGER NOT NULL,  -- 第几周 / 第几季度
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            metrics_json TEXT NOT NULL DEFAULT '{}',
            should_have_learned TEXT NOT NULL DEFAULT '[]',
            created_ts REAL NOT NULL,
            UNIQUE(player_id, period_type, period_index)
        );
        CREATE INDEX IF NOT EXISTS idx_review_player ON review_report(player_id, period_type, period_index DESC);
        """
    )
    _ensure_column(c, "position", "leverage",           "REAL NOT NULL DEFAULT 1.0")
    _ensure_column(c, "position", "borrowed",           "REAL NOT NULL DEFAULT 0.0")
    _ensure_column(c, "position", "maintenance_margin", "REAL NOT NULL DEFAULT 0.0")
    _ensure_column(c, "option_position", "side",          "TEXT NOT NULL DEFAULT 'long'")
    _ensure_column(c, "option_position", "seller_margin", "REAL NOT NULL DEFAULT 0.0")
    c.commit()


def _ensure_column(c: sqlite3.Connection, table: str, col: str, decl: str) -> None:
    cols = {row["name"] for row in c.execute(f"PRAGMA table_info({table})")}
    if col not in cols:
        c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")


def append_memory(npc_id: str, player_id: str, role: str, content: str) -> None:
    c = _conn()
    c.execute(
        "INSERT INTO memory(npc_id, player_id, role, content, ts) VALUES (?, ?, ?, ?, ?)",
        (npc_id, player_id, role, content, time.time()),
    )
    c.commit()


def recent_memory(npc_id: str, player_id: str, limit: int) -> list[sqlite3.Row]:
    c = _conn()
    rows = c.execute(
        "SELECT role, content, ts FROM memory WHERE npc_id=? AND player_id=? ORDER BY ts DESC LIMIT ?",
        (npc_id, player_id, limit),
    ).fetchall()
    return list(reversed(rows))


def get_affinity(npc_id: str, player_id: str) -> int:
    c = _conn()
    row = c.execute(
        "SELECT score FROM affinity WHERE npc_id=? AND player_id=?",
        (npc_id, player_id),
    ).fetchone()
    return int(row["score"]) if row else 0


def set_affinity(npc_id: str, player_id: str, score: int) -> None:
    c = _conn()
    c.execute(
        """
        INSERT INTO affinity(npc_id, player_id, score, updated_at) VALUES (?, ?, ?, ?)
        ON CONFLICT(npc_id, player_id) DO UPDATE SET score=excluded.score, updated_at=excluded.updated_at
        """,
        (npc_id, player_id, score, time.time()),
    )
    c.commit()


def all_affinities() -> Iterable[sqlite3.Row]:
    return _conn().execute("SELECT npc_id, player_id, score FROM affinity").fetchall()
