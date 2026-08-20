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

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    checked_period,
    count_by,
    insert,
    load,
    permille_of,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_privacy import CONSENT_PURPOSES, REQUEST_KINDS
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, resolve_moment

_RESPONSE_DAYS = 30
_EXTENSION_DAYS = 60
_OPEN_REQUEST = ("received", "identity_pending", "in_progress")


def record_consent(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    purpose: str,
    source: str,
    at: datetime | None = None,
    expires_at: datetime | None = None,
    evidence: str | None = None,
) -> Record:
    """Grant consent for one purpose, superseding any live grant."""
    consented_at = resolve_moment(at)
    if purpose not in CONSENT_PURPOSES:
        raise ValidationError(f"unknown consent purpose {purpose!r}", code="bad_purpose")
    if expires_at is not None and expires_at <= consented_at:
        raise ValidationError(
            "consent cannot expire before it is granted", code="expiry_before_grant"
        )
    with transaction(conn):
        consenting_customer = load(conn, "customer", customer_id)
        if as_str(consenting_customer, "status") == "closed":
            raise StateError(
                f"customer {customer_id} is closed; consent needs a live account",
                code="customer_closed",
            )
        conn.execute(
            "UPDATE consent_records SET status = 'superseded'"
            " WHERE customer_id = ? AND purpose = ? AND status = 'granted'",
            (customer_id, purpose),
        )
        return insert(
            conn,
            "consent_record",
            actor,
            customer_id=customer_id,
            purpose=purpose,
            status="granted",
            source=source,
            granted_at=format_ts(consented_at),
            expires_at=format_ts(expires_at) if expires_at else None,
            evidence=evidence,
        )


def withdraw_consent(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    purpose: str,
    at: datetime | None = None,
) -> Record:
    """Withdraw the live grant for a purpose, stamping when."""
    withdrawn_at = resolve_moment(at)
    with transaction(conn):
        withdrawing_customer = load(conn, "customer", customer_id)
        row = conn.execute(
            "SELECT id, granted_at FROM consent_records"
            " WHERE customer_id = ? AND purpose = ? AND status = 'granted'"
            " ORDER BY id DESC LIMIT 1",
            (as_int(withdrawing_customer, "id"), purpose),
        ).fetchone()
        if row is None:
            raise StateError(
                f"customer {customer_id} has no live {purpose} consent to withdraw",
                code="no_live_consent",
            )
        if withdrawn_at < parse_ts(str(row["granted_at"])):
            raise ValidationError(
                "withdrawal cannot precede the grant it withdraws", code="withdraw_before_grant"
            )
        return apply(
            conn,
            "consent_record",
            int(row["id"]),
            actor,
            status="withdrawn",
            withdrawn_at=format_ts(withdrawn_at),
        )


def consent_status(
    conn: sqlite3.Connection,
    customer_id: int,
    purpose: str,
    at: datetime | None = None,
) -> Record:
    """The effective consent answer for a purpose at a moment.

    Expiry is judged here, not by a sweep: a granted row whose
    expiry has passed answers ``expired`` even though its stored
    status still says granted, and the answer names the record
    it came from so an auditor can trace it.
    """
    status_at = resolve_moment(at)
    consent_customer = load(conn, "customer", customer_id)
    row = conn.execute(
        "SELECT id, status, source, granted_at, expires_at, withdrawn_at"
        " FROM consent_records WHERE customer_id = ? AND purpose = ?"
        " ORDER BY id DESC LIMIT 1",
        (as_int(consent_customer, "id"), purpose),
    ).fetchone()
    if row is None:
        return {
            "customer_id": customer_id,
            "purpose": purpose,
            "effective_status": "never_asked",
            "consent_record_id": None,
        }
    effective = str(row["status"])
    if (
        effective == "granted"
        and row["expires_at"] is not None
        and parse_ts(str(row["expires_at"])) <= status_at
    ):
        effective = "expired"
    return {
        "customer_id": customer_id,
        "purpose": purpose,
        "effective_status": effective,
        "consent_record_id": int(row["id"]),
        "source": str(row["source"]),
        "granted_at": str(row["granted_at"]),
        "expires_at": row["expires_at"],
        "withdrawn_at": row["withdrawn_at"],
    }


