import asyncio

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import agents
from agents import get_agent
from config import settings
from logger import get_logger
from models import DialogueRequest, DialogueResponse, NPCState
import futures
import gating
import gazette
import identity
import knowledge
import market
import memory
import mood
import options
import portfolio
import review
import strategy
import relationship_manager
import rumor_graph
import scheduler
import state_manager
import storage


log = get_logger()
app = FastAPI(title="AI-Town Backend", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def _startup() -> None:
    storage.init_db()
    seeded = rumor_graph.seed_initial(list(state_manager.NPC_REGISTRY.values()))
    log.info("seeded %d rumors", seeded)
    n_assets = market.seed_initial()
    log.info("seeded %d assets", n_assets)
    n_att = identity.seed_attitudes()
    log.info("seeded %d identity attitudes", n_att)
    portfolio.init_wallet()
    n_fut = futures.seed_initial()
    log.info("seeded %d futures contracts", n_fut)
    n_opt = options.seed_initial()
    log.info("seeded %d option contracts", n_opt)
    n_mem = memory.index_all_rumors()
    log.info("vector memory indexed %d rumor variants", n_mem)
    asyncio.create_task(scheduler.gossip_tick_loop())
    asyncio.create_task(scheduler.price_tick_loop())
    asyncio.create_task(scheduler.strategy_tick_loop())
    asyncio.create_task(scheduler.gazette_tick_loop())
    asyncio.create_task(scheduler.review_tick_loop())
    # First-day publish: trigger asynchronously so backend doesn't block on a 15s LLM call.
    asyncio.create_task(asyncio.to_thread(gazette.publish_today))
    log.info("AI-Town backend started on %s:%s (first-day gazette running in background)", settings.host, settings.port)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/npcs", response_model=list[NPCState])
def list_npcs(player_id: str = "player") -> list[NPCState]:
    return state_manager.list_all(player_id)


@app.post("/dialogue", response_model=DialogueResponse)
def dialogue(req: DialogueRequest) -> DialogueResponse:
    try:
        npc = state_manager.get(req.npc_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))

    affinity = storage.get_affinity(req.npc_id, req.player_id)
    relation = relationship_manager.level_for(affinity)

    agent = get_agent(npc)
    reply = agent.reply(req.player_id, req.message, affinity, relation)

    score, level, delta = relationship_manager.update(req.npc_id, req.player_id, req.message, reply)
    state_manager.touch(req.npc_id, req.message)

    cur_identity = identity.current(req.player_id)
    new_susp = relationship_manager.get_suspicion(req.npc_id, req.player_id)
    revealed = False
    reveal_text: str | None = None
    if cur_identity and cur_identity != "true_self":
        fit = identity.judge_message(npc, cur_identity, req.message)
        new_susp = relationship_manager.update_suspicion(req.npc_id, req.player_id, 0.5 - fit)
        relationship_manager.update_reputation(req.npc_id, req.player_id, {"可靠": fit * 0.1})
        log.info(
            "identity check npc=%s identity=%s fit=%.2f suspicion=%.2f",
            req.npc_id, cur_identity, fit, new_susp,
        )
        # Reveal: NPC 摊牌
        if new_susp >= settings.suspicion_reveal_threshold:
            ident_meta = identity.IDENTITIES.get(cur_identity, {})
            reveal_text = (
                f"（{npc.name} 突然停下来盯着你。）\n"
                f"「等等。你说自己是『{ident_meta.get('name', cur_identity)}』，"
                f"但我观察你这几次发言 — 真的是吗？"
                f"我看着你说话的样子，越来越像在演戏。」"
            )
            revealed = True
            # 反噬：信誉清零、所有 reputation 维度 -50
            for dim in ["诚信", "可靠", "有料", "严谨", "链上证据", "新颖", "合规", "时效", "基本面"]:
                relationship_manager.update_reputation(req.npc_id, req.player_id, {dim: -50})
            log.warning("REVEAL %s -> %s identity=%s suspicion=%.2f", req.npc_id, req.player_id, cur_identity, new_susp)
            # Trigger knowledge card
            knowledge.maybe_unlock(
                "first_reveal",
                {"npc_id": req.npc_id, "identity": cur_identity, "suspicion": new_susp},
                player_id=req.player_id,
            )
            # Reset suspicion to 0 to avoid repeat reveals (one-shot per NPC)
            relationship_manager.update_suspicion(req.npc_id, req.player_id, -new_susp)
            new_susp = 0.0

    # Mood adjustment from player keywords
    try:
        mood.from_player_message(req.npc_id, req.message)
    except Exception:
        log.exception("mood update failed (non-fatal)")

    log.info(
        "dialogue npc=%s player=%s delta=%+d score=%d level=%s",
        req.npc_id, req.player_id, delta, score, level,
    )

    return DialogueResponse(
        npc_id=req.npc_id,
        reply=reply,
        affinity=score,
        relation_level=level,
        delta=delta,
        suspicion=new_susp,
        revealed=revealed,
        reveal_text=reveal_text,
    )


