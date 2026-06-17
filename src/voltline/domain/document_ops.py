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
    require_choice,
    require_text,
    rows_total,
)
from voltline.domain.family import load_in_status, move_record, refuse_when, require_unique
from voltline.errors import ValidationError
from voltline.queries import due_rows
from voltline.specs_document import DOCUMENT_KINDS
from voltline.store import Record, transaction


def register_document(conn: sqlite3.Connection, *, actor: str,
                      title: str, kind: str, owner: str,
                      review_due_on: date) -> Record:
    """Register a controlled document."""
    require_choice(kind, DOCUMENT_KINDS, "document kind", code="bad_document_kind")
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
        load_in_status(conn, "document_record", document_id, ("draft", "current"),
                       f"cannot add versions to document_record {document_id} while it"
                       " is" " {status} (allowed: draft, current)", code="invalid_state")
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
        version = load_in_status(conn, "document_version", version_id, ("draft",),
                                 f"cannot approve document_version {version_id} while it"
                                 " is" " {status} (allowed: draft)", code="invalid_state")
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
    return move_record(conn, "document_record", document_id, actor, ("draft", "current"),
                       "archived",
                       f"cannot archive document_record {document_id} while it is" " {status}"
                       " (allowed: draft, current)", code="invalid_state")


def set_retention(conn: sqlite3.Connection, *, actor: str, kind: str,
                  keep_years: int, disposal: str) -> Record:
    """Set the retention policy for a document class."""
    require_choice(kind, DOCUMENT_KINDS, "document kind", code="bad_document_kind")
    refuse_when(keep_years < 1, "retention is at least a year", code="bad_keep_years",
                error=ValidationError)
    disposal_route = require_text(disposal,
                                  "a policy states disposal",
                                  code="blank_disposal")
    with transaction(conn):
        require_unique(conn, "retention_policy", f"{kind} already has a retention policy",
                       code="policy_exists", kind=kind, status="active")
        return insert(conn, "retention_policy", actor, status="active",
                      kind=kind, keep_years=keep_years,
                      disposal=disposal_route)


def reviews_due(conn: sqlite3.Connection, today: date, *,
                within_days: int = 30) -> Record:
    """Current documents whose review falls in the horizon."""
    window = horizon_window(today, within_days)
    rows = due_rows(conn, "document_record", statuses=("current",), date_field="review_due_on",
                    horizon=horizon_after(today, within_days).isoformat())
    return {"document_count": len(rows), **window,
            "documents": [dict(row) for row in rows]}


def document_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Documents by kind and status with review load."""
    document_period = checked_period(start, end)
    rows = conn.execute(
        "SELECT kind, status, COUNT(*) AS n FROM document_records"
        " WHERE review_due_on >= ? AND review_due_on <= ?"
        " GROUP BY kind, status", (document_period[0], document_period[1])).fetchall()
    by_kind: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in rows:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + int(row["n"])
        by_status[row["status"]] = (by_status.get(row["status"], 0) + int(row["n"]))
    return {"period": document_period,
            "document_count": rows_total(rows),
            "by_kind": by_kind, "by_status": by_status}