def consent_overview(
    conn: sqlite3.Connection,
    at: datetime | None = None,
) -> Record:
    """Live consent counts per purpose, expiry judged at ``at``."""
    overview_at = resolve_moment(at)
    rows = conn.execute(
        "SELECT purpose, status, expires_at FROM consent_records"
        " WHERE id IN (SELECT MAX(id) FROM consent_records"
        "              GROUP BY customer_id, purpose)"
    ).fetchall()
    purposes: dict[str, dict[str, int]] = {
        purpose: {"granted": 0, "withdrawn": 0, "expired": 0, "superseded": 0}
        for purpose in CONSENT_PURPOSES
    }
    for row in rows:
        state = str(row["status"])
        if (
            state == "granted"
            and row["expires_at"] is not None
            and parse_ts(str(row["expires_at"])) <= overview_at
        ):
            state = "expired"
        purposes[str(row["purpose"])][state] += 1
    expiring = conn.execute(
        "SELECT COUNT(*) AS n FROM consent_records"
        " WHERE status = 'granted' AND expires_at IS NOT NULL"
        " AND expires_at > ? AND expires_at <= ?",
        (format_ts(overview_at), format_ts(overview_at + timedelta(days=30))),
    ).fetchone()
    return {
        "at": format_ts(overview_at),
        "by_purpose": purposes,
        "granted_total": sum(p["granted"] for p in purposes.values()),
        "expiring_within_30_days": int(expiring["n"]),
    }


def open_privacy_request(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    kind: str,
    at: datetime | None = None,
) -> Record:
    """Open a data-subject request on its thirty-day clock.

    A second open request of the same kind for the same customer
    refuses: two clocks for one obligation invite answering the
    wrong one, so the existing request is named instead.
    """
    opened_at = resolve_moment(at)
    if kind not in REQUEST_KINDS:
        raise ValidationError(f"unknown privacy request kind {kind!r}", code="bad_request_kind")
    with transaction(conn):
        privacy_customer = load(conn, "customer", customer_id)
        existing = conn.execute(
            "SELECT id FROM privacy_requests WHERE customer_id = ? AND kind = ?"
            " AND status IN ('received', 'identity_pending', 'in_progress')",
            (as_int(privacy_customer, "id"), kind),
        ).fetchone()
        if existing is not None:
            raise StateError(
                f"customer {customer_id} already has open {kind} request {existing['id']}",
                code="request_already_open",
            )
        due = opened_at.date() + timedelta(days=_RESPONSE_DAYS)
        return insert(
            conn,
            "privacy_request",
            actor,
            customer_id=customer_id,
            kind=kind,
            status="received",
            received_at=format_ts(opened_at),
            due_on=due.isoformat(),
        )


def verify_request_identity(
    conn: sqlite3.Connection,
    request_id: int,
    *,
    actor: str,
    method: str,
    at: datetime | None = None,
) -> Record:
    """Record identity proof; work cannot start without it."""
    verified_at = resolve_moment(at)
    with transaction(conn):
        request = load(conn, "privacy_request", request_id)
        if as_str(request, "status") not in ("received", "identity_pending"):
            raise StateError(
                f"request {request_id} is {request['status']}; identity "
                "verification belongs before work starts",
                code="verify_too_late",
            )
        if verified_at < parse_ts(as_str(request, "received_at")):
            raise ValidationError(
                "identity cannot be verified before the request arrives",
                code="verify_before_receipt",
            )
        return apply(
            conn,
            "privacy_request",
            request_id,
            actor,
            status="in_progress",
            identity_method=method,
            identity_verified_at=format_ts(verified_at),
        )


def request_identity(
    conn: sqlite3.Connection,
    request_id: int,
    *,
    actor: str,
) -> Record:
    """Move a received request to awaiting identity proof."""
    with transaction(conn):
        request = load(conn, "privacy_request", request_id)
        if as_str(request, "status") != "received":
            raise StateError(
                f"request {request_id} is {request['status']}, not newly received",
                code="not_received",
            )
        return apply(conn, "privacy_request", request_id, actor, status="identity_pending")


