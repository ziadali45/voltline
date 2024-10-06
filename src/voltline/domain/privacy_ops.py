"""Consent and data-subject request operations.

Consent answers are append-only history with one live answer
per purpose: granting again supersedes the previous grant,
withdrawing stamps the withdrawal, and expiry is evaluated at
read time against the moment asked about — a consent that
lapsed yesterday must not read as granted today just because
no sweep has run.

Privacy requests run against a thirty-day clock from receipt.
Identity verification gates the work (an access export handed
to an impostor is a breach, not a service), the deadline can be
extended once by sixty days with the reason recorded, and
erasure completion anonymises the customer row in the same
transaction that completes the request, refusing while money
is still owed either way because the ledger must stay
attributable until it settles.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from voltline.domain.common import apply, as_str, insert, load
from voltline.errors import StateError, ValidationError
from voltline.specs_privacy import CONSENT_PURPOSES
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, resolve_moment

_RESPONSE_DAYS = 30
_EXTENSION_DAYS = 60
_OPEN_REQUEST = ("received", "identity_pending", "in_progress")


def record_consent(
    conn: sqlite3.Connection, *, actor: str, customer_id: int, purpose: str,
    source: str, at: datetime | None = None,
    expires_at: datetime | None = None, evidence: str | None = None,
) -> Record:
    """Grant consent for one purpose, superseding any live grant."""
    moment = resolve_moment(at)
    if purpose not in CONSENT_PURPOSES:
        raise ValidationError(f"unknown consent purpose {purpose!r}",
                              code="bad_purpose")
    if expires_at is not None and expires_at <= moment:
        raise ValidationError(
            "consent cannot expire before it is granted", code="expiry_before_grant")
    with transaction(conn):
        customer = load(conn, "customer", customer_id)
        if as_str(customer, "status") == "closed":
            raise StateError(
                f"customer {customer_id} is closed; consent needs a live account",
                code="customer_closed")
        conn.execute(
            "UPDATE consent_records SET status = 'superseded'"
            " WHERE customer_id = ? AND purpose = ? AND status = 'granted'",
            (customer_id, purpose))
        return insert(
            conn, "consent_record", actor, customer_id=customer_id,
            purpose=purpose, status="granted", source=source,
            granted_at=format_ts(moment),
            expires_at=format_ts(expires_at) if expires_at else None,
            evidence=evidence)


def withdraw_consent(
    conn: sqlite3.Connection, *, actor: str, customer_id: int, purpose: str,
    at: datetime | None = None,
) -> Record:
    """Withdraw the live grant for a purpose, stamping when."""
    moment = resolve_moment(at)
    with transaction(conn):
        load(conn, "customer", customer_id)
        row = conn.execute(
            "SELECT id, granted_at FROM consent_records"
            " WHERE customer_id = ? AND purpose = ? AND status = 'granted'"
            " ORDER BY id DESC LIMIT 1", (customer_id, purpose)).fetchone()
        if row is None:
            raise StateError(
                f"customer {customer_id} has no live {purpose} consent to withdraw",
                code="no_live_consent")
        if moment < parse_ts(str(row["granted_at"])):
            raise ValidationError(
                "withdrawal cannot precede the grant it withdraws",
                code="withdraw_before_grant")
        return apply(conn, "consent_record", int(row["id"]), actor,
                     status="withdrawn", withdrawn_at=format_ts(moment))


def consent_status(
    conn: sqlite3.Connection, customer_id: int, purpose: str,
    at: datetime | None = None,
) -> Record:
    """The effective consent answer for a purpose at a moment.

    Expiry is judged here, not by a sweep: a granted row whose
    expiry has passed answers ``expired`` even though its stored
    status still says granted, and the answer names the record
    it came from so an auditor can trace it.
    """
    moment = resolve_moment(at)
    load(conn, "customer", customer_id)
    row = conn.execute(
        "SELECT id, status, source, granted_at, expires_at, withdrawn_at"
        " FROM consent_records WHERE customer_id = ? AND purpose = ?"
        " ORDER BY id DESC LIMIT 1", (customer_id, purpose)).fetchone()
    if row is None:
        return {"customer_id": customer_id, "purpose": purpose,
                "effective_status": "never_asked", "consent_record_id": None}
    effective = str(row["status"])
    if effective == "granted" and row["expires_at"] is not None \
            and parse_ts(str(row["expires_at"])) <= moment:
        effective = "expired"
    return {"customer_id": customer_id, "purpose": purpose,
            "effective_status": effective,
            "consent_record_id": int(row["id"]),
            "source": str(row["source"]),
            "granted_at": str(row["granted_at"]),
            "expires_at": row["expires_at"],
            "withdrawn_at": row["withdrawn_at"]}


