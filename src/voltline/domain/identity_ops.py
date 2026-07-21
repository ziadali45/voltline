"""Identity verification operations: checks and single review.

Approval requires at least one submitted document and sets a
one-year expiry; the review row and the check status move in
one transaction, and a check can be reviewed only once.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_choice,
    require_status,
    require_text,
    sweep_due,
)
from voltline.domain.family import period_trend
from voltline.errors import StateError
from voltline.specs_identity import DOCUMENT_KINDS
from voltline.store import Record, transaction

VALIDITY_DAYS = 365


def submit_check(conn: sqlite3.Connection, *, actor: str,
                 customer_id: int, document_kind: str,
                 document_ref: str, submitted_on: date) -> Record:
    """Submit an identity check; one pending per customer."""
    require_choice(document_kind, DOCUMENT_KINDS, "document kind", code="bad_document_kind")
    check_ref = require_text(document_ref,
                             "a check references its document",
                             code="blank_document_ref")
    with transaction(conn):
        check_customer = load(conn, "customer", customer_id)
        pending = conn.execute(
            "SELECT id FROM identity_checks WHERE customer_id = ?"
            " AND status = 'pending'", (as_int(check_customer, "id"),)).fetchone()
        if pending is not None:
            raise StateError(f"customer {customer_id} already has pending "
                             f"check {pending['id']}",
                             code="check_pending")
        return insert(conn, "identity_check", actor,
                      customer_id=as_int(check_customer, "id"),
                      status="pending", document_kind=document_kind,
                      document_ref=check_ref,
                      submitted_on=submitted_on.isoformat())


def attach_document(conn: sqlite3.Connection, check_id: int, *,
                    actor: str, storage_ref: str, checksum: str,
                    uploaded_on: date) -> Record:
    """Attach a document image reference to a pending check."""
    document_storage = require_text(storage_ref,
                                    "name where the document is stored",
                                    code="blank_storage_ref")
    document_checksum = require_text(checksum,
                                     "a document carries its checksum",
                                     code="blank_checksum")
    with transaction(conn):
        check = load(conn, "identity_check", check_id)
        require_status(check, "identity_check", ("pending",),
                       "attach documents to")
        return insert(conn, "identity_document", actor,
                      identity_check_id=check_id, status="submitted",
                      storage_ref=document_storage,
                      checksum=document_checksum,
                      uploaded_on=uploaded_on.isoformat())


def review_check(conn: sqlite3.Connection, check_id: int, *, actor: str,
                 reviewer: str, reviewed_on: date, approved: bool = True,
                 notes: str | None = None) -> Record:
    """Review a pending check once, approving with an expiry."""
    check_reviewer = require_text(reviewer, "a review names its reviewer",
                                  code="blank_reviewer")
    if not approved:
        notes = require_text(notes or "",
                             "rejecting a check states why",
                             code="blank_rejection_reason")
    with transaction(conn):
        check = load(conn, "identity_check", check_id)
        require_status(check, "identity_check", ("pending",), "review")
        documents = conn.execute(
            "SELECT id FROM identity_documents"
            " WHERE identity_check_id = ? AND status = 'submitted'"
            " ORDER BY id", (check_id,)).fetchall()
        if approved and not documents:
            raise StateError("cannot approve a check with no document",
                             code="no_document")
        review = insert(conn, "verification_review", actor,
                        identity_check_id=check_id,
                        status="approved" if approved else "rejected",
                        reviewer=check_reviewer,
                        reviewed_on=reviewed_on.isoformat(), notes=notes)
        for row in documents:
            apply(conn, "identity_document", int(row["id"]), actor,
                  status="accepted" if approved else "rejected")
        if approved:
            expiry = reviewed_on + timedelta(days=VALIDITY_DAYS)
            apply(conn, "identity_check", check_id, actor,
                  status="approved", expires_on=expiry.isoformat())
        else:
            apply(conn, "identity_check", check_id, actor,
                  status="rejected", rejection_reason=notes)
        return review


def sweep_expired_checks(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Expire approved checks past their validity."""
    ids = sweep_due(conn, "identity_check", actor=actor,
                    date_field="expires_on", before=today,
                    from_statuses=("approved",), target="expired")
    return {"today": today.isoformat(), "expired": len(ids)}


def customer_verification(conn: sqlite3.Connection, customer_id: int, today: date) -> Record:
    """Whether a customer is currently identity-verified."""
    verified_customer = load(conn, "customer", customer_id)
    checks = conn.execute(
        "SELECT status, COUNT(*) AS n, MAX(expires_on) AS latest"
        " FROM identity_checks WHERE customer_id = ?"
        " GROUP BY status", (as_int(verified_customer, "id"),)).fetchall()
    approved = [row for row in checks
                if row["status"] == "approved"
                and row["latest"] is not None
                and str(row["latest"]) >= today.isoformat()]
    return {"customer_id": customer_id, "verified": bool(approved),
            "expires_on": (str(approved[0]["latest"])
                           if approved else None),
            "checks": sum(int(row["n"]) for row in checks),
            "checks_by_status": grouped_counts(checks)}


def checks_expiring(conn: sqlite3.Connection, today: date, *,
                    within_days: int = 30) -> Record:
    """Approved checks expiring inside the horizon."""
    check_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT id, customer_id, expires_on FROM identity_checks"
        " WHERE status = 'approved' AND expires_on <= ?"
        " ORDER BY expires_on, id", (check_horizon.isoformat(),)).fetchall()
    expiring = [{"check_id": int(row["id"]),
                 "customer_id": int(row["customer_id"]), "expires_on": str(row["expires_on"]),
                 "overdue": str(row["expires_on"]) < today.isoformat()} for row in rows]
    return {**horizon_window(today, within_days), "expiring": expiring,
            "check_count": len(expiring)}


def identity_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Identity checks submitted and approval rate in a period."""
    identity_period = checked_period(start, end)
    checks = conn.execute(
        "SELECT status, document_kind, COUNT(*) AS n"
        " FROM identity_checks WHERE submitted_on >= ?"
        " AND submitted_on <= ? GROUP BY status, document_kind",
        (start.isoformat(), end.isoformat())).fetchall()
    decided = sum(int(row["n"]) for row in checks
                  if row["status"] in ("approved", "rejected",
                                       "expired"))
    approved = sum(int(row["n"]) for row in checks
                   if row["status"] in ("approved", "expired"))
    by_status: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    for row in checks:
        by_status[row["status"]] = by_status.get(row["status"], 0) + int(row["n"])
        by_kind[row["document_kind"]] = (by_kind.get(row["document_kind"], 0)
                                         + int(row["n"]))
    return {"period": identity_period,
            "checks": sum(int(row["n"]) for row in checks),
            "by_status": by_status, "by_document_kind": by_kind,
            "approval_permille": permille_of(approved, decided)
            if decided else None}


def identity_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Identity trend against the previous equal period.

    The identity metrics for ``start``..``end`` beside the equal
    window before it, one delta per identity metric.
    """
    return period_trend(conn, start, end, identity_report)
