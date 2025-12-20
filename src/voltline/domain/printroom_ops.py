"""Print room operations: jobs, chargeback, paper stock."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_printroom import PAPER_SIZES
from voltline.store import Record, transaction

PAGE_RATES = {"a4": 5, "a3": 10, "letter": 5, "label": 3}


def request_job(conn: sqlite3.Connection, *, actor: str,
                department: str, paper_size: str, pages: int,
                copies: int, requested_on: date) -> Record:
    """Request a print job with department chargeback."""
    if paper_size not in PAPER_SIZES:
        raise ValidationError(f"unknown paper size {paper_size!r}",
                              code="bad_paper_size")
    if pages < 1 or copies < 1:
        raise ValidationError("pages and copies must be positive",
                              code="bad_print_quantity")
    with transaction(conn):
        return insert(conn, "print_job", actor,
                      department=require_text(
                          department, "a job names its department",
                          code="blank_department"),
                      paper_size=paper_size, status="queued",
                      pages=pages, copies=copies,
                      charge_cents=PAGE_RATES[paper_size] * pages
                      * copies,
                      requested_on=requested_on.isoformat())


def complete_job(conn: sqlite3.Connection, job_id: int, *,
                 actor: str) -> Record:
    """Mark a print job done."""
    with transaction(conn):
        job = load(conn, "print_job", job_id)
        require_status(job, "print_job",
                       ("queued", "printing"), "complete")
        return apply(conn, "print_job", job_id, actor,
                     status="done")


def count_stock(conn: sqlite3.Connection, *, actor: str,
                paper_size: str, reams: int,
                counted_on: date) -> Record:
    """Record a paper stock count."""
    if paper_size not in PAPER_SIZES:
        raise ValidationError(f"unknown paper size {paper_size!r}",
                              code="bad_paper_size")
    with transaction(conn):
        return insert(conn, "paper_stock", actor,
                      paper_size=paper_size, reams=reams,
                      counted_on=counted_on.isoformat())


def printroom_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Jobs, pages and chargeback by department in a period."""
    print_period = checked_period(start, end)
    jobs = conn.execute(
        "SELECT department, status, COUNT(*) AS n,"
        " SUM(pages * copies) AS pages,"
        " SUM(charge_cents) AS cents FROM print_jobs"
        " WHERE requested_on >= ? AND requested_on <= ?"
        " GROUP BY department, status",
        (print_period[0], print_period[1])).fetchall()
    total = sum(int(row["n"]) for row in jobs)
    done = [row for row in jobs if row["status"] == "done"]
    return {"period": print_period, "job_count": total,
            "completion_permille": permille_of(
                sum(int(row["n"]) for row in done), total),
            "pages_printed": sum(int(row["pages"]) for row in done),
            "chargeback_cents": sum(int(row["cents"])
                                    for row in done)}