@app.get("/rumors")
def list_rumors() -> list[dict]:
    return rumor_graph.list_all_rumors()


@app.get("/rumors/{npc_id}")
def list_npc_beliefs(npc_id: str) -> list[dict]:
    if npc_id not in state_manager.NPC_REGISTRY:
        raise HTTPException(status_code=404, detail=f"unknown npc_id: {npc_id}")
    return rumor_graph.list_npc_beliefs(npc_id)


class EavesdropRequest(BaseModel):
    npc_id: str
    player_id: str = "player"


class BatchDialogueItem(BaseModel):
    npc_id: str
    message: str


class BatchDialogueRequest(BaseModel):
    items: list[BatchDialogueItem]
    player_id: str = "player"


@app.post("/dialogue/batch")
def dialogue_batch(req: BatchDialogueRequest) -> dict:
    """Batch generate replies for multiple NPCs in a single LLM call (15.2.4)."""
    if not req.items:
        return {"replies": {}, "n_llm_calls": 0}
    if len(req.items) > 12:
        raise HTTPException(status_code=400, detail="batch size must be <= 12")

    # 构造 batch_reply 输入：拉每个 NPC 的 persona + recent history
    payload: list[dict] = []
    valid_items: list[BatchDialogueItem] = []
    for it in req.items:
        if it.npc_id not in state_manager.NPC_REGISTRY:
            continue
        npc = state_manager.NPC_REGISTRY[it.npc_id]
        rows = storage.recent_memory(it.npc_id, req.player_id, settings.short_memory_turns)
        history_text = " | ".join(
            f"[{r['role']}] {r['content'][:60]}" for r in rows[-4:]  # 只塞最近 4 轮，控 token
        )
        payload.append({
            "npc_id": it.npc_id,
            "npc_name": npc.name,
            "npc_role": npc.role,
            "npc_persona": npc.persona,
            "message": it.message,
            "history_text": history_text,
        })
        valid_items.append(it)

    replies = agents.batch_reply(payload)

    # 写入短期+长期记忆，触发关系/信誉更新（保持与 /dialogue 单条逻辑一致）
    out: list[dict] = []
    for it in valid_items:
        reply_text = replies.get(it.npc_id, "")
        npc = state_manager.NPC_REGISTRY[it.npc_id]
        # 写 SQLite
        storage.append_memory(it.npc_id, req.player_id, "player", it.message)
        storage.append_memory(it.npc_id, req.player_id, "npc", reply_text)
        # 同步到 vector memory
        try:
            import memory as _memory
            _memory.index_dialogue(it.npc_id, req.player_id, "player", it.message)
            _memory.index_dialogue(it.npc_id, req.player_id, "npc", reply_text)
        except Exception:
            pass
        # 短期 deque（如果该 NPC 的 SimpleAgent 已经实例化）
        agent = agents._AGENTS.get(it.npc_id)
        if agent:
            agent._short[req.player_id].append({"role": "user", "content": it.message})
            agent._short[req.player_id].append({"role": "assistant", "content": reply_text})
        # 简化：跳过 affinity / reputation / suspicion 更新（保留单条 /dialogue 路由处理这些）
        out.append({
            "npc_id": it.npc_id,
            "npc_name": npc.name,
            "reply": reply_text,
        })

    log.info("dialogue/batch player=%s items=%d (1 LLM call vs %d separate)",
             req.player_id, len(valid_items), len(valid_items))
    return {"replies": out, "n_llm_calls": 1, "n_npcs": len(valid_items)}


