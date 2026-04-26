"""Shared pytest fixtures.

Strategy:
- Every test runs against a *fresh* SQLite file in a temp directory.
- We patch `config.settings.db_path` BEFORE any module imports `storage`,
  and we reset `storage._LOCAL` so each test gets a brand-new connection.
- LLM is never called in tests — modules that try to call Anthropic are
  either monkey-patched here (`agents._llm.chat`) or avoided entirely.
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import pytest

# Add backend/ to sys.path so `import storage`, `import market`, ... work
# regardless of where pytest is invoked.
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    """Give each test its own SQLite file + log dir.

    Yields the path of the DB file. After the test, all backend modules'
    cached connections are reset so the next test starts clean.
    """
    db_file = tmp_path / "test_town.db"
    log_dir = tmp_path / "logs"
    log_dir.mkdir()

    # Patch settings BEFORE storage opens its connection.
    from config import settings
    monkeypatch.setattr(settings, "db_path", str(db_file))
    monkeypatch.setattr(settings, "log_dir", str(log_dir))

    # Reset the per-thread connection cache so the next _conn() reopens
    # against the new path.
    import storage
    storage._LOCAL = threading.local()
    storage.init_db()

    yield db_file

    # Tear down: close any per-thread connection on this thread.
    conn = getattr(storage._LOCAL, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    storage._LOCAL = threading.local()


@pytest.fixture
def stub_llm(monkeypatch):
    """Replace agents._llm.chat with a deterministic stub.

    Returns a list that captures every prompt sent to the "LLM", so tests
    can assert what was asked. Configure the canned reply via the
    `set_reply` callable on the returned object.
    """
    captured: list[dict] = []
    state = {"reply": "（默认存根回复）"}

    import agents

    def fake_chat(system, history, user_msg, max_tokens=512):
        captured.append({
            "system": system, "history": list(history),
            "user": user_msg, "max_tokens": max_tokens,
        })
        return state["reply"]

    monkeypatch.setattr(agents._llm, "chat", fake_chat)

    class _Handle:
        calls = captured

        def set_reply(self, text: str) -> None:
            state["reply"] = text

    return _Handle()


@pytest.fixture
def seeded_world(fresh_db):
    """Fresh DB + seeded assets + seeded NPCs + seeded rumors + wallet."""
    import market
    import portfolio
    import rumor_graph
    import state_manager

    n_assets = market.seed_initial()
    assert n_assets > 0
    portfolio.init_wallet("player")
    rumor_graph.seed_initial(list(state_manager.NPC_REGISTRY.values()))
    return {"db": fresh_db}
