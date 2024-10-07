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
from datetime import date, datetime, timedelta

from voltline.domain.common import apply, as_str, insert, load
from voltline.errors import StateError, ValidationError
from voltline.specs_privacy import CONSENT_PURPOSES, REQUEST_KINDS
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


def consent_overview(
    conn: sqlite3.Connection, at: datetime | None = None,
) -> Record:
    """Live consent counts per purpose, expiry judged at ``at``."""
    moment = resolve_moment(at)
    rows = conn.execute(
        "SELECT purpose, status, expires_at FROM consent_records"
        " WHERE id IN (SELECT MAX(id) FROM consent_records"
        "              GROUP BY customer_id, purpose)").fetchall()
    purposes: dict[str, dict[str, int]] = {
        purpose: {"granted": 0, "withdrawn": 0, "expired": 0, "superseded": 0}
        for purpose in CONSENT_PURPOSES}
    for row in rows:
        state = str(row["status"])
        if state == "granted" and row["expires_at"] is not None \
                and parse_ts(str(row["expires_at"])) <= moment:
            state = "expired"
        purposes[str(row["purpose"])][state] += 1
    expiring = conn.execute(
        "SELECT COUNT(*) AS n FROM consent_records"
        " WHERE status = 'granted' AND expires_at IS NOT NULL"
        " AND expires_at > ? AND expires_at <= ?",
        (format_ts(moment), format_ts(moment + timedelta(days=30)))).fetchone()
    return {"at": format_ts(moment), "by_purpose": purposes,
            "granted_total": sum(p["granted"] for p in purposes.values()),
            "expiring_within_30_days": int(expiring["n"])}


def open_privacy_request(
    conn: sqlite3.Connection, *, actor: str, customer_id: int, kind: str,
    at: datetime | None = None,
) -> Record:
    """Open a data-subject request on its thirty-day clock.

    A second open request of the same kind for the same customer
    refuses: two clocks for one obligation invite answering the
    wrong one, so the existing request is named instead.
    """
    moment = resolve_moment(at)
    if kind not in REQUEST_KINDS:
        raise ValidationError(f"unknown privacy request kind {kind!r}",
                              code="bad_request_kind")
    with transaction(conn):
        load(conn, "customer", customer_id)
        existing = conn.execute(
            "SELECT id FROM privacy_requests WHERE customer_id = ? AND kind = ?"
            " AND status IN ('received', 'identity_pending', 'in_progress')",
            (customer_id, kind)).fetchone()
        if existing is not None:
            raise StateError(
                f"customer {customer_id} already has open {kind} request "
                f"{existing['id']}", code="request_already_open")
        due = moment.date() + timedelta(days=_RESPONSE_DAYS)
        return insert(
            conn, "privacy_request", actor, customer_id=customer_id, kind=kind,
            status="received", received_at=format_ts(moment),
            due_on=due.isoformat())


def verify_request_identity(
    conn: sqlite3.Connection, request_id: int, *, actor: str, method: str,
    at: datetime | None = None,
) -> Record:
    """Record identity proof; work cannot start without it."""
    moment = resolve_moment(at)
    with transaction(conn):
        request = load(conn, "privacy_request", request_id)
        if as_str(request, "status") not in ("received", "identity_pending"):
            raise StateError(
                f"request {request_id} is {request['status']}; identity "
                "verification belongs before work starts", code="verify_too_late")
        if moment < parse_ts(as_str(request, "received_at")):
            raise ValidationError(
                "identity cannot be verified before the request arrives",
                code="verify_before_receipt")
        return apply(
            conn, "privacy_request", request_id, actor, status="in_progress",
            identity_method=method, identity_verified_at=format_ts(moment))


def request_identity(
    conn: sqlite3.Connection, request_id: int, *, actor: str,
) -> Record:
    """Move a received request to awaiting identity proof."""
    with transaction(conn):
        request = load(conn, "privacy_request", request_id)
        if as_str(request, "status") != "received":
            raise StateError(
                f"request {request_id} is {request['status']}, not newly received",
                code="not_received")
        return apply(conn, "privacy_request", request_id, actor,
                     status="identity_pending")


def extend_request_deadline(
    conn: sqlite3.Connection, request_id: int, *, actor: str, reason: str,
    today: date,
) -> Record:
    """Extend the deadline once, by sixty days, before it lapses.

    The extension exists for complex requests, not for ones
    already overdue: extending after the due date would rewrite
    a breach into compliance, so it refuses and the overdue
    report keeps showing the truth.
    """
    if not reason.strip():
        raise ValidationError("an extension needs its recorded reason",
                              code="blank_extension_reason")
    with transaction(conn):
        request = load(conn, "privacy_request", request_id)
        if as_str(request, "status") not in _OPEN_REQUEST:
            raise StateError(
                f"request {request_id} is {request['status']} and closed to "
                "extension", code="request_closed")
        if request["deadline_extended"]:
            raise StateError(
                f"request {request_id} already used its one extension",
                code="already_extended")
        due = date.fromisoformat(as_str(request, "due_on"))
        if today > due:
            raise StateError(
                f"request {request_id} was due {due}; an overdue request "
                "cannot be extended back into compliance", code="extend_overdue")
        return apply(
            conn, "privacy_request", request_id, actor, deadline_extended=True,
            extension_reason=reason.strip(),
            due_on=(due + timedelta(days=_EXTENSION_DAYS)).isoformat())