def extend_request_deadline(
    conn: sqlite3.Connection,
    request_id: int,
    *,
    actor: str,
    reason: str,
    today: date,
) -> Record:
    """Extend the deadline once, by sixty days, before it lapses.

    The extension exists for complex requests, not for ones
    already overdue: extending after the due date would rewrite
    a breach into compliance, so it refuses and the overdue
    report keeps showing the truth.
    """
    reason = require_text(
        reason, "an extension needs its recorded reason", code="blank_extension_reason"
    )
    with transaction(conn):
        request = load(conn, "privacy_request", request_id)
        if as_str(request, "status") not in _OPEN_REQUEST:
            raise StateError(
                f"request {request_id} is {request['status']} and closed to extension",
                code="request_closed",
            )
        if request["deadline_extended"]:
            raise StateError(
                f"request {request_id} already used its one extension", code="already_extended"
            )
        due = date.fromisoformat(as_str(request, "due_on"))
        if today > due:
            raise StateError(
                f"request {request_id} was due {due}; an overdue request "
                "cannot be extended back into compliance",
                code="extend_overdue",
            )
        return apply(
            conn,
            "privacy_request",
            request_id,
            actor,
            deadline_extended=True,
            extension_reason=reason.strip(),
            due_on=(due + timedelta(days=_EXTENSION_DAYS)).isoformat(),
        )


def _anonymise_customer(conn: sqlite3.Connection, customer_id: int, actor: str) -> None:
    apply(
        conn,
        "customer",
        customer_id,
        actor,
        name=f"Erased customer {customer_id}",
        email=f"erased-{customer_id}@invalid.example",
        phone=None,
        tax_id=None,
        status="closed",
    )
    conn.execute(
        "UPDATE consent_records SET status = 'withdrawn', evidence = NULL"
        " WHERE customer_id = ? AND status = 'granted'",
        (customer_id,),
    )


def complete_privacy_request(
    conn: sqlite3.Connection,
    request_id: int,
    *,
    actor: str,
    summary: str,
    at: datetime | None = None,
    export_reference: str | None = None,
) -> Record:
    """Complete a verified request, anonymising on erasure.

    Erasure refuses while the customer balance is non-zero or a
    subscription is live: the financial ledger and the running
    contract must settle first, and the refusal says which.
    Access and portability completions must name the export they
    produced, so "sent" is traceable to an artefact.
    """
    completed_at = resolve_moment(at)
    summary = require_text(summary, "completion needs an outcome summary", code="blank_summary")
    with transaction(conn):
        request = load(conn, "privacy_request", request_id)
        if as_str(request, "status") != "in_progress":
            raise StateError(
                f"request {request_id} is {request['status']}; only verified "
                "in-progress work completes",
                code="not_in_progress",
            )
        kind = as_str(request, "kind")
        customer_id = as_int(request, "customer_id")
        if kind in ("access", "portability") and not export_reference:
            raise ValidationError(
                f"a {kind} completion must name its export reference",
                code="missing_export_reference",
            )
        if kind == "erasure":
            requesting_customer = load(conn, "customer", customer_id)
            if as_int(requesting_customer, "balance_cents") != 0:
                raise StateError(
                    f"customer {customer_id} balance is "
                    f"{requesting_customer['balance_cents']} cents; settle it before erasure",
                    code="erasure_balance_open",
                )
            live_sub = conn.execute(
                "SELECT id FROM customer_subscriptions WHERE customer_id = ?"
                " AND status IN ('trialing', 'active', 'paused')",
                (customer_id,),
            ).fetchone()
            if live_sub is not None:
                raise StateError(
                    f"customer {customer_id} has live subscription "
                    f"{live_sub['id']}; cancel it before erasure",
                    code="erasure_subscription_live",
                )
            _anonymise_customer(conn, customer_id, actor)
        completed = apply(
            conn,
            "privacy_request",
            request_id,
            actor,
            status="completed",
            completed_at=format_ts(completed_at),
            outcome_summary=summary.strip(),
            export_reference=export_reference,
        )
        due = date.fromisoformat(as_str(request, "due_on"))
        return {
            "request": completed,
            "met_deadline": completed_at.date() <= due,
            "days_taken": (
                completed_at.date() - parse_ts(as_str(request, "received_at")).date()
            ).days,
        }


def reject_privacy_request(
    conn: sqlite3.Connection,
    request_id: int,
    *,
    actor: str,
    reason: str,
    at: datetime | None = None,
) -> Record:
    """Reject an open request with the exemption recorded."""
    rejected_at = resolve_moment(at)
    reason = require_text(
        reason, "a rejection without its reason is not an answer", code="blank_rejection"
    )
    with transaction(conn):
        request = load(conn, "privacy_request", request_id)
        if as_str(request, "status") not in _OPEN_REQUEST:
            raise StateError(
                f"request {request_id} is {request['status']} already", code="request_closed"
            )
        return apply(
            conn,
            "privacy_request",
            request_id,
            actor,
            status="rejected",
            completed_at=format_ts(rejected_at),
            rejection_reason=reason.strip(),
        )


