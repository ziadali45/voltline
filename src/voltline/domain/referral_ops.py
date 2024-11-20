"""Referral operations: attribution, qualification, reward credit.

Qualification is recomputed from the referee's completed
sessions inside the window each time it is checked, never
incremented by a hook that could double-count a replayed
event. Rewards credit both balances in the same transaction
that marks the referral rewarded, so a crash cannot pay one
side and forget the other.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_str,
    insert,
    load,
    refuse_if_exists,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

_CODE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,39}$")


def create_code(conn: sqlite3.Connection, *, actor: str, customer_id: int,
                code: str, referrer_reward_cents: int,
                referee_reward_cents: int, qualifying_sessions: int = 1,
                window_days: int = 90, max_redemptions: int | None = None,
                expires_on: date | None = None) -> Record:
    """Create a customer's referral code with both rewards stated."""
    if not _CODE.match(code):
        raise ValidationError(f"referral code {code!r} must be upper-case "
                              "letters, digits and hyphens", code="bad_code")
    if referrer_reward_cents < 0 or referee_reward_cents < 0:
        raise ValidationError("rewards must not be negative", code="bad_reward")
    if referrer_reward_cents == 0 and referee_reward_cents == 0:
        raise ValidationError("a code rewarding neither side is a label, "
                              "not a referral", code="empty_reward")
    with transaction(conn):
        customer = load(conn, "customer", customer_id)
        if as_str(customer, "status") != "active":
            raise StateError(f"customer {customer_id} is {customer['status']} "
                             "and cannot refer", code="customer_not_active")
        refuse_if_exists(
            conn, "SELECT id FROM referral_codes WHERE code = ?", (code,),
            f"referral code {code} already exists as code {{id}}",
            code="code_taken")
        return insert(conn, "referral_code", actor, customer_id=customer_id,
                      code=code, status="active",
                      referrer_reward_cents=referrer_reward_cents,
                      referee_reward_cents=referee_reward_cents,
                      qualifying_sessions=qualifying_sessions,
                      window_days=window_days,
                      max_redemptions=max_redemptions,
                      expires_on=expires_on.isoformat() if expires_on else None)


def set_code_status(conn: sqlite3.Connection, code_id: int, *, actor: str,
                    status: str) -> Record:
    """Pause, resume or retire a code; pending referrals keep their terms."""
    if status not in ("active", "paused", "retired"):
        raise ValidationError(f"code status must be active, paused or retired, "
                              f"not {status!r}", code="bad_code_status")
    with transaction(conn):
        code = load(conn, "referral_code", code_id)
        if as_str(code, "status") == "retired" and status != "retired":
            raise StateError(f"code {code_id} is retired; a retired code does "
                             "not come back", code="code_retired")
        if as_str(code, "status") == status:
            raise StateError(f"code {code_id} is already {status}",
                             code="code_status_unchanged")
        return apply(conn, "referral_code", code_id, actor, status=status)


def redeem_code(conn: sqlite3.Connection, *, actor: str, code: str,
                referee_id: int, on: date) -> Record:
    """Attribute a new customer to a code, refusing self-referral."""
    with transaction(conn):
        row = conn.execute("SELECT * FROM referral_codes WHERE code = ?",
                           (code,)).fetchone()
        if row is None:
            raise StateError(f"referral code {code!r} does not exist",
                             code="code_unknown")
        referral_code = dict(row)
        if referral_code["status"] != "active":
            raise StateError(f"code {code} is {referral_code['status']} and "
                             "cannot be redeemed", code="code_not_active")
        if referral_code["expires_on"] is not None \
                and on.isoformat() > str(referral_code["expires_on"]):
            raise StateError(f"code {code} expired {referral_code['expires_on']}",
                             code="code_expired")
        referee = load(conn, "customer", referee_id)
        if as_str(referee, "status") != "active":
            raise StateError(f"customer {referee_id} is {referee['status']} "
                             "and cannot be referred",
                             code="customer_not_active")
        referrer_id = int(referral_code["customer_id"])
        if referee_id == referrer_id:
            raise StateError("a driver cannot refer themselves, however the "
                             "code was shared", code="self_referral")
        refuse_if_exists(
            conn, "SELECT id FROM referrals WHERE referee_id = ?",
            (referee_id,),
            f"customer {referee_id} was already referred as referral {{id}}; "
            "first attribution wins", code="already_referred")
        if referral_code["max_redemptions"] is not None:
            used = conn.execute(
                "SELECT COUNT(*) AS n FROM referrals"
                " WHERE referral_code_id = ? AND status != 'rejected'",
                (int(referral_code["id"]),)).fetchone()
            if int(used["n"]) >= int(referral_code["max_redemptions"]):
                raise StateError(f"code {code} reached its "
                                 f"{referral_code['max_redemptions']} "
                                 "redemption limit", code="code_exhausted")
        return insert(conn, "referral", actor,
                      referral_code_id=int(referral_code["id"]),
                      referrer_id=referrer_id, referee_id=referee_id,
                      status="pending", redeemed_on=on.isoformat(),
                      qualify_by=(on + timedelta(
                          days=int(referral_code["window_days"]))).isoformat(),
                      sessions_counted=0)


