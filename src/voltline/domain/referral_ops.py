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
    as_int,
    as_str,
    checked_period,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

_CODE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,39}$")


def create_code(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    code: str,
    referrer_reward_cents: int,
    referee_reward_cents: int,
    qualifying_sessions: int = 1,
    window_days: int = 90,
    max_redemptions: int | None = None,
    expires_on: date | None = None,
) -> Record:
    """Create a customer's referral code with both rewards stated."""
    if not _CODE.match(code):
        raise ValidationError(
            f"referral code {code!r} must be upper-case letters, digits and hyphens",
            code="bad_code",
        )
    if referrer_reward_cents < 0 or referee_reward_cents < 0:
        raise ValidationError("rewards must not be negative", code="bad_reward")
    if referrer_reward_cents == 0 and referee_reward_cents == 0:
        raise ValidationError(
            "a code rewarding neither side is a label, not a referral", code="empty_reward"
        )
    with transaction(conn):
        code_customer = load(conn, "customer", customer_id)
        if as_str(code_customer, "status") != "active":
            raise StateError(
                f"customer {customer_id} is {code_customer['status']} and cannot refer",
                code="customer_not_active",
            )
        refuse_if_exists(
            conn,
            "SELECT id FROM referral_codes WHERE code = ?",
            (code,),
            f"referral code {code} already exists as code {{id}}",
            code="code_taken",
        )
        return insert(
            conn,
            "referral_code",
            actor,
            customer_id=customer_id,
            code=code,
            status="active",
            referrer_reward_cents=referrer_reward_cents,
            referee_reward_cents=referee_reward_cents,
            qualifying_sessions=qualifying_sessions,
            window_days=window_days,
            max_redemptions=max_redemptions,
            expires_on=expires_on.isoformat() if expires_on else None,
        )


def set_code_status(conn: sqlite3.Connection, code_id: int, *, actor: str, status: str) -> Record:
    """Pause, resume or retire a code; pending referrals keep their terms."""
    if status not in ("active", "paused", "retired"):
        raise ValidationError(
            f"code status must be active, paused or retired, not {status!r}", code="bad_code_status"
        )
    with transaction(conn):
        code = load(conn, "referral_code", code_id)
        if as_str(code, "status") == "retired" and status != "retired":
            raise StateError(
                f"code {code_id} is retired; a retired code does not come back", code="code_retired"
            )
        if as_str(code, "status") == status:
            raise StateError(f"code {code_id} is already {status}", code="code_status_unchanged")
        return apply(conn, "referral_code", code_id, actor, status=status)


def redeem_code(
    conn: sqlite3.Connection, *, actor: str, code: str, referee_id: int, on: date
) -> Record:
    """Attribute a new customer to a code, refusing self-referral."""
    with transaction(conn):
        row = conn.execute("SELECT * FROM referral_codes WHERE code = ?", (code,)).fetchone()
        if row is None:
            raise StateError(f"referral code {code!r} does not exist", code="code_unknown")
        referral_code = dict(row)
        if referral_code["status"] != "active":
            raise StateError(
                f"code {code} is {referral_code['status']} and cannot be redeemed",
                code="code_not_active",
            )
        if referral_code["expires_on"] is not None and on.isoformat() > str(
            referral_code["expires_on"]
        ):
            raise StateError(
                f"code {code} expired {referral_code['expires_on']}", code="code_expired"
            )
        referee = load(conn, "customer", referee_id)
        if as_str(referee, "status") != "active":
            raise StateError(
                f"customer {referee_id} is {referee['status']} and cannot be referred",
                code="customer_not_active",
            )
        referrer_id = int(referral_code["customer_id"])
        if referee_id == referrer_id:
            raise StateError(
                "a driver cannot refer themselves, however the code was shared",
                code="self_referral",
            )
        refuse_if_exists(
            conn,
            "SELECT id FROM referrals WHERE referee_id = ?",
            (referee_id,),
            f"customer {referee_id} was already referred as referral {{id}}; "
            "first attribution wins",
            code="already_referred",
        )
        if referral_code["max_redemptions"] is not None:
            used = conn.execute(
                "SELECT COUNT(*) AS n FROM referrals"
                " WHERE referral_code_id = ? AND status != 'rejected'",
                (int(referral_code["id"]),),
            ).fetchone()
            if int(used["n"]) >= int(referral_code["max_redemptions"]):
                raise StateError(
                    f"code {code} reached its {referral_code['max_redemptions']} redemption limit",
                    code="code_exhausted",
                )
        return insert(
            conn,
            "referral",
            actor,
            referral_code_id=int(referral_code["id"]),
            referrer_id=referrer_id,
            referee_id=referee_id,
            status="pending",
            redeemed_on=on.isoformat(),
            qualify_by=(on + timedelta(days=int(referral_code["window_days"]))).isoformat(),
            sessions_counted=0,
        )


