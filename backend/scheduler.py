import asyncio
from typing import Optional

import agents
import futures
import gazette
import knowledge
import market
import options
import portfolio
import review
import rumor_graph
import state_manager
import strategy
from config import settings
from logger import get_logger


log = get_logger()


def run_one_gossip_tick() -> Optional[dict]:
    """Two NPCs have a multi-turn conversation about a rumor (generative-agents style).

    Each tick:
    1. Random pair of NPCs
    2. Speaker picks their strongest belief
    3. LLM generates 6 turns (3 each) of in-character dialogue
    4. Persist all turns to npc_conversation table
    5. Listener absorbs rumor with mood/score adjustment
    """
    import json
    import time
    import mood as _mood

    npcs = list(state_manager.NPC_REGISTRY.values())
    pair = rumor_graph.random_pair(npcs)
    if not pair:
        return None
    speaker, listener = pair
    belief = rumor_graph.pick_strongest_belief(speaker.npc_id)
    if belief is None:
        log.info("gossip skip: %s has no beliefs yet", speaker.npc_id)
        return None
    rumor_id = belief["rumor_id"]
    speaker_score = float(belief["score"])
    speaker_variant = belief["variant_claim"]

    # Multi-turn conversation
    turns = agents.multi_turn_conversation(speaker, listener, speaker_variant, turns=3)

    # Persist all turns
    import storage as _storage
    session_id = f"conv_{int(time.time() * 1000)}_{speaker.npc_id}_{listener.npc_id}"
    c = _storage._conn()
    for t in turns:
        sp = t["speaker_id"]
        ot = listener.npc_id if sp == speaker.npc_id else speaker.npc_id
        c.execute(
            "INSERT INTO npc_conversation(session_id, speaker_id, listener_id, rumor_id, text, ts) VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, sp, ot, rumor_id, t["text"], time.time()),
        )

    # Listener absorbs rumor (use last text spoken by listener if any, else speaker's last)
    last_listener_text = next(
        (t["text"] for t in reversed(turns) if t["speaker_id"] == listener.npc_id),
        turns[-1]["text"] if turns else speaker_variant,
    )
    new_score = rumor_graph.absorb(listener.npc_id, rumor_id, last_listener_text, speaker_score)

    # Mood: a chat → mild +happy for both (social fulfillment)
    _mood.adjust(speaker.npc_id, {"happy": 0.05})
    _mood.adjust(listener.npc_id, {"happy": 0.05})

    log.info(
        "conv %s <-> %s rumor=%s turns=%d listener_score=%.2f",
        speaker.npc_id, listener.npc_id, rumor_id, len(turns), new_score,
    )
    return {
        "session_id": session_id,
        "speaker": speaker.npc_id,
        "listener": listener.npc_id,
        "rumor_id": rumor_id,
        "turns": turns,
        "listener_score": new_score,
    }


async def gossip_tick_loop() -> None:
    log.info("gossip tick loop started, interval=%ds", settings.gossip_tick_seconds)
    while True:
        await asyncio.sleep(settings.gossip_tick_seconds)
        try:
            await asyncio.to_thread(run_one_gossip_tick)
        except Exception:
            log.exception("gossip tick failed")


def run_one_price_tick() -> dict:
    prices = market.step_one_tick()

    # spot margin liquidations
    spot_liq = portfolio.check_liquidations()
    for r in spot_liq:
        knowledge.maybe_unlock("first_liquidation", r, player_id="player")

    # futures expiry settlement (auto-close + may seed new contracts)
    settled = futures.settle_expired()
    if settled:
        for sym in {r["contract_id"].split("-")[0] for r in settled}:
            futures._ensure_two_contracts_for(sym)

    # futures liquidations (real + sim)
    fut_liq_real = futures.check_liquidations(player_id="player", is_sim=False)
    fut_liq_sim  = futures.check_liquidations(player_id="player", is_sim=True)
    for r in fut_liq_real:
        knowledge.maybe_unlock("first_liquidation", r, player_id="player")

    # option seller liquidations (MVP-5b)
    opt_seller_liq = options.check_seller_liquidations(player_id="player")
    for r in opt_seller_liq:
        knowledge.maybe_unlock("first_seller_liquidation", r, player_id="player")

    return {
        "prices": prices,
        "spot_liquidations": spot_liq,
        "futures_liquidations_real": fut_liq_real,
        "futures_liquidations_sim": fut_liq_sim,
        "option_seller_liquidations": opt_seller_liq,
        "expired_settled": settled,
    }


async def price_tick_loop() -> None:
    log.info("price tick loop started, interval=%ds", settings.price_tick_seconds)
    while True:
        await asyncio.sleep(settings.price_tick_seconds)
        try:
            await asyncio.to_thread(run_one_price_tick)
        except Exception:
            log.exception("price tick failed")


def run_one_strategy_tick() -> int:
    return strategy.run_one_strategy_tick()


async def strategy_tick_loop() -> None:
    log.info("strategy tick loop started, interval=%ds", settings.strategy_tick_seconds)
    while True:
        await asyncio.sleep(settings.strategy_tick_seconds)
        try:
            await asyncio.to_thread(run_one_strategy_tick)
        except Exception:
            log.exception("strategy tick failed")


def run_one_gazette_tick() -> Optional[dict]:
    return gazette.publish_today()


async def gazette_tick_loop() -> None:
    log.info("gazette tick loop started, interval=%ds", settings.gazette_day_seconds)
    while True:
        await asyncio.sleep(settings.gazette_day_seconds)
        try:
            await asyncio.to_thread(run_one_gazette_tick)
        except Exception:
            log.exception("gazette tick failed")


def run_one_review_tick() -> Optional[dict]:
    """Each game-week boundary: weekly report. Each season boundary: seasonal too."""
    weekly = review.publish_weekly()
    seasonal = None
    # 仅在新季度第一周时发季度复盘
    cur_week = review.current_week()
    if cur_week % settings.review_season_weeks == 1 and cur_week > 1:
        seasonal = review.publish_seasonal()
    return {"weekly": weekly, "seasonal": seasonal}


async def review_tick_loop() -> None:
    interval = settings.gazette_day_seconds * settings.review_week_days  # 7 game days = 4200s by default
    log.info("review tick loop started, interval=%ds (1 game week)", interval)
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(run_one_review_tick)
        except Exception:
            log.exception("review tick failed")