class BroadcastRequest(BaseModel):
    npc_id: str
    rumor_id: str
    player_id: str = "player"


@app.post("/broadcast")
def broadcast(req: BroadcastRequest) -> dict:
    """Player tells an NPC about a rumor. NPC LLM-decides new belief score."""
    if req.npc_id not in state_manager.NPC_REGISTRY:
        raise HTTPException(status_code=404, detail=f"unknown npc_id: {req.npc_id}")
    result = rumor_graph.player_broadcast(req.npc_id, req.rumor_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"unknown rumor: {req.rumor_id}")
    # 放风也算"在 NPC 面前发言"，加 1 点 suspicion（被发现你太爱传话）
    relationship_manager.update_suspicion(req.npc_id, req.player_id, 1.0)
    cards: list[dict] = []
    c = knowledge.maybe_unlock(
        "first_broadcast",
        {"npc_id": req.npc_id, "rumor_id": req.rumor_id, "delta": result["new_score"] - result["prev_score"]},
        player_id=req.player_id,
    )
    if c:
        cards.append(c)
    return {**result, "unlocked_cards": cards}


@app.post("/eavesdrop")
def eavesdrop(req: EavesdropRequest) -> dict:
    if req.npc_id not in state_manager.NPC_REGISTRY:
        raise HTTPException(status_code=404, detail=f"unknown npc_id: {req.npc_id}")
    belief = rumor_graph.pick_strongest_belief(req.npc_id)
    if belief is None:
        return {"npc_id": req.npc_id, "rumor_id": None, "variant_claim": None, "score": 0.0}
    log.info("eavesdrop player=%s npc=%s rumor=%s", req.player_id, req.npc_id, belief["rumor_id"])
    card = knowledge.maybe_unlock(
        "first_eavesdrop",
        {"npc_id": req.npc_id, "rumor_id": belief["rumor_id"], "claim": belief["variant_claim"]},
        player_id=req.player_id,
    )
    return {
        "npc_id": req.npc_id,
        "rumor_id": belief["rumor_id"],
        "variant_claim": belief["variant_claim"],
        "score": float(belief["score"]),
        "unlocked_card": card,
    }


@app.get("/identity/options")
def identity_options() -> list[dict]:
    return identity.list_options()


class IdentityChooseRequest(BaseModel):
    identity: str
    player_id: str = "player"


@app.post("/identity/choose")
def identity_choose(req: IdentityChooseRequest) -> dict:
    if req.identity not in identity.IDENTITIES:
        raise HTTPException(status_code=400, detail=f"unknown identity: {req.identity}")
    identity.choose(req.identity, req.player_id)
    card = knowledge.maybe_unlock(
        "identity_chosen",
        {"identity": req.identity, "name": identity.IDENTITIES[req.identity]["name"]},
        player_id=req.player_id,
    )
    log.info("identity chosen player=%s identity=%s", req.player_id, req.identity)
    return {"identity": req.identity, "unlocked_card": card}


@app.get("/identity/current")
def identity_current(player_id: str = "player") -> dict:
    cur = identity.current(player_id)
    return {"identity": cur, "name": identity.IDENTITIES[cur]["name"] if cur else None}


@app.get("/assets")
def list_assets() -> list[dict]:
    return market.list_assets()


@app.get("/assets/{symbol}/history")
def asset_history(symbol: str, limit: int = 120) -> list[dict]:
    if market.get_price(symbol) is None:
        raise HTTPException(status_code=404, detail=f"unknown symbol: {symbol}")
    return market.history(symbol, limit=max(1, min(1000, limit)))


@app.get("/portfolio")
def get_portfolio(player_id: str = "player") -> dict:
    return {
        **portfolio.get_pnl(player_id),
        "positions": portfolio.get_positions(player_id),
    }


class SpotOrderRequest(BaseModel):
    symbol: str
    side: str
    qty: float
    leverage: float = 1.0
    player_id: str = "player"


