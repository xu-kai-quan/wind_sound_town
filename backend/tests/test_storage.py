"""Storage layer: schema bootstrap, migrations, basic read/write."""
from __future__ import annotations


def test_init_db_creates_all_tables(fresh_db):
    import storage
    rows = storage._conn().execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {r["name"] for r in rows}
    expected = {
        "memory", "affinity", "rumor", "rumor_belief",
        "cover_identity", "identity_attitude",
        "reputation", "suspicion",
        "asset", "price_tick", "wallet", "position", "trade",
        "knowledge_card", "knowledge_seen",
        "futures_contract", "futures_position", "sim_wallet",
        "option_contract", "option_position",
        "strategy_instance",
        "gazette", "bribe_pending", "world_meta",
        "npc_mood", "npc_conversation",
        "review_report",
    }
    missing = expected - names
    assert not missing, f"missing tables: {missing}"


def test_position_migration_added_leverage_columns(fresh_db):
    import storage
    cols = {
        r["name"]
        for r in storage._conn().execute("PRAGMA table_info(position)")
    }
    assert "leverage" in cols
    assert "borrowed" in cols
    assert "maintenance_margin" in cols


def test_option_position_has_seller_columns(fresh_db):
    import storage
    cols = {
        r["name"]
        for r in storage._conn().execute("PRAGMA table_info(option_position)")
    }
    assert "side" in cols
    assert "seller_margin" in cols


def test_memory_append_and_read(fresh_db):
    import storage
    storage.append_memory("npc_a", "player", "player", "你好")
    storage.append_memory("npc_a", "player", "npc", "你好呀")
    storage.append_memory("npc_a", "player", "player", "今天天气好")
    rows = storage.recent_memory("npc_a", "player", limit=10)
    assert len(rows) == 3
    # ordered ascending after reversal
    contents = [r["content"] for r in rows]
    assert contents == ["你好", "你好呀", "今天天气好"]


def test_affinity_default_zero_and_update(fresh_db):
    import storage
    assert storage.get_affinity("npc_a", "player") == 0
    storage.set_affinity("npc_a", "player", 42)
    assert storage.get_affinity("npc_a", "player") == 42
    # update path (ON CONFLICT)
    storage.set_affinity("npc_a", "player", 17)
    assert storage.get_affinity("npc_a", "player") == 17


def test_pragma_wal_enabled(fresh_db):
    import storage
    row = storage._conn().execute("PRAGMA journal_mode").fetchone()
    assert row[0].lower() == "wal"
