# AI-Town for Finance · 风声小镇

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![Godot 4.5](https://img.shields.io/badge/godot-4.5-478CBF.svg)](https://godotengine.org/)
[![Tests: 92 passing](https://img.shields.io/badge/tests-92%20passing-brightgreen.svg)](backend/tests/)
[![LLM: Claude / MiniMax](https://img.shields.io/badge/LLM-Claude%20%7C%20MiniMax-D97757.svg)](https://www.anthropic.com/)
[![中文 README](https://img.shields.io/badge/README-中文-lightgrey.svg)](README.md)

> An open-source **multi-agent simulation game** where 12 NPCs powered by **Claude / MiniMax LLMs** gossip, form opinions, and trade in a sandbox stock market.
> The player walks in, eavesdrops, plants rumors, and trades — every sentence you say can be retold, distorted, and priced in by the town.
> It's also a teaching town: from spot to options, from leverage to quant, knowledge hides in NPC chitchat and knowledge cards, and the player learns from real virtual positions of their own.

<img width="960" height="540" alt="AI-Town gameplay screenshot" src="https://github.com/user-attachments/assets/817b2a14-1a5f-4b2f-9f24-013281b4f725" />

---

## What makes it different

Most "AI town" demos are tech demos — agents wandering, chatting, doing chores. This one has **stakes**:

- 🗣️ **Rumors propagate as a graph.** Each NPC has a `believer` set and emits `variant_claim`s — the same rumor mutates as it travels through different personas.
- 💰 **Talk moves prices.** A 5-second market tick reads net rumor sentiment and pushes spot prices accordingly. You whisper "NVDA missed guidance" to one NPC and watch it ripple.
- 🕵️ **Identity & suspicion.** You pick a cover (private fund intern / freelance reporter / quant grad student / …); telling stories that don't match your role raises `suspicion`, NPCs share less, and the gossip graph closes off.
- 📰 **Daily Gazette.** The most-trusted NPC writes a daily town newspaper that biases everyone else's prior on rumors (×1.2 if pushed, ×0.7 if buried). You can bribe the editor.
- 📈 **Real instruments.** Spot, leveraged spot, futures (with rollover), options (BS-priced + Greeks + combo recognition), 4 quant strategy cards executing in a backend tick loop.
- 🧠 **Memory that survives.** Per-NPC short-term `deque` (10 turns) + long-term **Qdrant** (in-memory) vector retrieval, so NPCs remember what you told them last session.

## Stack

| Layer | Tech |
|---|---|
| LLM | Anthropic SDK · works with Claude or any Anthropic-API-compatible gateway (MiniMax, etc.) |
| Backend | FastAPI · Pydantic v2 · 5 asyncio tick loops (gossip / price / strategy / gazette / review) |
| Storage | SQLite (WAL) · Qdrant in-memory for vector recall |
| Frontend | Godot 4.5 · GDScript · Kenney pixel art (CC0) |
| Tests | pytest · 92 cases · CI on Python 3.11 + 3.12 |

See [TECH_STACK.md](TECH_STACK.md) for the long version.

---

## Quick start

### One-time setup

1. Install **Godot 4.5 Standard** (not the .NET edition).
2. Install Python deps:
   ```bash
   cd backend
   python -m venv .venv
   .venv\Scripts\activate          # Windows
   pip install -r requirements.txt
   pip install qdrant-client       # optional but recommended (vector memory)
   ```
3. Configure [backend/.env](backend/.env) (copy from `.env.example`):
   ```env
   ANTHROPIC_API_KEY=sk-...
   ANTHROPIC_BASE_URL=                    # leave blank for official Anthropic
                                          # or https://api.minimaxi.com/anthropic for MiniMax
   ANTHROPIC_MODEL=claude-sonnet-4-6      # or MiniMax-M2.7, etc.
   ```

### Every run (two steps)

**Step 1 — backend:**
```bash
cd backend
python main.py
```
You should see:
```
seeded 5 rumors / 5 assets / 12 identity attitudes
seeded 10 futures contracts / 50 option contracts
qdrant in-memory collection initialized
gossip / price / strategy / gazette / review tick loops started
INFO: Application startup complete.
```
Backend listens on `http://127.0.0.1:8000`.

**Step 2 — Godot:**
1. Open [agents-ai/project.godot](agents-ai/project.godot) in Godot 4.5.
2. First open takes 5–10s to import pixel assets.
3. Hit **F5**. First time it asks "Select Main Scene" → pick `scenes/main.tscn`.

---

## Controls

| Key | Action |
|---|---|
| WASD | Walk |
| E | Talk to nearest NPC |
| Q | Eavesdrop the rumor that NPC is currently telling |
| 1 / 2 / 3 / 4 | Spot / futures / options / quant strategy panels |
| 5 / 6 / 7 | Daily Gazette / review report / knowledge graph |
| F1 | Help |
| F11 | Fullscreen |
| Esc | Close current panel |

> Number keys instead of letters so `S` (walk down) doesn't fight with the strategy panel.

---

## A 5-minute play loop

1. Pick **Private Fund Intern** at the start (lowest suspicion, easiest onboarding).
2. Press **1** → NVDA → buy 5 shares → triggers the *"Your first long position"* knowledge card.
3. Walk to an NPC, press **E**, chat a few turns → see how different personas reply.
4. Press **Q** on a few NPCs → same rumor, different mouths, different versions.
5. Press **5** → today's Gazette written by the highest-trust NPC.
6. After 10 trades you'll level up to L2 → open a 2× leverage long → triggers *"Leverage is a magnifier"*.
7. Press **7** → all knowledge cards unlocked so far.

---

## API surface (selected)

| Category | Routes |
|---|---|
| Health / NPCs | `GET /health` · `GET /npcs` |
| Dialogue | `POST /dialogue` · `POST /dialogue/batch` · `POST /broadcast` · `POST /eavesdrop` |
| Rumors | `GET /rumors` · `GET /rumors/{npc_id}` |
| Identity | `GET /identity/options` · `POST /identity/choose` · `GET /reputation/{npc_id}` |
| Spot | `GET /assets` · `GET /portfolio` · `POST /spot/order` |
| Futures | `GET /futures/contracts` · `POST /futures/open` · `POST /futures/close` · `POST /futures/rollover` |
| Options | `GET /options/chain` · `POST /options/buy` · `POST /options/close` · `GET /options/combos` |
| Quant | `GET /strategy/cards` · `POST /strategy/create` · `POST /strategy/{sid}/status` |
| Gazette | `GET /gazette/today` · `GET /gazette/history` · `POST /gazette/bribe` |
| Review | `GET /review/list` · `GET /review/{period_type}/{period_index}` |
| Knowledge | `GET /knowledge` · `GET /knowledge/{card_id}` |
| Memory | `GET /memory/search?q=...` |

```bash
curl -X POST http://127.0.0.1:8000/dialogue \
  -H "Content-Type: application/json" \
  -d '{"npc_id":"mentor_01","message":"hi, what are you working on?"}'
```

---

## Tests

```bash
cd backend
pytest
# 92 passed in ~5s
```

Tests cover storage / market sim / option Black–Scholes / rumor graph / portfolio orders / HTTP API. Zero LLM calls — they all run on stub clients + temp SQLite.

CI: [.github/workflows/backend-tests.yml](.github/workflows/backend-tests.yml) runs on Python 3.11 + 3.12.

---

## Status

- ✅ FastAPI backend + Anthropic SDK + short-term deque + long-term SQLite
- ✅ Rumor graph + NPC visit ticks + player eavesdrop / plant
- ✅ Reputation vectors + identity system + suspicion / cover-blow penalties
- ✅ Spot / leverage / futures (with sim-trade sandbox) / options (with combo recognition)
- ✅ 4 quant strategy cards + backend execution engine
- ✅ Daily Gazette + weekly / quarterly review reports
- ✅ Knowledge cards: auto-trigger + LLM-personalized copy
- ✅ Qdrant vector memory (in-memory, zero external deps)
- ✅ Kenney pixel art integration
- ⏳ NewGame+ seed sharing / cross-run knowledge graph inheritance

---

## License

Code: MIT. Pixel art: [Kenney.nl](https://kenney.nl) CC0.

If you use this for research or build on it, citation is appreciated — see [CITATION.cff](CITATION.cff).