@app.post("/spot/order")
def spot_order(req: SpotOrderRequest) -> dict:
    if req.leverage > 1.0:
        try:
            gating.require_spot_margin(req.player_id)
        except gating.GateError as e:
            raise HTTPException(status_code=403, detail=str(e))
    try:
        result = portfolio.place_order(req.player_id, req.symbol, req.side, req.qty, leverage=req.leverage)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    cards: list[dict] = []
    if result["is_first_buy"]:
        c = knowledge.maybe_unlock(
            "first_buy",
            {"symbol": req.symbol, "qty": req.qty, "fill_price": result["fill_price"]},
            player_id=req.player_id,
        )
        if c:
            cards.append(c)
    if result.get("is_margin"):
        c = knowledge.maybe_unlock(
            "first_margin_buy",
            {"symbol": req.symbol, "qty": req.qty, "leverage": req.leverage,
             "fill_price": result["fill_price"]},
            player_id=req.player_id,
        )
        if c:
            cards.append(c)
    if result["is_first_sell"]:
        c = knowledge.maybe_unlock(
            "first_sell",
            {"symbol": req.symbol, "qty": req.qty, "fill_price": result["fill_price"],
             "realized_pnl": result["realized_pnl"]},
            player_id=req.player_id,
        )
        if c:
            cards.append(c)
    if result["realized_pnl"] < 0:
        c = knowledge.maybe_unlock(
            "first_loss",
            {"symbol": req.symbol, "realized_pnl": result["realized_pnl"]},
            player_id=req.player_id,
        )
        if c:
            cards.append(c)
    elif result["realized_pnl"] > 0:
        c = knowledge.maybe_unlock(
            "first_profit",
            {"symbol": req.symbol, "realized_pnl": result["realized_pnl"]},
            player_id=req.player_id,
        )
        if c:
            cards.append(c)

    pos = result["position"]
    if pos["qty"] > 0 and result["total_assets"] > 0:
        cur_price = market.get_price(req.symbol) or 0.0
        ratio = (pos["qty"] * cur_price) / result["total_assets"]
        if ratio >= 0.8:
            c = knowledge.maybe_unlock(
                "first_full_position",
                {"symbol": req.symbol, "ratio": ratio},
                player_id=req.player_id,
            )
            if c:
                cards.append(c)

    return {**result, "unlocked_cards": cards}


@app.get("/portfolio/margin")
def get_margin_summary(player_id: str = "player") -> dict:
    rows = storage._conn().execute(
        """SELECT symbol, qty, avg_price, leverage, borrowed, maintenance_margin
             FROM position WHERE player_id=? AND leverage > 1.0 AND qty > 0""",
        (player_id,),
    ).fetchall()
    positions = []
    for r in rows:
        cur = market.get_price(r["symbol"]) or 0.0
        qty = float(r["qty"])
        market_value = qty * cur
        equity = market_value - float(r["borrowed"])
        positions.append({
            "symbol": r["symbol"], "qty": qty, "avg_price": float(r["avg_price"]),
            "leverage": float(r["leverage"]), "borrowed": float(r["borrowed"]),
            "maintenance_margin": float(r["maintenance_margin"]),
            "current_price": cur, "market_value": market_value, "equity": equity,
            "headroom": equity - float(r["maintenance_margin"]),
        })
    return {
        "positions": positions,
        "total_borrowed": sum(p["borrowed"] for p in positions),
        "total_maintenance_margin": sum(p["maintenance_margin"] for p in positions),
        "total_equity": sum(p["equity"] for p in positions),
    }


@app.get("/knowledge")
def list_knowledge(player_id: str = "player") -> list[dict]:
    return knowledge.list_cards(player_id)


@app.get("/knowledge/{card_id}")
def get_knowledge_card(card_id: int, player_id: str = "player") -> dict:
    card = knowledge.get_card(card_id, player_id)
    if not card:
        raise HTTPException(status_code=404, detail="card not found")
    return card


@app.get("/reputation/{npc_id}")
def get_reputation(npc_id: str, player_id: str = "player") -> dict:
    if npc_id not in state_manager.NPC_REGISTRY:
        raise HTTPException(status_code=404, detail=f"unknown npc_id: {npc_id}")
    return {
        "npc_id": npc_id,
        "reputation": relationship_manager.get_reputation(npc_id, player_id),
        "suspicion": relationship_manager.get_suspicion(npc_id, player_id),
        "identity_buff": identity.attitude_to(npc_id, player_id),
    }


# ---- Futures routes -------------------------------------------------------

