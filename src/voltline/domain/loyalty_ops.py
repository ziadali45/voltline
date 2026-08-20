"""Loyalty points: dated buckets, oldest-expiry-first spending.

Points live in buckets rather than a bare counter because they
expire: redemption consumes the bucket expiring soonest first,
expiry zeroes what is left of a bucket with its own ledger
entry, and the balance is always the sum of unspent remainders
— never a counter that can disagree with the ledger. Tiers are
earned on lifetime points, so spending never demotes a driver.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import apply, as_int, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import add_months

_TIERS = ((10_000, "gold"), (3_000, "silver"), (0, "bronze"))


def _points_balance(conn: sqlite3.Connection, customer_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(remaining_points), 0) AS n FROM points_entries WHERE customer_id = ?",
        (customer_id,),
    ).fetchone()
    return int(row["n"])


def award_points(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    points: int,
    reason: str,
    on: date,
    expires_on: date | None = None,
    session_id: int | None = None,
    subscription_id: int | None = None,
) -> Record:
    """Award points as a dated bucket, expiring in a year by default."""
    if points <= 0:
        raise ValidationError("awarded points must be positive", code="bad_points")
    reason = require_text(reason, "points need a reason for the ledger", code="blank_reason")
    expiry = expires_on or add_months(on, 12)
    if expiry < on:
        raise ValidationError(
            f"points cannot expire on {expiry} before earning on {on}", code="expiry_before_earn"
        )
    with transaction(conn):
        awarded_customer = load(conn, "customer", customer_id)
        if session_id is not None:
            session = load(conn, "session", session_id)
            if session["customer_id"] not in (None, as_int(awarded_customer, "id")):
                raise StateError(
                    f"session {session_id} belongs to another customer", code="session_customer"
                )
        if subscription_id is not None:
            sub = load(conn, "customer_subscription", subscription_id)
            if as_int(sub, "customer_id") != customer_id:
                raise StateError(
                    f"subscription {subscription_id} belongs to another customer",
                    code="subscription_customer",
                )
        balance = _points_balance(conn, customer_id) + points
        return insert(
            conn,
            "points_entry",
            actor,
            customer_id=customer_id,
            customer_subscription_id=subscription_id,
            session_id=session_id,
            kind="earn",
            points=points,
            remaining_points=points,
            balance_after=balance,
            reason=reason.strip(),
            earned_on=on.isoformat(),
            expires_on=expiry.isoformat(),
        )


def _consume_buckets(conn: sqlite3.Connection, customer_id: int, points: int, actor: str) -> None:
    """Spend ``points`` from the soonest-expiring buckets first."""
    rows = conn.execute(
        "SELECT id, remaining_points FROM points_entries"
        " WHERE customer_id = ? AND remaining_points > 0"
        " ORDER BY expires_on IS NULL, expires_on, id",
        (customer_id,),
    ).fetchall()
    available = sum(int(row["remaining_points"]) for row in rows)
    if points > available:
        raise StateError(
            f"customer {customer_id} has {available} points, cannot spend {points}",
            code="insufficient_points",
        )
    left = points
    for row in rows:
        if not left:
            break
        take = min(left, int(row["remaining_points"]))
        apply(
            conn,
            "points_entry",
            int(row["id"]),
            actor,
            remaining_points=int(row["remaining_points"]) - take,
        )
        left -= take


def redeem_points(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    points: int,
    reason: str,
    on: date,
) -> Record:
    """Redeem points oldest-expiry first, refusing an overdraft."""
    if points <= 0:
        raise ValidationError("redeemed points must be positive", code="bad_points")
    reason = require_text(reason, "a redemption needs its reason", code="blank_reason")
    with transaction(conn):
        redeeming_customer = load(conn, "customer", customer_id)
        _consume_buckets(conn, as_int(redeeming_customer, "id"), points, actor)
        return insert(
            conn,
            "points_entry",
            actor,
            customer_id=customer_id,
            kind="redeem",
            points=-points,
            remaining_points=0,
            balance_after=_points_balance(conn, customer_id),
            reason=reason.strip(),
            earned_on=on.isoformat(),
        )


def adjust_points(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    delta: int,
    reason: str,
    on: date,
) -> Record:
    """Correct a balance by a signed delta, with the reason kept.

    A positive correction is a bucket that never expires (it
    repairs our error, so the customer should not race a clock);
    a negative one consumes buckets like a redemption.
    """
    if delta == 0:
        raise ValidationError("a zero adjustment records nothing", code="bad_points")
    reason = require_text(reason, "an adjustment needs its reason", code="blank_reason")
    with transaction(conn):
        adjusted_customer = load(conn, "customer", customer_id)
        if delta < 0:
            _consume_buckets(conn, as_int(adjusted_customer, "id"), -delta, actor)
        return insert(
            conn,
            "points_entry",
            actor,
            customer_id=customer_id,
            kind="adjust",
            points=delta,
            remaining_points=max(0, delta),
            balance_after=_points_balance(conn, customer_id) + (delta if delta > 0 else 0),
            reason=reason.strip(),
            earned_on=on.isoformat(),
        )


def expire_points(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Zero buckets whose last valid day has passed, one entry each."""
    expired: list[Record] = []
    total = 0
    with transaction(conn):
        rows = conn.execute(
            "SELECT id, customer_id, remaining_points, expires_on"
            " FROM points_entries WHERE remaining_points > 0"
            " AND expires_on IS NOT NULL AND expires_on < ? ORDER BY id",
            (today.isoformat(),),
        ).fetchall()
        for row in rows:
            points = int(row["remaining_points"])
            apply(conn, "points_entry", int(row["id"]), actor, remaining_points=0)
            entry = insert(
                conn,
                "points_entry",
                actor,
                customer_id=int(row["customer_id"]),
                kind="expire",
                points=-points,
                remaining_points=0,
                balance_after=_points_balance(conn, int(row["customer_id"])),
                reason=f"bucket {row['id']} expired {row['expires_on']}",
                earned_on=today.isoformat(),
            )
            expired.append(entry)
            total += points
    return {
        "today": today.isoformat(),
        "expired_entries": len(expired),
        "expired_points": total,
        "entries": expired,
    }


