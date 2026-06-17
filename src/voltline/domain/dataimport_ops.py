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
    grouped_counts,
    insert,
    permille_of,
    require_choice,
    require_text,
    rows_total,
)
from voltline.domain.family import load_in_status, move_record, refuse_when, require_unique
from voltline.errors import ValidationError
from voltline.specs_dataimport import SOURCES
from voltline.store import Record, transaction


def queue_import(conn: sqlite3.Connection, *, actor: str,
                 source: str, filename: str,
                 received_on: date) -> Record:
    """Queue a data import job."""
    require_choice(source, SOURCES, "source", code="bad_import_source")
    named_file = require_text(filename, "an import names its file",
                              code="blank_filename")
    with transaction(conn):
        return insert(conn, "import_job", actor, status="queued",
                      source=source, filename=named_file,
                      received_on=received_on.isoformat())


def start_import(conn: sqlite3.Connection, job_id: int, *,
                 actor: str, total_rows: int) -> Record:
    """Start an import with its total row count."""
    refuse_when(total_rows < 0, "total rows must not be negative", code="bad_total_rows",
                error=ValidationError)
    with transaction(conn):
        load_in_status(conn, "import_job", job_id, ("queued",),
                       f"cannot start import_job {job_id} while it is" " {status} (allowed:"
                       " queued)", code="invalid_state")
        return apply(conn, "import_job", job_id, actor, status="running", total_rows=total_rows)


def record_row_error(conn: sqlite3.Connection, job_id: int, *,
                     actor: str, row_number: int,
                     message: str) -> Record:
    """Record a row that failed to import."""
    refuse_when(row_number < 1, "row numbers start at one", code="bad_row_number",
                error=ValidationError)
    stated = require_text(message, "an error states its message",
                          code="blank_error_message")
    with transaction(conn):
        job = load_in_status(conn, "import_job", job_id, ("running",),
                             f"cannot record errors on import_job {job_id} while it is" " {status}"
                             " (allowed: running)", code="invalid_state")
        error = insert(conn, "import_error", actor,
                       import_job_id=job_id, status="open",
                       row_number=row_number, message=stated)
        apply(conn, "import_job", job_id, actor,
              error_rows=as_int(job, "error_rows") + 1)
        return error


def finish_import(conn: sqlite3.Connection, job_id: int, *,
                  actor: str, imported_rows: int) -> Record:
    """Finish an import, deriving outcome from row counts."""
    refuse_when(imported_rows < 0, "imported rows must not be negative", code="bad_imported_rows",
                error=ValidationError)
    with transaction(conn):
        job = load_in_status(conn, "import_job", job_id, ("running",),
                             f"cannot finish import_job {job_id} while it is" " {status} (allowed:"
                             " running)", code="invalid_state")
        errors = as_int(job, "error_rows")
        refuse_when(imported_rows + errors > as_int(job, "total_rows"),
                    "imported plus errors exceed total", code="import_counts_exceed_total")
        outcome = ("completed" if errors == 0 else
                   "failed" if imported_rows == 0 else "partial")
        return apply(conn, "import_job", job_id, actor, status=outcome, imported_rows=imported_rows)


def resolve_error(conn: sqlite3.Connection, error_id: int, *,
                  actor: str, fixed: bool = True) -> Record:
    """Mark a row error fixed or ignored."""
    return move_record(conn, "import_error", error_id, actor, ("open",),
                       "fixed" if fixed else "ignored",
                       f"cannot resolve import_error {error_id} while it is" " {status} (allowed:"
                       " open)", code="invalid_state")


def map_field(conn: sqlite3.Connection, *, actor: str, source: str,
              source_column: str, target_field: str) -> Record:
    """Map a source column to a target field."""
    require_choice(source, SOURCES, "source", code="bad_import_source")
    column = require_text(source_column, "a mapping names its column",
                          code="blank_source_column")
    target = require_text(target_field, "a mapping names its target",
                          code="blank_target_field")
    with transaction(conn):
        require_unique(conn, "field_mapping", f"column {column} already mapped",
                       code="column_already_mapped", source=source, source_column=column)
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
            "job_count": rows_total(jobs),
            "jobs_by_status": grouped_counts(jobs),
            "total_rows": total, "imported_rows": imported,
            "error_rows": sum(int(row["errors"]) for row in jobs),
            "success_permille": permille_of(imported, total)}
