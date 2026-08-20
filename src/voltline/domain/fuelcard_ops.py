"""Fuel card operations: issue, transact, limit checks."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    checked_period,
    insert,
    permille_of,
    refuse_if_exists,
    require_non_negative,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import load_in_status, period_trend, refuse_invalid
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def issue_card(
    conn: sqlite3.Connection,
    *,
    actor: str,
    card_code: str,
    holder: str,
    monthly_limit_cents: int,
    issued_on: date,
) -> Record:
    """Issue a fleet fuel card."""
    require_non_negative(monthly_limit_cents, "limit must not be negative", code="bad_card_limit")
    named_card = require_text(card_code, "a card needs its code", code="blank_card_code")
    with transaction(conn):
        refuse_if_exists(
            conn,
            "SELECT id FROM fuel_cards WHERE card_code = ?",
            (named_card,),
            "card code already issued",
            code="card_code_taken",
        )
        return insert(
            conn,
            "fuel_card",
            actor,
            card_code=named_card,
            holder=require_text(holder, "a card names its holder", code="blank_holder"),
            status="active",
            monthly_limit_cents=monthly_limit_cents,
            issued_on=issued_on.isoformat(),
        )


def transact(
    conn: sqlite3.Connection,
    card_id: int,
    *,
    actor: str,
    merchant: str,
    amount_cents: int,
    litres: int,
    transacted_on: date,
) -> Record:
    """Record a transaction, declining over the monthly limit."""
    refuse_invalid(amount_cents <= 0, "amount must be positive", code="bad_txn_amount")
    with transaction(conn):
        card = load_in_status(conn, "fuel_card", card_id, ("active",), verb="transact on")
        month = grouped_rows(
            conn,
            "fuel_txn",
            "status",
            date_field="transacted_on",
            period=[transacted_on.replace(day=1).isoformat(), transacted_on.isoformat()],
            sums=("amount_cents",),
            filters={"fuel_card_id": card_id},
        )
        spent = rows_sum([row for row in month if row["status"] == "approved"], "amount_cents")
        approved = spent + amount_cents <= as_int(card, "monthly_limit_cents")
        return insert(
            conn,
            "fuel_txn",
            actor,
            fuel_card_id=card_id,
            merchant=require_text(
                merchant, "a transaction names its merchant", code="blank_merchant"
            ),
            status="approved" if approved else "declined",
            amount_cents=amount_cents,
            litres=litres,
            transacted_on=transacted_on.isoformat(),
        )


def fuelcard_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Transactions, declines and spend in a period."""
    card_period = checked_period(start, end)
    txns = grouped_rows(
        conn,
        "fuel_txn",
        "status",
        date_field="transacted_on",
        period=card_period,
        sums=("amount_cents", "litres"),
    )
    approved = [row for row in txns if row["status"] == "approved"]
    return {
        "period": card_period,
        "txn_count": rows_total(txns),
        "approval_permille": permille_of(rows_share(txns, "status", "approved"), rows_total(txns)),
        "spend_cents": rows_sum(approved, "amount_cents"),
        "litres": rows_sum(approved, "litres"),
    }


def fuelcard_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fuelcard trend against the previous equal period.

    The fuelcard metrics for ``start``..``end`` beside the equal
    window before it, one delta per fuelcard metric.
    """
    return period_trend(conn, start, end, fuelcard_report)
