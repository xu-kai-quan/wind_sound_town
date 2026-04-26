"""Futures: spot+basis pricing, margin trading, expiry settlement, sim sandbox."""
import random
import time
from typing import Optional

from config import settings
from logger import get_logger
import market
import storage


log = get_logger()


SECONDS_PER_DAY = 24 * 3600


def _ensure_two_contracts_for(symbol: str) -> int:
    """Make sure each spot symbol has at least 2 active contracts (current + next month)."""
    c = storage._conn()
    now = time.time()
    n_added = 0
    rows = c.execute(
        "SELECT id, expiry_ts FROM futures_contract WHERE symbol=? AND expiry_ts > ? ORDER BY expiry_ts",
        (symbol, now),
    ).fetchall()
    active = list(rows)
    while len(active) < 2:
        nth = len(active)
        if active:
            base_expiry = max(r["expiry_ts"] for r in active)
            new_expiry = base_expiry + settings.futures_contract_days * SECONDS_PER_DAY
        else:
            new_expiry = now + settings.futures_contract_days * SECONDS_PER_DAY
        month_label = time.strftime("%y%m", time.localtime(new_expiry))
        cid = f"{symbol}-{month_label}"
        # 已退市同名合约不会冲突，因 expiry_ts 不同 → ID 也不同
        existing = c.execute("SELECT 1 FROM futures_contract WHERE id=?", (cid,)).fetchone()
        if existing:
            break
        # 远月合约 basis 更大；近月小
        initial_basis = 0.03 + 0.05 * nth + random.uniform(-0.01, 0.01)
        c.execute(
            """INSERT INTO futures_contract(id, symbol, month, multiplier, margin_rate, initial_basis, created_ts, expiry_ts)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (cid, symbol, month_label, settings.futures_multiplier,
             settings.futures_margin_rate, initial_basis, now, new_expiry),
        )
        active.append({"id": cid, "expiry_ts": new_expiry})
        n_added += 1
    c.commit()
    return n_added


def seed_initial() -> int:
    """Seed 2 contracts per spot symbol on startup."""
    c = storage._conn()
    rows = c.execute("SELECT symbol FROM asset").fetchall()
    total = 0
    for r in rows:
        total += _ensure_two_contracts_for(r["symbol"])
    return total


def list_contracts(active_only: bool = True) -> list[dict]:
    sql = "SELECT * FROM futures_contract"
    args: tuple = ()
    if active_only:
        sql += " WHERE expiry_ts > ?"
        args = (time.time(),)
    sql += " ORDER BY symbol, expiry_ts"
    rows = storage._conn().execute(sql, args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["price"] = price_of(d)
        d["spot_price"] = market.get_price(d["symbol"]) or 0.0
        d["days_to_expiry"] = max(0.0, (d["expiry_ts"] - time.time()) / SECONDS_PER_DAY)
        out.append(d)
    return out


def get_contract(contract_id: str) -> Optional[dict]:
    row = storage._conn().execute("SELECT * FROM futures_contract WHERE id=?", (contract_id,)).fetchone()
    return dict(row) if row else None


def price_of(contract: dict) -> float:
    """futures = spot * (1 + basis(t)), basis decays linearly to 0 at expiry."""
    spot = market.get_price(contract["symbol"]) or 0.0
    if spot <= 0:
        return 0.0
    now = time.time()
    total_life = contract["expiry_ts"] - contract["created_ts"]
    remaining = max(0.0, contract["expiry_ts"] - now)
    decay = (remaining / total_life) if total_life > 0 else 0.0
    basis = contract["initial_basis"] * decay
    return spot * (1.0 + basis)


def _wallet_table(is_sim: bool) -> str:
    return "sim_wallet" if is_sim else "wallet"


def _wallet_cash(player_id: str, is_sim: bool) -> float:
    c = storage._conn()
    table = _wallet_table(is_sim)
    row = c.execute(f"SELECT cash FROM {table} WHERE player_id=?", (player_id,)).fetchone()
    if row is None:
        if is_sim:
            c.execute("INSERT INTO sim_wallet(player_id, cash) VALUES (?, ?)", (player_id, settings.sim_initial_cash))
        else:
            c.execute("INSERT INTO wallet(player_id, cash) VALUES (?, ?)", (player_id, settings.initial_cash))
        c.commit()
        return float(settings.sim_initial_cash if is_sim else settings.initial_cash)
    return float(row["cash"])


def _set_wallet_cash(player_id: str, is_sim: bool, cash: float) -> None:
    storage._conn().execute(
        f"UPDATE {_wallet_table(is_sim)} SET cash=? WHERE player_id=?", (cash, player_id),
    )


def _get_position(player_id: str, contract_id: str, is_sim: bool) -> Optional[dict]:
    row = storage._conn().execute(
        "SELECT * FROM futures_position WHERE player_id=? AND contract_id=? AND is_sim=?",
        (player_id, contract_id, 1 if is_sim else 0),
    ).fetchone()
    return dict(row) if row else None


def _upsert_position(player_id, contract_id, side, qty, avg_price, margin, is_sim):
    c = storage._conn()
    existing = _get_position(player_id, contract_id, is_sim)
    if existing:
        if qty <= 0:
            c.execute(
                "DELETE FROM futures_position WHERE player_id=? AND contract_id=? AND is_sim=?",
                (player_id, contract_id, 1 if is_sim else 0),
            )
            return
        c.execute(
            """UPDATE futures_position SET side=?, qty=?, avg_price=?, margin=?
                 WHERE player_id=? AND contract_id=? AND is_sim=?""",
            (side, qty, avg_price, margin, player_id, contract_id, 1 if is_sim else 0),
        )
    else:
        c.execute(
            """INSERT INTO futures_position(player_id, contract_id, side, qty, avg_price, margin, is_sim, opened_ts)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (player_id, contract_id, side, qty, avg_price, margin, 1 if is_sim else 0, time.time()),
        )


