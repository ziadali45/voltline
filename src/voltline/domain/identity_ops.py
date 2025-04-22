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
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

DOCUMENT_KINDS = ("passport", "driving_licence", "national_id")
VALIDITY_DAYS = 365


def submit_check(conn: sqlite3.Connection, *, actor: str,
                 customer_id: int, document_kind: str,
                 document_ref: str, submitted_on: date) -> Record:
    """Submit an identity check; one pending per customer."""
    if document_kind not in DOCUMENT_KINDS:
        raise ValidationError(f"unknown document kind {document_kind!r}",
                              code="bad_document_kind")
    check_ref = require_text(document_ref,
                             "a check references its document",
                             code="blank_document_ref")
    with transaction(conn):
        check_customer = load(conn, "customer", customer_id)
        pending = conn.execute(
            "SELECT id FROM identity_checks WHERE customer_id = ?"
            " AND status = 'pending'",
            (as_int(check_customer, "id"),)).fetchone()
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

