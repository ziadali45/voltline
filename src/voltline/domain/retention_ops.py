"""Retention operations: risk flags, save offers, win-backs.

Accepting a save offer marks the risk saved in the same
transaction; expired offers are swept so reports never count
stale promises.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_positive_cents,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def flag_risk(conn: sqlite3.Connection, *, actor: str,
              customer_id: int, risk_score: int, signal: str,
              flagged_on: date) -> Record:
    """Flag a customer as likely to churn."""
    if not 0 <= risk_score <= 1000:
        raise ValidationError("risk score sits outside 0..1000",
                              code="bad_risk_score")
    named_signal = require_text(signal, "a flag names its signal",
                                code="blank_signal")
    with transaction(conn):
        flagged_customer = load(conn, "customer", customer_id)
        live = conn.execute(
            "SELECT id FROM churn_risks WHERE customer_id = ?"
            " AND status IN ('flagged', 'contacted')",
            (customer_id,)).fetchone()
        if live is not None:
            raise StateError("customer already has a live risk flag",
                             code="risk_already_flagged")
        return insert(conn, "churn_risk", actor,
                      customer_id=as_int(flagged_customer, "id"),
                      status="flagged", risk_score=risk_score,
                      signal=named_signal,
                      flagged_on=flagged_on.isoformat())


def make_offer(conn: sqlite3.Connection, risk_id: int, *,
               actor: str, discount_cents: int, valid_days: int,
               offered_on: date) -> Record:
    """Make a save offer to a flagged customer."""
    require_positive_cents(discount_cents, "discount")
    if valid_days < 1:
        raise ValidationError("an offer is valid at least a day",
                              code="bad_valid_days")
    with transaction(conn):
        risk = load(conn, "churn_risk", risk_id)
        require_status(risk, "churn_risk", ("flagged", "contacted"),
                       "offer to")
        apply(conn, "churn_risk", risk_id, actor, status="contacted")
        return insert(conn, "save_offer", actor, churn_risk_id=risk_id,
                      status="offered",
                      discount_cents=discount_cents,
                      valid_days=valid_days,
                      offered_on=offered_on.isoformat(),
                      expires_on=(offered_on + timedelta(
                          days=valid_days)).isoformat())


def decide_offer(conn: sqlite3.Connection, offer_id: int, *,
                 actor: str, accepted: bool) -> Record:
    """Accept or decline a save offer; acceptance saves the risk."""
    with transaction(conn):
        offer = load(conn, "save_offer", offer_id)
        require_status(offer, "save_offer", ("offered",), "decide")
        decided = apply(conn, "save_offer", offer_id, actor,
                        status="accepted" if accepted else "declined")
        if accepted:
            apply(conn, "churn_risk", as_int(offer, "churn_risk_id"),
                  actor, status="saved")
        return decided
