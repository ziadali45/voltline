"""Document operations: register, versions and retention.

Approving a version supersedes the previous approved version
and advances the document's current version in one transaction,
so exactly one version is current at any time.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    apply_many,
    as_int,
    checked_period,
    horizon_after,
    horizon_window,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_document import DOCUMENT_KINDS
from voltline.store import Record, transaction


def register_document(conn: sqlite3.Connection, *, actor: str,
                      title: str, kind: str, owner: str,
                      review_due_on: date) -> Record:
    """Register a controlled document."""
    if kind not in DOCUMENT_KINDS:
        raise ValidationError(f"unknown document kind {kind!r}", code="bad_document_kind")
    document_title = require_text(title, "a document carries its title",
                                  code="blank_document_title")
    document_owner = require_text(owner, "a document names its owner",
                                  code="blank_document_owner")
    with transaction(conn):
        return insert(conn, "document_record", actor, status="draft",
                      title=document_title, kind=kind,
                      owner=document_owner,
                      review_due_on=review_due_on.isoformat())


def add_version(conn: sqlite3.Connection, document_id: int, *,
                actor: str, storage_ref: str,
                checksum: str) -> Record:
    """Add the next draft version of a document."""
    version_ref = require_text(storage_ref,
                               "a version states where it lives",
                               code="blank_storage_ref")
    version_checksum = require_text(checksum,
                                    "a version carries its checksum",
                                    code="blank_checksum")
    with transaction(conn):
        document = load(conn, "document_record", document_id)
        require_status(document, "document_record",
                       ("draft", "current"), "add versions to")
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS latest"
            " FROM document_versions WHERE document_record_id = ?",
            (document_id,)).fetchone()
        return insert(conn, "document_version", actor,
                      document_record_id=document_id, status="draft",
                      version=int(row["latest"]) + 1,
                      storage_ref=version_ref,
                      checksum=version_checksum)


def approve_version(conn: sqlite3.Connection, version_id: int, *,
                    actor: str, approved_on: date) -> Record:
    """Approve a version, superseding the previous current one."""
    with transaction(conn):
        version = load(conn, "document_version", version_id)
        require_status(version, "document_version", ("draft",),
                       "approve")
        document_id = as_int(version, "document_record_id")
        previous = conn.execute(
            "SELECT id FROM document_versions"
            " WHERE document_record_id = ? AND status = 'approved'",
            (document_id,)).fetchall()
        apply_many(conn, "document_version",
                   [int(row["id"]) for row in previous], actor,
                   status="superseded")
        result = apply(conn, "document_version", version_id, actor,
                       status="approved",
                       approved_on=approved_on.isoformat())
        apply(conn, "document_record", document_id, actor,
              status="current",
              current_version=as_int(version, "version"))
        return result



def archive_document(conn: sqlite3.Connection, document_id: int, *, actor: str) -> Record:
    """Archive a document out of the live register."""
    return transition(conn, "document_record", document_id,
                      actor=actor, allowed=("draft", "current"),
                      target="archived", verb="archive")


def set_retention(conn: sqlite3.Connection, *, actor: str, kind: str,
                  keep_years: int, disposal: str) -> Record:
    """Set the retention policy for a document class."""
    if kind not in DOCUMENT_KINDS:
        raise ValidationError(f"unknown document kind {kind!r}", code="bad_document_kind")
    if keep_years < 1:
        raise ValidationError("retention is at least a year",
                              code="bad_keep_years")
    disposal_route = require_text(disposal,
                                  "a policy states disposal",
                                  code="blank_disposal")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM retention_policies WHERE kind = ?"
            " AND status = 'active'", (kind,)).fetchone()
        if clash is not None:
            raise StateError(f"{kind} already has a retention policy",
                             code="policy_exists")
        return insert(conn, "retention_policy", actor, status="active",
                      kind=kind, keep_years=keep_years,
                      disposal=disposal_route)


def reviews_due(conn: sqlite3.Connection, today: date, *,
                within_days: int = 30) -> Record:
    """Current documents whose review falls in the horizon."""
    window = horizon_window(today, within_days)
    rows = conn.execute(
        "SELECT * FROM document_records WHERE status = 'current'"
        " AND review_due_on <= ? ORDER BY review_due_on",
        (horizon_after(today, within_days).isoformat(),)).fetchall()
    return {"document_count": len(rows), **window,
            "documents": [dict(row) for row in rows]}


def document_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Documents by kind and status with review load."""
    document_period = checked_period(start, end)
    rows = conn.execute(
        "SELECT kind, status, COUNT(*) AS n FROM document_records"
        " WHERE review_due_on >= ? AND review_due_on <= ?"
        " GROUP BY kind, status",
        (document_period[0], document_period[1])).fetchall()
    by_kind: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in rows:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + int(row["n"])
        by_status[row["status"]] = (by_status.get(row["status"], 0)
                                    + int(row["n"]))
    return {"period": document_period,
            "document_count": sum(int(row["n"]) for row in rows),
            "by_kind": by_kind, "by_status": by_status}