def _qualifying_sessions(conn: sqlite3.Connection, referral: Record) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM sessions WHERE customer_id = ?"
        " AND status = 'completed' AND substr(ended_at, 1, 10) >= ?"
        " AND substr(ended_at, 1, 10) <= ?",
        (
            as_int(referral, "referee_id"),
            as_str(referral, "redeemed_on"),
            as_str(referral, "qualify_by"),
        ),
    ).fetchone()
    return int(row["n"])


def check_qualification(
    conn: sqlite3.Connection, referral_id: int, *, actor: str, today: date
) -> Record:
    """Recompute qualification from completed sessions in the window."""
    with transaction(conn):
        referral = load(conn, "referral", referral_id)
        if as_str(referral, "status") != "pending":
            raise StateError(
                f"referral {referral_id} is {referral['status']}; only pending referrals qualify",
                code="referral_not_pending",
            )
        code = load(conn, "referral_code", as_int(referral, "referral_code_id"))
        counted = _qualifying_sessions(conn, referral)
        needed = as_int(code, "qualifying_sessions")
        if counted >= needed:
            checked_referral = apply(
                conn,
                "referral",
                referral_id,
                actor,
                status="qualified",
                sessions_counted=counted,
                qualified_on=today.isoformat(),
            )
            return {
                "referral": checked_referral,
                "sessions_counted": counted,
                "sessions_needed": needed,
                "qualified": True,
            }
        if today.isoformat() > as_str(referral, "qualify_by"):
            checked_referral = apply(
                conn, "referral", referral_id, actor, status="expired", sessions_counted=counted
            )
            return {
                "referral": checked_referral,
                "sessions_counted": counted,
                "sessions_needed": needed,
                "qualified": False,
                "expired": True,
            }
        checked_referral = apply(conn, "referral", referral_id, actor, sessions_counted=counted)
        return {
            "referral": checked_referral,
            "sessions_counted": counted,
            "sessions_needed": needed,
            "qualified": False,
            "sessions_remaining": needed - counted,
        }


def pay_rewards(conn: sqlite3.Connection, referral_id: int, *, actor: str, on: date) -> Record:
    """Credit both rewards for a qualified referral, exactly once."""
    with transaction(conn):
        referral = load(conn, "referral", referral_id)
        if as_str(referral, "status") != "qualified":
            raise StateError(
                f"referral {referral_id} is {referral['status']}; rewards pay on qualification",
                code="referral_not_qualified",
            )
        code = load(conn, "referral_code", as_int(referral, "referral_code_id"))
        balances: dict[str, int] = {}
        for side, customer_id, reward in (
            ("referrer", as_int(referral, "referrer_id"), as_int(code, "referrer_reward_cents")),
            ("referee", as_int(referral, "referee_id"), as_int(code, "referee_reward_cents")),
        ):
            rewarded_customer = load(conn, "customer", customer_id)
            new_balance = as_int(rewarded_customer, "balance_cents") - reward
            apply(conn, "customer", customer_id, actor, balance_cents=new_balance)
            balances[f"{side}_balance_cents"] = new_balance
        paid_referral = apply(
            conn,
            "referral",
            referral_id,
            actor,
            status="rewarded",
            rewarded_on=on.isoformat(),
            referrer_paid_cents=as_int(code, "referrer_reward_cents"),
            referee_paid_cents=as_int(code, "referee_reward_cents"),
        )
        return {
            "referral": paid_referral,
            **balances,
            "total_paid_cents": as_int(code, "referrer_reward_cents")
            + as_int(code, "referee_reward_cents"),
        }


