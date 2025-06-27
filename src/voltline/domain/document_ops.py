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
    as_int,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.store import Record, transaction

DOCUMENT_KINDS = ("policy", "procedure", "contract", "certificate",
                  "manual", "record")


def register_document(conn: sqlite3.Connection, *, actor: str,
                      title: str, kind: str, owner: str,
                      review_due_on: date) -> Record:
    """Register a controlled document."""
    if kind not in DOCUMENT_KINDS:
        raise ValidationError(f"unknown document kind {kind!r}",
                              code="bad_document_kind")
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
        for row in previous:
            apply(conn, "document_version", int(row["id"]), actor,
                  status="superseded")
        result = apply(conn, "document_version", version_id, actor,
                       status="approved",
                       approved_on=approved_on.isoformat())
        apply(conn, "document_record", document_id, actor,
              status="current",
              current_version=as_int(version, "version"))
        return result