def overdue_privacy_requests(conn: sqlite3.Connection, today: date) -> Record:
    """Open requests past due or due within a week, oldest first."""
    rows = conn.execute(
        "SELECT pr.id, pr.customer_id, pr.kind, pr.status, pr.received_at,"
        " pr.due_on, pr.deadline_extended FROM privacy_requests pr"
        " WHERE pr.status IN ('received', 'identity_pending', 'in_progress')"
        " AND pr.due_on <= ? ORDER BY pr.due_on, pr.id",
        ((today + timedelta(days=7)).isoformat(),),
    ).fetchall()
    overdue: list[Record] = []
    due_soon: list[Record] = []
    for row in rows:
        due = date.fromisoformat(str(row["due_on"]))
        entry: Record = {
            "request_id": int(row["id"]),
            "customer_id": int(row["customer_id"]),
            "kind": str(row["kind"]),
            "status": str(row["status"]),
            "due_on": str(row["due_on"]),
            "deadline_extended": bool(row["deadline_extended"]),
            "days_overdue": max(0, (today - due).days),
            "awaiting_identity": row["status"] != "in_progress",
        }
        (overdue if due < today else due_soon).append(entry)
    return {
        "today": today.isoformat(),
        "overdue": overdue,
        "due_within_7_days": due_soon,
        "overdue_count": len(overdue),
        "due_soon_count": len(due_soon),
    }


def privacy_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Requests received in a period: kinds, outcomes, timeliness."""
    rows = conn.execute(
        "SELECT kind, status, received_at, due_on, completed_at,"
        " deadline_extended FROM privacy_requests"
        " WHERE received_at >= ? AND received_at < ?",
        (f"{start.isoformat()}T00:00:00Z", f"{(end + timedelta(days=1)).isoformat()}T00:00:00Z"),
    ).fetchall()
    by_kind = dict.fromkeys(REQUEST_KINDS, 0)
    by_status = count_by(row["status"] for row in rows)
    completed = on_time = extended = 0
    durations: list[int] = []
    for row in rows:
        by_kind[str(row["kind"])] += 1
        extended += bool(row["deadline_extended"])
        if row["status"] == "completed" and row["completed_at"]:
            completed += 1
            done = parse_ts(str(row["completed_at"])).date()
            on_time += done <= date.fromisoformat(str(row["due_on"]))
            durations.append((done - parse_ts(str(row["received_at"])).date()).days)
    return {
        "period": checked_period(start, end),
        "received": len(rows),
        "by_kind": by_kind,
        "by_status": by_status,
        "completed": completed,
        "extended": extended,
        "on_time_permille": permille_of(on_time, completed) if completed else None,
        "median_days_to_complete": (sorted(durations)[len(durations) // 2] if durations else None),
    }


def customer_privacy_summary(
    conn: sqlite3.Connection,
    customer_id: int,
    at: datetime | None = None,
) -> Record:
    """Everything privacy-held about one customer, in one answer."""
    summary_at = resolve_moment(at)
    summarised_customer = load(conn, "customer", customer_id)
    consents = {
        purpose: consent_status(conn, customer_id, purpose, summary_at)["effective_status"]
        for purpose in CONSENT_PURPOSES
    }
    requests = conn.execute(
        "SELECT id, kind, status, received_at, due_on FROM privacy_requests"
        " WHERE customer_id = ? ORDER BY id DESC",
        (customer_id,),
    ).fetchall()
    sessions = conn.execute(
        "SELECT COUNT(*) AS n FROM sessions WHERE customer_id = ?", (customer_id,)
    ).fetchone()
    return {
        "customer_id": customer_id,
        "customer_status": as_str(summarised_customer, "status"),
        "consents": consents,
        "requests": [
            {
                "request_id": int(row["id"]),
                "kind": str(row["kind"]),
                "status": str(row["status"]),
                "received_at": str(row["received_at"]),
                "due_on": str(row["due_on"]),
            }
            for row in requests
        ],
        "open_requests": sum(1 for row in requests if row["status"] in _OPEN_REQUEST),
        "charging_sessions_held": int(sessions["n"]),
    }
