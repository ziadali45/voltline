"""Payment terminal operations: sales and daily settlement.

A sale is recorded with the acquirer's answer; only approved
sales settle. Closing a settlement day claims that day's
unsettled approved sales in the same transaction that totals
them, so a sale can never land in two batches or in none.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_positive_cents,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.store import Record, transaction


def register_terminal(conn: sqlite3.Connection, *, actor: str,
                      site_id: int, serial: str, model: str,
                      cert_expires_on: date, fee_bps: int = 150) -> Record:
    """Register a payment terminal at a site."""
    terminal_serial = require_text(serial, "a terminal carries its serial",
                                   code="blank_serial")
    terminal_model = require_text(model, "a terminal names its model",
                                  code="blank_model")
    if not 0 <= fee_bps <= 1000:
        raise ValidationError("fee must be between 0 and 1000 bps",
                              code="bad_fee_bps")
    with transaction(conn):
        terminal_site = load(conn, "site", site_id)
        return insert(conn, "payment_terminal", actor,
                      site_id=as_int(terminal_site, "id"),
                      status="registered", serial=terminal_serial,
                      model=terminal_model, fee_bps=fee_bps,
                      cert_expires_on=cert_expires_on.isoformat())


def set_terminal_status(conn: sqlite3.Connection, terminal_id: int, *,
                        actor: str, status: str,
                        reason: str | None = None, today: date | None = None) -> Record:
    """Activate, suspend or retire a payment terminal."""
    if status not in ("active", "suspended", "retired"):
        raise ValidationError(f"cannot move a terminal to {status!r}",
                              code="bad_terminal_status")
    with transaction(conn):
        terminal = load(conn, "payment_terminal", terminal_id)
        current = require_status(terminal, "payment_terminal",
                                 ("registered", "active", "suspended",
                                  "retired"), "move")
        if current == status:
            raise StateError(f"terminal {terminal_id} is already {status}",
                             code="terminal_unchanged")
        if current == "retired":
            raise StateError(f"terminal {terminal_id} is retired",
                             code="terminal_retired")
        if status == "active" and today is not None \
                and today.isoformat() > str(terminal["cert_expires_on"]):
            raise StateError("terminal certificate has expired", code="cert_expired")
        terminal_values: dict[str, object] = {"status": status}
        if status == "suspended":
            terminal_values["suspend_reason"] = require_text(
                reason or "", "suspending a terminal states why",
                code="blank_suspend_reason")
        if status == "active":
            terminal_values["suspend_reason"] = None
        return apply(conn, "payment_terminal", terminal_id, actor,
                     **terminal_values)


def record_sale(conn: sqlite3.Connection, terminal_id: int, *,
                actor: str, amount_cents: int, card_last4: str,
                sold_on: date, approved: bool = True,
                auth_code: str | None = None,
                decline_reason: str | None = None,
                customer_id: int | None = None) -> Record:
    """Record a card-present sale with the acquirer's answer."""
    require_positive_cents(amount_cents, "sale amount")
    if len(card_last4) != 4 or not card_last4.isdigit():
        raise ValidationError("card_last4 must be four digits",
                              code="bad_card_last4")
    if approved and not (auth_code or "").strip():
        raise ValidationError("an approved sale carries its auth code",
                              code="blank_auth_code")
    if not approved:
        decline_reason = require_text(
            decline_reason or "", "a declined sale states why",
            code="blank_decline_reason")
    with transaction(conn):
        terminal = load(conn, "payment_terminal", terminal_id)
        require_status(terminal, "payment_terminal", ("active",),
                       "sell on")
        if sold_on.isoformat() > str(terminal["cert_expires_on"]):
            raise StateError("terminal certificate has expired", code="cert_expired")
        buyer_id = None
        if customer_id is not None:
            buyer = load(conn, "customer", customer_id)
            buyer_id = as_int(buyer, "id")
        return insert(conn, "terminal_sale", actor,
                      payment_terminal_id=terminal_id, customer_id=buyer_id,
                      status="approved" if approved else "declined",
                      amount_cents=amount_cents, card_last4=card_last4,
                      auth_code=auth_code if approved else None,
                      sold_on=sold_on.isoformat(),
                      decline_reason=None if approved else decline_reason,
                      refunded_cents=0)


def refund_sale(conn: sqlite3.Connection, sale_id: int, *, actor: str,
                amount_cents: int) -> Record:
    """Refund part or all of an approved, unsettled sale."""
    require_positive_cents(amount_cents, "refund")
    with transaction(conn):
        sale = load(conn, "terminal_sale", sale_id)
        require_status(sale, "terminal_sale", ("approved",), "refund")
        if sale["terminal_settlement_id"] is not None:
            raise StateError(f"sale {sale_id} is already settled",
                             code="sale_settled")
        refunded = as_int(sale, "refunded_cents") + amount_cents
        if refunded > as_int(sale, "amount_cents"):
            raise ValidationError("refund exceeds the sale amount",
                                  code="refund_exceeds_sale")
        return apply(conn, "terminal_sale", sale_id, actor,
                     refunded_cents=refunded,
                     status="refunded"
                     if refunded == as_int(sale, "amount_cents")
                     else "approved")