@app.get("/futures/contracts")
def futures_contracts(active_only: bool = True) -> list[dict]:
    return futures.list_contracts(active_only=active_only)


@app.get("/futures/positions")
def futures_positions(player_id: str = "player", is_sim: bool = False) -> list[dict]:
    return futures.list_positions(player_id, is_sim=is_sim)


class FuturesOpenRequest(BaseModel):
    contract_id: str
    side: str
    qty: float
    is_sim: bool = False
    player_id: str = "player"


@app.post("/futures/open")
def futures_open(req: FuturesOpenRequest) -> dict:
    try:
        if req.is_sim:
            gating.require_futures_sim(req.player_id)
        else:
            gating.require_futures_real(req.player_id)
    except gating.GateError as e:
        raise HTTPException(status_code=403, detail=str(e))
    try:
        result = futures.open_position(
            req.player_id, req.contract_id, req.side, req.qty, is_sim=req.is_sim,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    cards: list[dict] = []
    if not req.is_sim:
        c = knowledge.maybe_unlock(
            "first_futures_open",
            {"contract_id": req.contract_id, "side": req.side, "qty": req.qty},
            player_id=req.player_id,
        )
        if c:
            cards.append(c)
    return {**result, "unlocked_cards": cards}


class FuturesCloseRequest(BaseModel):
    contract_id: str
    qty: float
    is_sim: bool = False
    player_id: str = "player"


@app.post("/futures/close")
def futures_close(req: FuturesCloseRequest) -> dict:
    try:
        result = futures.close_position(req.player_id, req.contract_id, req.qty, is_sim=req.is_sim)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    cards: list[dict] = []
    if req.is_sim:
        st = futures.sim_status(req.player_id)
        if st["graduated"]:
            c = knowledge.maybe_unlock(
                "first_sim_grad",
                {"grad_count": st["grad_count"], "threshold": st["threshold"]},
                player_id=req.player_id,
            )
            if c:
                cards.append(c)
    return {**result, "unlocked_cards": cards}


class FuturesRolloverRequest(BaseModel):
    from_contract: str
    to_contract: str
    is_sim: bool = False
    player_id: str = "player"


@app.post("/futures/rollover")
def futures_rollover(req: FuturesRolloverRequest) -> dict:
    try:
        result = futures.rollover(req.player_id, req.from_contract, req.to_contract, is_sim=req.is_sim)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    cards: list[dict] = []
    c = knowledge.maybe_unlock(
        "first_rollover",
        {"from": req.from_contract, "to": req.to_contract},
        player_id=req.player_id,
    )
    if c:
        cards.append(c)
    return {**result, "unlocked_cards": cards}


@app.get("/futures/sim/status")
def futures_sim_status(player_id: str = "player") -> dict:
    return futures.sim_status(player_id)


@app.get("/level")
def get_level(player_id: str = "player") -> dict:
    return gating.status(player_id)


# ---- Options routes -------------------------------------------------------

@app.get("/options/chain")
def options_chain(symbol: str | None = None) -> list[dict]:
    return options.list_chain(symbol)


@app.get("/options/positions")
def options_positions(player_id: str = "player") -> list[dict]:
    return options.list_positions(player_id)


@app.get("/options/combos")
def options_combos(player_id: str = "player") -> list[dict]:
    return options.detect_combos(player_id)


class OptionBuyRequest(BaseModel):
    contract_id: str
    qty: float
    side: str = "long"
    player_id: str = "player"


@app.post("/options/buy")
def options_buy(req: OptionBuyRequest) -> dict:
    try:
        gating.require_options_long(req.player_id)
    except gating.GateError as e:
        raise HTTPException(status_code=403, detail=str(e))
    try:
        result = options.buy(req.player_id, req.contract_id, req.qty, side=req.side)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    contract = options.get_contract(req.contract_id) or {}
    cards: list[dict] = []
    if req.side == "short":
        # first_option_sell card (high priority — Risk of Ruin warning)
        c = knowledge.maybe_unlock(
            "first_option_sell",
            {"contract_id": req.contract_id, "premium": result.get("premium_paid"),
             "seller_margin": result.get("seller_margin")},
            player_id=req.player_id,
        )
        if c: cards.append(c)
    else:
        # long-only cards
        c = knowledge.maybe_unlock(
            "first_option_buy",
            {"contract_id": req.contract_id, "premium": result.get("premium_paid")},
            player_id=req.player_id,
        )
        if c: cards.append(c)
        opt_type = contract.get("opt_type", "")
        if opt_type == "call":
            c = knowledge.maybe_unlock(
                "first_call",
                {"contract_id": req.contract_id, "delta": contract.get("delta")},
                player_id=req.player_id,
            )
            if c: cards.append(c)
        elif opt_type == "put":
            c = knowledge.maybe_unlock(
                "first_put",
                {"contract_id": req.contract_id, "delta": contract.get("delta")},
                player_id=req.player_id,
            )
            if c: cards.append(c)
        intrinsic = contract.get("intrinsic", 0.0)
        if intrinsic <= 0:
            c = knowledge.maybe_unlock(
                "first_otm",
                {"contract_id": req.contract_id, "intrinsic": intrinsic, "premium": result.get("premium_paid")},
                player_id=req.player_id,
            )
            if c: cards.append(c)

    # Combo detection runs after every order
    try:
        combos = options.detect_combos(req.player_id)
        if combos:
            c = knowledge.maybe_unlock(
                "first_combo_recognized",
                {"combos": [c["combo_type"] for c in combos]},
                player_id=req.player_id,
            )
            if c: cards.append(c)
            for combo in combos:
                if combo["combo_type"] in ("long_straddle", "short_straddle"):
                    c = knowledge.maybe_unlock(
                        "first_straddle",
                        {"combo": combo["combo_type"], "symbol": combo["symbol"], "strike": combo["strike"]},
                        player_id=req.player_id,
                    )
                    if c: cards.append(c)
                    break
    except Exception:
        log.exception("combo detect post-order failed (non-fatal)")
    return {**result, "unlocked_cards": cards}


class OptionCloseRequest(BaseModel):
    contract_id: str
    qty: float
    player_id: str = "player"


@app.post("/options/close")
def options_close(req: OptionCloseRequest) -> dict:
    try:
        result = options.close(req.player_id, req.contract_id, req.qty)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    cards: list[dict] = []
    pnl = result.get("realized_pnl", 0.0)
    if pnl < 0:
        # check if loss is mostly time decay (price moved <1% but premium dropped)
        contract = options.get_contract(req.contract_id) or {}
        c = knowledge.maybe_unlock(
            "first_theta_loss",
            {"contract_id": req.contract_id, "realized_pnl": pnl, "theta": contract.get("theta")},
            player_id=req.player_id,
        )
        if c: cards.append(c)
    elif pnl > 0:
        c = knowledge.maybe_unlock(
            "first_option_profit",
            {"contract_id": req.contract_id, "realized_pnl": pnl},
            player_id=req.player_id,
        )
        if c: cards.append(c)
    return {**result, "unlocked_cards": cards}


# ---- Strategy routes -------------------------------------------------------

@app.get("/strategy/cards")
def strategy_cards() -> list[dict]:
    return strategy.list_cards()


@app.get("/strategy/instances")
def strategy_instances(player_id: str = "player") -> list[dict]:
    return strategy.list_instances(player_id)


class StrategyCreateRequest(BaseModel):
    card_type: str
    symbol: str
    params: dict
    allocated_cash: float
    player_id: str = "player"


@app.post("/strategy/create")
def strategy_create(req: StrategyCreateRequest) -> dict:
    try:
        result = strategy.create(req.player_id, req.card_type, req.symbol, req.params, req.allocated_cash)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    cards: list[dict] = []
    c = knowledge.maybe_unlock(
        "first_strategy",
        {"card_type": req.card_type, "symbol": req.symbol, "params": req.params,
         "allocated": req.allocated_cash},
        player_id=req.player_id,
    )
    if c:
        cards.append(c)
    return {**result, "unlocked_cards": cards}


class StrategyStatusRequest(BaseModel):
    status: str
    player_id: str = "player"


@app.post("/strategy/{sid}/status")
def strategy_status(sid: int, req: StrategyStatusRequest) -> dict:
    try:
        ok = strategy.set_status(sid, req.status, req.player_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not ok:
        raise HTTPException(status_code=404, detail="strategy not found")
    inst = strategy.get(sid, req.player_id) or {}
    cards: list[dict] = []
    # 失效检测：停时如果亏 + 连亏标志命中
    if req.status == "stopped" and inst.get("realized_pnl", 0) < 0:
        c = knowledge.maybe_unlock(
            "first_strategy_loss",
            {"sid": sid, "realized_pnl": inst.get("realized_pnl"), "n_trades": inst.get("n_trades")},
            player_id=req.player_id,
        )
        if c: cards.append(c)
        # 过拟合警示：连亏 5+ 单 + 总单数 < 10
        if inst.get("n_trades", 0) >= 5 and inst.get("n_trades", 0) < 10:
            c = knowledge.maybe_unlock(
                "first_overfit",
                {"sid": sid, "n_trades": inst.get("n_trades"), "pnl": inst.get("realized_pnl")},
                player_id=req.player_id,
            )
            if c: cards.append(c)
    return {**inst, "unlocked_cards": cards}


# ---- Gazette routes -------------------------------------------------------

@app.get("/gazette/today")
def gazette_today(player_id: str = "player") -> dict:
    g = gazette.get_today()
    if not g:
        return {"day": gazette.current_day(), "published": False}
    knowledge.maybe_unlock(
        "first_gazette_read",
        {"day": g["day"], "author": g["author_npc"], "title": g["title"]},
        player_id=player_id,
    )
    return {**g, "published": True}


@app.get("/gazette/history")
def gazette_history(limit: int = 20) -> list[dict]:
    return gazette.list_history(limit)


@app.get("/gazette/editor")
def gazette_editor(player_id: str = "player") -> dict:
    return gazette.editor_summary(player_id)


class GazetteBribeRequest(BaseModel):
    rumor_id: str
    direction: str
    player_id: str = "player"


@app.post("/gazette/bribe")
def gazette_bribe(req: GazetteBribeRequest) -> dict:
    try:
        result = gazette.request_bribe(req.player_id, req.rumor_id, req.direction)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    cards: list[dict] = []
    c = knowledge.maybe_unlock("first_bribe", result, player_id=req.player_id)
    if c:
        cards.append(c)
    return {**result, "unlocked_cards": cards}


# ---- Review routes -------------------------------------------------------

# ---- NPC Conversation routes --------------------------------------------

@app.get("/conversations/recent")
def conversations_recent(limit: int = 20) -> list[dict]:
    rows = storage._conn().execute(
        "SELECT session_id, speaker_id, listener_id, rumor_id, text, ts FROM npc_conversation "
        "ORDER BY ts DESC LIMIT ?",
        (max(1, min(200, limit)),),
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/npcs/{npc_id}/mood")
def npc_mood(npc_id: str) -> dict:
    if npc_id not in state_manager.NPC_REGISTRY:
        raise HTTPException(status_code=404, detail=f"unknown npc_id: {npc_id}")
    m = mood.get(npc_id)
    return {"npc_id": npc_id, "mood": m, "emoji": mood.emoji_for(m)}


# ---- Memory routes -------------------------------------------------------

@app.get("/memory/search")
def memory_search(q: str, limit: int = 5, npc_id: str | None = None) -> list[dict]:
    return memory.search(q, limit=limit, npc_id=npc_id)


# ---- Review routes -------------------------------------------------------

@app.get("/review/list")
def review_list(player_id: str = "player", limit: int = 20) -> list[dict]:
    return review.list_reports(player_id, limit)


@app.get("/review/{period_type}/{period_index}")
def review_get(period_type: str, period_index: int, player_id: str = "player") -> dict:
    if period_type not in ("week", "season"):
        raise HTTPException(status_code=400, detail=f"invalid period_type: {period_type}")
    r = review.get_report(player_id, period_type, period_index)
    if not r:
        raise HTTPException(status_code=404, detail="report not found")
    knowledge.maybe_unlock(
        "first_review_read",
        {"period_type": period_type, "period_index": period_index, "title": r["title"]},
        player_id=player_id,
    )
    return r


@app.post("/review/generate_now")
def review_generate_now(player_id: str = "player") -> dict:
    """Manual trigger for testing or for players impatient to see a report."""
    r = review.publish_weekly(player_id)
    return {"weekly": r}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=settings.host, port=settings.port, reload=True)
