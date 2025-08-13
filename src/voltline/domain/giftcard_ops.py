"""Gift card operations: issue, load, redeem, freeze.

Balance is the sum of loads less redemptions, maintained on the
card in the same transaction as each movement row.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    count_by,
    insert,
    load,
    require_positive_cents,
    require_status,
    require_text,
    sweep_due,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def issue_card(conn: sqlite3.Connection, *, actor: str, code: str,
               issued_on: date, expires_on: date,
               initial_cents: int = 0) -> Record:
    """Issue a gift card, optionally pre-loaded."""
    if expires_on < issued_on:
        raise ValidationError("a card cannot expire before issue",
                              code="card_expires_before_issue")
    if initial_cents < 0:
        raise ValidationError("initial load must not be negative",
                              code="bad_initial_cents")
    card_code = require_text(code, "a card carries its code",
                             code="blank_card_code").upper()
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM gift_cards WHERE code = ?",
            (card_code,)).fetchone()
        if clash is not None:
            raise StateError(f"card {card_code} already issued",
                             code="card_code_issued")
        card = insert(conn, "gift_card", actor, status="active",
                      code=card_code, balance_cents=initial_cents,
                      issued_on=issued_on.isoformat(),
                      expires_on=expires_on.isoformat())
        if initial_cents:
            insert(conn, "card_load", actor,
                   gift_card_id=as_int(card, "id"), status="applied",
                   amount_cents=initial_cents,
                   loaded_on=issued_on.isoformat())
        return card


def load_card(conn: sqlite3.Connection, card_id: int, *,
              actor: str, amount_cents: int,
              loaded_on: date) -> Record:
    """Load money onto an active card."""
    require_positive_cents(amount_cents, "load amount")
    with transaction(conn):
        card = load(conn, "gift_card", card_id)
        require_status(card, "gift_card", ("active", "exhausted"),
                       "load")
        insert(conn, "card_load", actor, gift_card_id=card_id,
               status="applied", amount_cents=amount_cents,
               loaded_on=loaded_on.isoformat())
        return apply(conn, "gift_card", card_id, actor,
                     status="active",
                     balance_cents=as_int(card, "balance_cents")
                     + amount_cents)


def redeem_card(conn: sqlite3.Connection, card_id: int, *,
                actor: str, amount_cents: int, redeemed_on: date,
                customer_id: int | None = None) -> Record:
    """Spend card balance, refusing more than the balance."""
    require_positive_cents(amount_cents, "redemption amount")
    with transaction(conn):
        card = load(conn, "gift_card", card_id)
        require_status(card, "gift_card", ("active",), "redeem")
        balance = as_int(card, "balance_cents")
        if amount_cents > balance:
            raise StateError(f"balance {balance} below redemption",
                             code="insufficient_card_balance")
        linked_customer_id = None
        if customer_id is not None:
            linked = load(conn, "customer", customer_id)
            linked_customer_id = as_int(linked, "id")
        insert(conn, "card_redemption", actor, gift_card_id=card_id,
               customer_id=linked_customer_id,
               amount_cents=amount_cents,
               redeemed_on=redeemed_on.isoformat())
        remaining = balance - amount_cents
        return apply(conn, "gift_card", card_id, actor,
                     status="exhausted" if remaining == 0 else "active",
                     balance_cents=remaining)


def freeze_card(conn: sqlite3.Connection, card_id: int, *,
                actor: str) -> Record:
    """Freeze a card against redemption."""
    return transition(conn, "gift_card", card_id, actor=actor,
                      allowed=("active",), target="frozen",
                      verb="freeze")


def expire_cards(conn: sqlite3.Connection, today: date, *,
                 actor: str) -> Record:
    """Expire cards past their expiry date."""
    ids = sweep_due(conn, "gift_card", actor=actor,
                    date_field="expires_on", before=today,
                    from_statuses=("active", "exhausted", "frozen"),
                    target="expired")
    return {"expired": len(ids), "today": today.isoformat()}


def giftcard_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cards issued, loaded and redeemed in a period."""
    card_period = checked_period(start, end)
    cards = conn.execute(
        "SELECT status, balance_cents FROM gift_cards"
        " WHERE issued_on >= ? AND issued_on <= ?",
        (card_period[0], card_period[1])).fetchall()
    loads = conn.execute(
        "SELECT amount_cents FROM card_loads WHERE loaded_on >= ?"
        " AND loaded_on <= ? AND status = 'applied'",
        (card_period[0], card_period[1])).fetchall()
    redemptions = conn.execute(
        "SELECT amount_cents FROM card_redemptions"
        " WHERE redeemed_on >= ? AND redeemed_on <= ?",
        (card_period[0], card_period[1])).fetchall()
    return {"period": card_period, "card_count": len(cards),
            "cards_by_status": count_by(row["status"] for row in cards),
            "loaded_cents": sum(int(row["amount_cents"])
                                for row in loads),
            "redeemed_cents": sum(int(row["amount_cents"])
                                  for row in redemptions),
            "outstanding_cents": sum(int(row["balance_cents"])
                                     for row in cards)}
