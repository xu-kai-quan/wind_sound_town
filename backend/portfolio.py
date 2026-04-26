import time
from typing import Optional

from config import settings
from logger import get_logger
import market
import storage


log = get_logger()


def init_wallet(player_id: str = "player") -> None:
    c = storage._conn()
    row = c.execute("SELECT cash FROM wallet WHERE player_id=?", (player_id,)).fetchone()
    if row is None:
        c.execute("INSERT INTO wallet(player_id, cash) VALUES (?, ?)", (player_id, settings.initial_cash))
        c.commit()


def get_wallet(player_id: str = "player") -> dict:
    init_wallet(player_id)
    row = storage._conn().execute("SELECT cash FROM wallet WHERE player_id=?", (player_id,)).fetchone()
    return {"player_id": player_id, "cash": float(row["cash"])}


def get_positions(player_id: str = "player") -> list[dict]:
    rows = storage._conn().execute(
        """SELECT symbol, qty, avg_price, leverage, borrowed, maintenance_margin
             FROM position WHERE player_id=? AND qty != 0""",
        (player_id,),
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        cur = market.get_price(r["symbol"]) or 0.0
        qty = float(r["qty"])
        avg = float(r["avg_price"])
        lev = float(r["leverage"])
        borrowed = float(r["borrowed"])
        maint = float(r["maintenance_margin"])
        market_value = qty * cur
        equity = market_value - borrowed
        out.append({
            "symbol": r["symbol"], "qty": qty, "avg_price": avg,
            "current_price": cur,
            "market_value": market_value,
            "unrealized_pnl": qty * (cur - avg),
            "unrealized_pnl_pct": (cur - avg) / avg if avg > 0 else 0.0,
            "leverage": lev,
            "borrowed": borrowed,
            "maintenance_margin": maint,
            "equity": equity,
        })
    return out


def get_pnl(player_id: str = "player") -> dict:
    wallet = get_wallet(player_id)
    positions = get_positions(player_id)
    market_value = sum(p["market_value"] for p in positions)
    unrealized = sum(p["unrealized_pnl"] for p in positions)
    total_borrowed = sum(p["borrowed"] for p in positions)
    # Option seller margin is held aside from cash; it's still our money but
    # locked. Include it in total_assets so the player sees net worth correctly.
    try:
        import options
        seller_margin_reserved = options.total_seller_margin(player_id)
    except Exception:
        seller_margin_reserved = 0.0
    return {
        "cash": wallet["cash"],
        "market_value": market_value,
        "borrowed": total_borrowed,
        "seller_margin_reserved": seller_margin_reserved,
        "total_assets": wallet["cash"] + market_value - total_borrowed + seller_margin_reserved,
        "unrealized_pnl": unrealized,
    }


def _get_position_row(player_id: str, symbol: str) -> Optional[dict]:
    row = storage._conn().execute(
        """SELECT qty, avg_price, leverage, borrowed, maintenance_margin
             FROM position WHERE player_id=? AND symbol=?""",
        (player_id, symbol),
    ).fetchone()
    return dict(row) if row else None


def _upsert_position(c, player_id, symbol, qty, avg, leverage, borrowed, maintenance):
    pos = c.execute(
        "SELECT 1 FROM position WHERE player_id=? AND symbol=?", (player_id, symbol)
    ).fetchone()
    if pos:
        c.execute(
            """UPDATE position SET qty=?, avg_price=?, leverage=?, borrowed=?, maintenance_margin=?
                 WHERE player_id=? AND symbol=?""",
            (qty, avg, leverage, borrowed, maintenance, player_id, symbol),
        )
    else:
        c.execute(
            """INSERT INTO position(player_id, symbol, qty, avg_price, leverage, borrowed, maintenance_margin)
                 VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (player_id, symbol, qty, avg, leverage, borrowed, maintenance),
        )


def place_order(player_id: str, symbol: str, side: str, qty: float, leverage: float = 1.0) -> dict:
    if side not in ("buy", "sell"):
        raise ValueError(f"invalid side: {side}")
    if qty <= 0:
        raise ValueError("qty must be positive")
    if leverage < 1.0 or leverage > settings.max_leverage:
        raise ValueError(f"leverage must be in [1.0, {settings.max_leverage}]")
    price = market.get_price(symbol)
    if price is None:
        raise ValueError(f"unknown symbol: {symbol}")

    init_wallet(player_id)
    c = storage._conn()
    wallet_row = c.execute("SELECT cash FROM wallet WHERE player_id=?", (player_id,)).fetchone()
    cash = float(wallet_row["cash"])
    notional = price * qty

    pos = _get_position_row(player_id, symbol)
    cur_qty = float(pos["qty"]) if pos else 0.0
    cur_avg = float(pos["avg_price"]) if pos else 0.0
    cur_lev = float(pos["leverage"]) if pos else 1.0
    cur_borrowed = float(pos["borrowed"]) if pos else 0.0
    cur_maint = float(pos["maintenance_margin"]) if pos else 0.0

    is_first_buy = side == "buy" and cur_qty == 0
    is_first_sell = side == "sell" and cur_qty > 0
    realized_pnl = 0.0

    if side == "buy":
        margin_required = notional / leverage
        new_borrow_chunk = notional - margin_required
        new_maint_chunk = notional * settings.maintenance_margin_ratio
        if margin_required > cash:
            raise ValueError(f"insufficient margin: need {margin_required:.2f}, have {cash:.2f}")
        new_qty = cur_qty + qty
        new_avg = (cur_qty * cur_avg + qty * price) / new_qty if new_qty > 0 else price
        new_borrowed = cur_borrowed + new_borrow_chunk
        new_maint = cur_maint + new_maint_chunk
        # 实际杠杆 = 总名义 / 总自筹股本
        total_notional = new_qty * new_avg
        total_equity = total_notional - new_borrowed
        new_lev = (total_notional / total_equity) if total_equity > 0 else cur_lev
        cash -= margin_required
    else:  # sell
        if qty > cur_qty:
            raise ValueError(f"insufficient position: trying to sell {qty}, have {cur_qty}")
        ratio = qty / cur_qty
        released_borrow = cur_borrowed * ratio
        released_maint = cur_maint * ratio
        proceeds = notional
        realized_pnl = (price - cur_avg) * qty
        cash += proceeds - released_borrow
        new_qty = cur_qty - qty
        new_avg = cur_avg if new_qty > 0 else 0.0
        new_borrowed = cur_borrowed - released_borrow
        new_maint = cur_maint - released_maint
        new_lev = cur_lev if new_qty > 0 else 1.0

    c.execute("UPDATE wallet SET cash=? WHERE player_id=?", (cash, player_id))
    _upsert_position(c, player_id, symbol, new_qty, new_avg, new_lev, new_borrowed, new_maint)
    cur = c.execute(
        "INSERT INTO trade(player_id, symbol, side, qty, price, ts) VALUES (?, ?, ?, ?, ?, ?)",
        (player_id, symbol, side, qty, price, time.time()),
    )
    trade_id = cur.lastrowid
    c.commit()

    log.info(
        "trade #%s %s %s %g @ %.4f lev=%.2f cash_after=%.2f realized=%.2f",
        trade_id, side, symbol, qty, price, leverage, cash, realized_pnl,
    )

    pnl = get_pnl(player_id)
    return {
        "trade_id": trade_id,
        "fill_price": price,
        "cash_after": cash,
        "realized_pnl": realized_pnl,
        "is_first_buy": is_first_buy,
        "is_first_sell": is_first_sell,
        "is_margin": leverage > 1.0,
        "total_assets": pnl["total_assets"],
        "position": {
            "symbol": symbol, "qty": new_qty, "avg_price": new_avg,
            "leverage": new_lev, "borrowed": new_borrowed,
        },
    }


def force_liquidate(player_id: str, symbol: str) -> dict:
    """Market-sell entire margin position, repay borrowed, settle remainder to cash.

    The realized cash impact may be negative (cash deducted) when proceeds < borrowed.
    """
    pos = _get_position_row(player_id, symbol)
    if not pos or float(pos["qty"]) <= 0:
        return {"symbol": symbol, "qty_closed": 0.0, "fill_price": 0.0, "realized_pnl": 0.0, "post_cash": 0.0}
    price = market.get_price(symbol) or 0.0
    qty = float(pos["qty"])
    avg = float(pos["avg_price"])
    borrowed = float(pos["borrowed"])
    proceeds = qty * price
    realized_pnl = (price - avg) * qty

    c = storage._conn()
    wallet_row = c.execute("SELECT cash FROM wallet WHERE player_id=?", (player_id,)).fetchone()
    cash = float(wallet_row["cash"]) + proceeds - borrowed
    if cash < 0:
        log.warning("liquidation deficit: cash %.2f -> 0 (deficit %.2f)", cash, -cash)
        cash = 0.0
    c.execute("UPDATE wallet SET cash=? WHERE player_id=?", (cash, player_id))
    _upsert_position(c, player_id, symbol, 0.0, 0.0, 1.0, 0.0, 0.0)
    cur = c.execute(
        "INSERT INTO trade(player_id, symbol, side, qty, price, ts) VALUES (?, ?, ?, ?, ?, ?)",
        (player_id, symbol, "liquidate", qty, price, time.time()),
    )
    c.commit()
    log.warning(
        "LIQUIDATED #%s %s qty=%g @ %.4f borrowed=%.2f realized=%.2f post_cash=%.2f",
        cur.lastrowid, symbol, qty, price, borrowed, realized_pnl, cash,
    )
    return {
        "symbol": symbol,
        "qty_closed": qty,
        "fill_price": price,
        "borrowed_repaid": borrowed,
        "realized_pnl": realized_pnl,
        "post_cash": cash,
    }


def check_liquidations(player_id: str = "player") -> list[dict]:
    rows = storage._conn().execute(
        """SELECT symbol, qty, borrowed, maintenance_margin FROM position
             WHERE player_id=? AND leverage > 1.0 AND qty > 0""",
        (player_id,),
    ).fetchall()
    triggered: list[dict] = []
    for r in rows:
        cur = market.get_price(r["symbol"]) or 0.0
        equity = float(r["qty"]) * cur - float(r["borrowed"])
        if equity < float(r["maintenance_margin"]):
            triggered.append(force_liquidate(player_id, r["symbol"]))
    return triggered