def customer_loyalty(
    conn: sqlite3.Connection,
    customer_id: int,
    today: date,
) -> Record:
    """One customer's points balance, tier and near-term expiry."""
    loyal_customer = load(conn, "customer", customer_id)
    balance = _points_balance(conn, as_int(loyal_customer, "id"))
    earned_row = conn.execute(
        "SELECT COALESCE(SUM(points), 0) AS n FROM points_entries"
        " WHERE customer_id = ? AND kind = 'earn'",
        (customer_id,),
    ).fetchone()
    lifetime = int(earned_row["n"])
    tier = next(name for threshold, name in _TIERS if lifetime >= threshold)
    above = [threshold for threshold, _name in _TIERS if threshold > lifetime]
    soon = conn.execute(
        "SELECT COALESCE(SUM(remaining_points), 0) AS n FROM points_entries"
        " WHERE customer_id = ? AND remaining_points > 0"
        " AND expires_on IS NOT NULL AND expires_on >= ? AND expires_on <= ?",
        (customer_id, today.isoformat(), (today + timedelta(days=30)).isoformat()),
    ).fetchone()
    recent = conn.execute(
        "SELECT id, kind, points, reason, earned_on, expires_on"
        " FROM points_entries WHERE customer_id = ? ORDER BY id DESC LIMIT 10",
        (customer_id,),
    ).fetchall()
    return {
        "customer_id": customer_id,
        "balance_points": balance,
        "lifetime_earned": lifetime,
        "tier": tier,
        "points_to_next_tier": (min(above) - lifetime) if above else None,
        "expiring_within_30_days": int(soon["n"]),
        "recent_entries": [
            {
                "entry_id": int(row["id"]),
                "kind": str(row["kind"]),
                "points": int(row["points"]),
                "reason": str(row["reason"]),
                "earned_on": str(row["earned_on"]),
                "expires_on": row["expires_on"],
            }
            for row in recent
        ],
    }