def open_position(player_id: str, contract_id: str, side: str, qty: float, is_sim: bool = False) -> dict:
    if side not in ("long", "short"):
        raise ValueError(f"invalid side: {side}")
    if qty <= 0:
        raise ValueError("qty must be positive")
    contract = get_contract(contract_id)
    if not contract:
        raise ValueError(f"unknown contract: {contract_id}")
    if contract["expiry_ts"] <= time.time():
        raise ValueError(f"contract expired: {contract_id}")

    price = price_of(contract)
    notional = price * qty * contract["multiplier"]
    margin_required = notional * contract["margin_rate"]
    cash = _wallet_cash(player_id, is_sim)
    if margin_required > cash:
        raise ValueError(f"insufficient margin: need {margin_required:.2f}, have {cash:.2f}")

    pos = _get_position(player_id, contract_id, is_sim)
    if pos:
        if pos["side"] != side:
            raise ValueError(f"existing {pos['side']} position; close first or use opposite contract")
        new_qty = pos["qty"] + qty
        new_avg = (pos["qty"] * pos["avg_price"] + qty * price) / new_qty
        new_margin = pos["margin"] + margin_required
    else:
        new_qty, new_avg, new_margin = qty, price, margin_required

    cash -= margin_required
    _set_wallet_cash(player_id, is_sim, cash)
    _upsert_position(player_id, contract_id, side, new_qty, new_avg, new_margin, is_sim)
    storage._conn().commit()
    log.info("FUT OPEN%s %s %s %s qty=%g @ %.4f margin=%.2f",
             "[SIM]" if is_sim else "", player_id, contract_id, side, qty, price, margin_required)
    return {
        "contract_id": contract_id, "side": side, "qty": new_qty,
        "avg_price": new_avg, "margin": new_margin, "fill_price": price,
        "cash_after": cash, "is_sim": is_sim,
    }


def close_position(player_id: str, contract_id: str, qty: float, is_sim: bool = False) -> dict:
    pos = _get_position(player_id, contract_id, is_sim)
    if not pos:
        raise ValueError(f"no position on {contract_id}")
    if qty <= 0 or qty > pos["qty"]:
        raise ValueError(f"invalid qty: must be in (0, {pos['qty']}]")
    contract = get_contract(contract_id)
    if not contract:
        raise ValueError(f"contract gone: {contract_id}")
    price = price_of(contract)
    direction = 1 if pos["side"] == "long" else -1
    pnl = direction * (price - pos["avg_price"]) * qty * contract["multiplier"]
    ratio = qty / pos["qty"]
    margin_release = pos["margin"] * ratio
    cash = _wallet_cash(player_id, is_sim) + margin_release + pnl
    _set_wallet_cash(player_id, is_sim, cash)
    new_qty = pos["qty"] - qty
    _upsert_position(player_id, contract_id, pos["side"], new_qty, pos["avg_price"],
                     pos["margin"] - margin_release, is_sim)
    storage._conn().commit()

    # 模拟单完结一次成交记 +1 笔
    if is_sim:
        c = storage._conn()
        c.execute("UPDATE sim_wallet SET grad_count = grad_count + 1 WHERE player_id=?", (player_id,))
        c.commit()

    log.info("FUT CLOSE%s %s %s %s qty=%g @ %.4f pnl=%+.2f",
             "[SIM]" if is_sim else "", player_id, contract_id, pos["side"], qty, price, pnl)
    return {
        "contract_id": contract_id, "qty_closed": qty, "fill_price": price,
        "realized_pnl": pnl, "margin_released": margin_release,
        "cash_after": cash, "is_sim": is_sim, "remaining_qty": new_qty,
    }