def close_settlement(conn: sqlite3.Connection, terminal_id: int, *,
                     actor: str, settlement_day: date) -> Record:
    """Close one terminal day, claiming its unsettled approved sales."""
    with transaction(conn):
        terminal = load(conn, "payment_terminal", terminal_id)
        sales = conn.execute(
            "SELECT id, amount_cents, refunded_cents FROM terminal_sales"
            " WHERE payment_terminal_id = ? AND sold_on = ?"
            " AND status IN ('approved', 'refunded')"
            " AND terminal_settlement_id IS NULL ORDER BY id",
            (terminal_id, settlement_day.isoformat())).fetchall()
        gross = sum(int(row["amount_cents"]) for row in sales)
        refunds = sum(int(row["refunded_cents"]) for row in sales)
        fee = round_ratio((gross - refunds) * as_int(terminal, "fee_bps"),
                          10_000)
        settlement = insert(conn, "terminal_settlement", actor,
                            payment_terminal_id=terminal_id, status="closed",
                            settlement_day=settlement_day.isoformat(),
                            sale_count=len(sales), gross_cents=gross,
                            refund_cents=refunds, fee_cents=fee,
                            net_cents=gross - refunds - fee)
        for row in sales:
            apply(conn, "terminal_sale", int(row["id"]), actor,
                  terminal_settlement_id=as_int(settlement, "id"))
        return settlement


def pay_settlement(conn: sqlite3.Connection, settlement_id: int, *,
                   actor: str, paid_on: date) -> Record:
    """Mark a closed settlement paid out to the operator."""
    return transition(conn, "terminal_settlement", settlement_id,
                      actor=actor, allowed=("closed",), target="paid",
                      verb="pay", paid_on=paid_on.isoformat())


def terminal_summary(conn: sqlite3.Connection, terminal_id: int) -> Record:
    """One terminal: sales, declines, refunds and settlement net."""
    terminal = load(conn, "payment_terminal", terminal_id)
    sales = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(amount_cents) AS gross,"
        " SUM(refunded_cents) AS refunds FROM terminal_sales"
        " WHERE payment_terminal_id = ? GROUP BY status",
        (terminal_id,)).fetchall()
    settlements = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(net_cents), 0) AS net"
        " FROM terminal_settlements"
        " WHERE payment_terminal_id = ?",
        (terminal_id,)).fetchone()
    total = sum(int(row["n"]) for row in sales)
    declined = sum(int(row["n"]) for row in sales
                   if row["status"] == "declined")
    return {"terminal_id": terminal_id,
            "serial": terminal["serial"],
            "status": terminal["status"], "sales": total,
            "sales_by_status": grouped_counts(sales),
            "gross_cents": sum(int(row["gross"]) for row in sales
                               if row["status"] != "declined"),
            "refund_cents": sum(int(row["refunds"])
                                for row in sales),
            "decline_permille": permille_of(declined, total)
            if total else None,
            "settlements": int(settlements["n"]),
            "settled_net_cents": int(settlements["net"])}


def certs_expiring(conn: sqlite3.Connection, today: date, *,
                   within_days: int = 60) -> Record:
    """Live terminals whose certificate expires in the horizon."""
    cert_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT id, serial, cert_expires_on FROM payment_terminals"
        " WHERE status != 'retired' AND cert_expires_on <= ?"
        " ORDER BY cert_expires_on, id",
        (cert_horizon.isoformat(),)).fetchall()
    expiring = [{"terminal_id": int(row["id"]),
                 "serial": str(row["serial"]),
                 "cert_expires_on": str(row["cert_expires_on"]),
                 "overdue": str(row["cert_expires_on"]) < today.isoformat()}
                for row in rows]
    return {**horizon_window(today, within_days), "expiring": expiring,
            "terminal_count": len(expiring)}


def terminal_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Terminal sales and settlement net for a period."""
    terminal_period = checked_period(start, end)
    sales = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(amount_cents) AS amount,"
        " SUM(refunded_cents) AS refunded FROM terminal_sales"
        " WHERE sold_on >= ? AND sold_on <= ? GROUP BY status",
        (start.isoformat(), end.isoformat())).fetchall()
    settlements = conn.execute(
        "SELECT COUNT(*) AS n," " COALESCE(SUM(fee_cents), 0) AS fees,"
        " COALESCE(SUM(net_cents), 0) AS net"
        " FROM terminal_settlements"
        " WHERE settlement_day >= ? AND settlement_day <= ?",
        (start.isoformat(), end.isoformat())).fetchone()
    return {"period": terminal_period,
            "sales": sum(int(row["n"]) for row in sales),
            "sales_by_status": grouped_counts(sales),
            "gross_cents": sum(int(row["amount"]) for row in sales
                               if row["status"] != "declined"),
            "refund_cents": sum(int(row["refunded"]) for row in sales),
            "settlements": int(settlements["n"]),
            "fee_cents": int(settlements["fees"]),
            "net_cents": int(settlements["net"])}