def reject_referral(
    conn: sqlite3.Connection, referral_id: int, *, actor: str, reason: str
) -> Record:
    """Reject a pending referral, e.g. for fraud, with grounds kept."""
    reason = require_text(reason, "rejecting a referral needs its grounds", code="blank_rejection")
    with transaction(conn):
        referral = load(conn, "referral", referral_id)
        if as_str(referral, "status") not in ("pending", "qualified"):
            raise StateError(
                f"referral {referral_id} is {referral['status']}; paid or closed referrals stand",
                code="referral_closed",
            )
        return apply(
            conn, "referral", referral_id, actor, status="rejected", rejected_reason=reason
        )


def expire_referrals(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Expire pending referrals whose window closed unqualified."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM referrals WHERE status = 'pending' AND qualify_by < ?",
            (today.isoformat(),),
        ).fetchall()
        expired = 0
        for row in rows:
            referral = load(conn, "referral", int(row["id"]))
            code = load(conn, "referral_code", as_int(referral, "referral_code_id"))
            counted = _qualifying_sessions(conn, referral)
            if counted >= as_int(code, "qualifying_sessions"):
                apply(
                    conn,
                    "referral",
                    int(row["id"]),
                    actor,
                    status="qualified",
                    sessions_counted=counted,
                    qualified_on=today.isoformat(),
                )
            else:
                apply(
                    conn,
                    "referral",
                    int(row["id"]),
                    actor,
                    status="expired",
                    sessions_counted=counted,
                )
                expired += 1
        return {
            "today": today.isoformat(),
            "expired": expired,
            "qualified_late": len(rows) - expired,
        }


def customer_referrals(conn: sqlite3.Connection, customer_id: int) -> Record:
    """One customer's codes, referrals made and rewards earned."""
    referring_customer = load(conn, "customer", customer_id)
    codes = conn.execute(
        "SELECT id, code, status FROM referral_codes WHERE customer_id = ? ORDER BY id",
        (customer_id,),
    ).fetchall()
    made = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(referrer_paid_cents), 0) AS paid FROM referrals"
        " WHERE referrer_id = ? GROUP BY status",
        (customer_id,),
    ).fetchall()
    received = conn.execute(
        "SELECT id, status, referrer_id FROM referrals WHERE referee_id = ?", (customer_id,)
    ).fetchone()
    return {
        "customer_id": customer_id,
        "name": as_str(referring_customer, "name"),
        "codes": [
            {"code_id": int(row["id"]), "code": str(row["code"]), "status": str(row["status"])}
            for row in codes
        ],
        "referrals_made_by_status": {str(row["status"]): int(row["n"]) for row in made},
        "referrer_rewards_cents": sum(int(row["paid"]) for row in made),
        "referred_by": (
            {
                "referral_id": int(received["id"]),
                "status": str(received["status"]),
                "referrer_id": int(received["referrer_id"]),
            }
            if received is not None
            else None
        ),
    }


def referral_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Funnel and reward spend for referrals redeemed in a period."""
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(referrer_paid_cents), 0) AS referrer_paid,"
        " COALESCE(SUM(referee_paid_cents), 0) AS referee_paid"
        " FROM referrals WHERE redeemed_on >= ? AND redeemed_on <= ?"
        " GROUP BY status",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    by_status = {str(row["status"]): int(row["n"]) for row in rows}
    total = sum(by_status.values())
    rewarded = by_status.get("rewarded", 0)
    spend = sum(int(row["referrer_paid"]) + int(row["referee_paid"]) for row in rows)
    top = conn.execute(
        "SELECT referrer_id, COUNT(*) AS n FROM referrals"
        " WHERE redeemed_on >= ? AND redeemed_on <= ?"
        " GROUP BY referrer_id ORDER BY n DESC, referrer_id LIMIT 5",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    return {
        "period": checked_period(start, end),
        "referrals": total,
        "by_status": by_status,
        "rewarded_permille": permille_of(rewarded, total) if total else None,
        "reward_spend_cents": spend,
        "spend_per_rewarded_cents": spend // rewarded if rewarded else None,
        "top_referrers": [
            {"customer_id": int(row["referrer_id"]), "referrals": int(row["n"])} for row in top
        ],
    }
