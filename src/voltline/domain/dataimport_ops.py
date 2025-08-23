"""Data import operations: jobs, row errors, mappings.

Finishing a job derives its outcome from row counts: all
imported completes, some errors is partial, none is failed.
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
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

SOURCES = ("partner", "legacy", "manual", "migration")


def queue_import(conn: sqlite3.Connection, *, actor: str,
                 source: str, filename: str,
                 received_on: date) -> Record:
    """Queue a data import job."""
    if source not in SOURCES:
        raise ValidationError(f"unknown source {source!r}",
                              code="bad_import_source")
    named_file = require_text(filename, "an import names its file",
                              code="blank_filename")
    with transaction(conn):
        return insert(conn, "import_job", actor, status="queued",
                      source=source, filename=named_file,
                      received_on=received_on.isoformat())


def start_import(conn: sqlite3.Connection, job_id: int, *,
                 actor: str, total_rows: int) -> Record:
    """Start an import with its total row count."""
    if total_rows < 0:
        raise ValidationError("total rows must not be negative",
                              code="bad_total_rows")
    with transaction(conn):
        job = load(conn, "import_job", job_id)
        require_status(job, "import_job", ("queued",), "start")
        return apply(conn, "import_job", job_id, actor,
                     status="running", total_rows=total_rows)


def record_row_error(conn: sqlite3.Connection, job_id: int, *,
                     actor: str, row_number: int,
                     message: str) -> Record:
    """Record a row that failed to import."""
    if row_number < 1:
        raise ValidationError("row numbers start at one",
                              code="bad_row_number")
    stated = require_text(message, "an error states its message",
                          code="blank_error_message")
    with transaction(conn):
        job = load(conn, "import_job", job_id)
        require_status(job, "import_job", ("running",),
                       "record errors on")
        error = insert(conn, "import_error", actor,
                       import_job_id=job_id, status="open",
                       row_number=row_number, message=stated)
        apply(conn, "import_job", job_id, actor,
              error_rows=as_int(job, "error_rows") + 1)
        return error


def finish_import(conn: sqlite3.Connection, job_id: int, *,
                  actor: str, imported_rows: int) -> Record:
    """Finish an import, deriving outcome from row counts."""
    if imported_rows < 0:
        raise ValidationError("imported rows must not be negative",
                              code="bad_imported_rows")
    with transaction(conn):
        job = load(conn, "import_job", job_id)
        require_status(job, "import_job", ("running",), "finish")
        errors = as_int(job, "error_rows")
        if imported_rows + errors > as_int(job, "total_rows"):
            raise StateError("imported plus errors exceed total",
                             code="import_counts_exceed_total")
        outcome = ("completed" if errors == 0 else
                   "failed" if imported_rows == 0 else "partial")
        return apply(conn, "import_job", job_id, actor,
                     status=outcome, imported_rows=imported_rows)