def rollover(player_id: str, from_contract: str, to_contract: str, is_sim: bool = False) -> dict:
    """Close near-month, open same-side same-qty in far-month."""
    pos = _get_position(player_id, from_contract, is_sim)
    if not pos:
        raise ValueError(f"no position on {from_contract}")
    side = pos["side"]
    qty = pos["qty"]
    closed = close_position(player_id, from_contract, qty, is_sim)
    opened = open_position(player_id, to_contract, side, qty, is_sim)
    log.info("FUT ROLLOVER%s %s %s -> %s qty=%g pnl=%+.2f",
             "[SIM]" if is_sim else "", player_id, from_contract, to_contract, qty, closed["realized_pnl"])
    return {
        "from_contract": from_contract, "to_contract": to_contract,
        "closed": closed, "opened": opened,
    }


def list_positions(player_id: str, is_sim: bool = False) -> list[dict]:
    rows = storage._conn().execute(
        "SELECT * FROM futures_position WHERE player_id=? AND is_sim=?",
        (player_id, 1 if is_sim else 0),
    ).fetchall()
    out = []
    for r in rows:
        contract = get_contract(r["contract_id"])
        if not contract:
            continue
        cur = price_of(contract)
        direction = 1 if r["side"] == "long" else -1
        unrealized = direction * (cur - r["avg_price"]) * r["qty"] * contract["multiplier"]
        out.append({
            "contract_id": r["contract_id"], "symbol": contract["symbol"],
            "month": contract["month"], "side": r["side"], "qty": float(r["qty"]),
            "avg_price": float(r["avg_price"]), "current_price": cur,
            "margin": float(r["margin"]), "unrealized_pnl": unrealized,
            "days_to_expiry": max(0.0, (contract["expiry_ts"] - time.time()) / SECONDS_PER_DAY),
            "is_sim": bool(r["is_sim"]),
        })
    return out


def check_liquidations(player_id: str = "player", is_sim: bool = False) -> list[dict]:
    triggered: list[dict] = []
    for p in list_positions(player_id, is_sim=is_sim):
        equity = p["margin"] + p["unrealized_pnl"]
        notional = p["current_price"] * p["qty"]
        maintenance = notional * settings.futures_maintenance_ratio
        if equity < maintenance:
            r = close_position(player_id, p["contract_id"], p["qty"], is_sim=is_sim)
            r["liquidated"] = True
            triggered.append(r)
            log.warning("FUT LIQUIDATED%s %s %s pnl=%+.2f",
                        "[SIM]" if is_sim else "", player_id, p["contract_id"], r["realized_pnl"])
    return triggered


def settle_expired() -> list[dict]:
    """Auto-close positions on contracts whose expiry has passed."""
    now = time.time()
    expired_ids = [r["id"] for r in storage._conn().execute(
        "SELECT id FROM futures_contract WHERE expiry_ts <= ?", (now,)
    ).fetchall()]
    settled = []
    for cid in expired_ids:
        rows = storage._conn().execute(
            "SELECT player_id, qty, is_sim FROM futures_position WHERE contract_id=?",
            (cid,),
        ).fetchall()
        for r in rows:
            try:
                result = close_position(r["player_id"], cid, r["qty"], is_sim=bool(r["is_sim"]))
                result["expired"] = True
                settled.append(result)
            except Exception as e:
                log.exception("settle expired failed: %s", e)
    return settled


def sim_status(player_id: str = "player") -> dict:
    c = storage._conn()
    row = c.execute("SELECT cash, grad_count FROM sim_wallet WHERE player_id=?", (player_id,)).fetchone()
    if not row:
        _wallet_cash(player_id, True)  # initialize
        row = c.execute("SELECT cash, grad_count FROM sim_wallet WHERE player_id=?", (player_id,)).fetchone()
    return {
        "cash": float(row["cash"]),
        "grad_count": int(row["grad_count"]),
        "threshold": settings.sim_grad_threshold,
        "graduated": int(row["grad_count"]) >= settings.sim_grad_threshold,
    }
