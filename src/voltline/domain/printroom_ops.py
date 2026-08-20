"""Print room operations: jobs, chargeback, paper stock."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    insert,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import move_record, refuse_when
from voltline.errors import ValidationError
from voltline.specs_printroom import PAPER_SIZES
from voltline.store import Record

PAGE_RATES = {"a4": 5, "a3": 10, "letter": 5, "label": 3}


def request_job(
    conn: sqlite3.Connection,
    *,
    actor: str,
    department: str,
    paper_size: str,
    pages: int,
    copies: int,
    requested_on: date,
) -> Record:
    """Request a print job with department chargeback."""
    require_choice(paper_size, PAPER_SIZES, "paper size", code="bad_paper_size")
    refuse_when(
        pages < 1 or copies < 1,
        "pages and copies must be positive",
        code="bad_print_quantity",
        error=ValidationError,
    )
    return insert(
        conn,
        "print_job",
        actor,
        department=require_text(department, "a job names its department", code="blank_department"),
        paper_size=paper_size,
        status="queued",
        pages=pages,
        copies=copies,
        charge_cents=PAGE_RATES[paper_size] * pages * copies,
        requested_on=requested_on.isoformat(),
    )


def complete_job(conn: sqlite3.Connection, job_id: int, *, actor: str) -> Record:
    """Mark a print job done."""
    return move_record(
        conn,
        "print_job",
        job_id,
        actor,
        ("queued", "printing"),
        "done",
        f"cannot complete print_job {job_id} while it is {{status}} (allowed: queued, printing)",
        code="invalid_state",
    )


def count_stock(
    conn: sqlite3.Connection, *, actor: str, paper_size: str, reams: int, counted_on: date
) -> Record:
    """Record a paper stock count."""
    require_choice(paper_size, PAPER_SIZES, "paper size", code="bad_paper_size")
    return insert(
        conn,
        "paper_stock",
        actor,
        paper_size=paper_size,
        reams=reams,
        counted_on=counted_on.isoformat(),
    )


def printroom_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Jobs, pages and chargeback by department in a period."""
    print_period = checked_period(start, end)
    jobs = conn.execute(
        "SELECT department, status, COUNT(*) AS n, SUM(pages * copies) AS pages,"
        " SUM(charge_cents) AS cents FROM print_jobs WHERE requested_on >= ?"
        " AND requested_on <= ? GROUP BY department, status",
        (print_period[0], print_period[1]),
    ).fetchall()
    done = [row for row in jobs if row["status"] == "done"]
    return {
        "period": print_period,
        "job_count": rows_total(jobs),
        "completion_permille": permille_of(rows_share(jobs, "status", "done"), rows_total(jobs)),
        "pages_printed": rows_sum(done, "pages"),
        "chargeback_cents": rows_sum(done, "cents"),
    }
