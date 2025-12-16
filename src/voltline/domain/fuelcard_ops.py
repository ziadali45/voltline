"""Fuel card operations: issue, transact, limit checks."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def issue_card(conn: sqlite3.Connection, *, actor: str,
               card_code: str, holder: str,
               monthly_limit_cents: int, issued_on: date) -> Record:
    """Issue a fleet fuel card."""
    if monthly_limit_cents < 0:
        raise ValidationError("limit must not be negative",
                              code="bad_card_limit")
    named_card = require_text(card_code, "a card needs its code",
                              code="blank_card_code")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM fuel_cards WHERE card_code = ?",
            (named_card,)).fetchone()
        if clash is not None:
            raise StateError("card code already issued",
                             code="card_code_taken")
        return insert(conn, "fuel_card", actor,
                      card_code=named_card,
                      holder=require_text(
                          holder, "a card names its holder",
                          code="blank_holder"),
                      status="active",
                      monthly_limit_cents=monthly_limit_cents,
                      issued_on=issued_on.isoformat())


def transact(conn: sqlite3.Connection, card_id: int, *,
             actor: str, merchant: str, amount_cents: int,
             litres: int, transacted_on: date) -> Record:
    """Record a transaction, declining over the monthly limit."""
    if amount_cents <= 0:
        raise ValidationError("amount must be positive",
                              code="bad_txn_amount")
    with transaction(conn):
        card = load(conn, "fuel_card", card_id)
        require_status(card, "fuel_card", ("active",), "transact on")
        month_start = transacted_on.replace(day=1).isoformat()
        spent = conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) AS cents"
            " FROM fuel_txns WHERE fuel_card_id = ?"
            " AND status = 'approved' AND transacted_on >= ?"
            " AND transacted_on <= ?",
            (card_id, month_start,
             transacted_on.isoformat())).fetchone()
        approved = (int(spent["cents"]) + amount_cents
                    <= as_int(card, "monthly_limit_cents"))
        return insert(conn, "fuel_txn", actor,
                      fuel_card_id=card_id,
                      merchant=require_text(
                          merchant, "a transaction names its merchant",
                          code="blank_merchant"),
                      status="approved" if approved else "declined",
                      amount_cents=amount_cents, litres=litres,
                      transacted_on=transacted_on.isoformat())


def fuelcard_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Transactions, declines and spend in a period."""
    card_period = checked_period(start, end)
    txns = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(amount_cents) AS cents,"
        " SUM(litres) AS litres FROM fuel_txns"
        " WHERE transacted_on >= ? AND transacted_on <= ?"
        " GROUP BY status",
        (card_period[0], card_period[1])).fetchall()
    total = sum(int(row["n"]) for row in txns)
    approved = [row for row in txns if row["status"] == "approved"]
    return {"period": card_period, "txn_count": total,
            "approval_permille": permille_of(
                sum(int(row["n"]) for row in approved), total),
            "spend_cents": sum(int(row["cents"]) for row in approved),
            "litres": sum(int(row["litres"]) for row in approved)}
