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
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_dataimport import SOURCES
from voltline.store import Record, transaction


def queue_import(conn: sqlite3.Connection, *, actor: str,
                 source: str, filename: str,
                 received_on: date) -> Record:
    """Queue a data import job."""
    if source not in SOURCES:
        raise ValidationError(f"unknown source {source!r}", code="bad_import_source")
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
        return apply(conn, "import_job", job_id, actor, status="running", total_rows=total_rows)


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
        return apply(conn, "import_job", job_id, actor, status=outcome, imported_rows=imported_rows)


def resolve_error(conn: sqlite3.Connection, error_id: int, *,
                  actor: str, fixed: bool = True) -> Record:
    """Mark a row error fixed or ignored."""
    return transition(conn, "import_error", error_id, actor=actor,
                      allowed=("open",),
                      target="fixed" if fixed else "ignored",
                      verb="resolve")


def map_field(conn: sqlite3.Connection, *, actor: str, source: str,
              source_column: str, target_field: str) -> Record:
    """Map a source column to a target field."""
    if source not in SOURCES:
        raise ValidationError(f"unknown source {source!r}", code="bad_import_source")
    column = require_text(source_column, "a mapping names its column",
                          code="blank_source_column")
    target = require_text(target_field, "a mapping names its target",
                          code="blank_target_field")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM field_mappings WHERE source = ?"
            " AND source_column = ?", (source, column)).fetchone()
        if clash is not None:
            raise StateError(f"column {column} already mapped",
                             code="column_already_mapped")
        return insert(conn, "field_mapping", actor, source=source,
                      source_column=column, target_field=target)


def import_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Import outcomes and row success in a period."""
    import_period = checked_period(start, end)
    jobs = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(total_rows) AS total,"
        " SUM(imported_rows) AS imported,"
        " SUM(error_rows) AS errors FROM import_jobs"
        " WHERE received_on >= ? AND received_on <= ? GROUP BY status",
        (import_period[0], import_period[1])).fetchall()
    total = sum(int(row["total"]) for row in jobs)
    imported = sum(int(row["imported"]) for row in jobs)
    return {"period": import_period,
            "job_count": sum(int(row["n"]) for row in jobs),
            "jobs_by_status": {row["status"]: int(row["n"])
                               for row in jobs},
            "total_rows": total, "imported_rows": imported,
            "error_rows": sum(int(row["errors"]) for row in jobs),
            "success_permille": permille_of(imported, total)}
