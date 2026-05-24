"""Reader operations: card readers and health checks."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_text,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_readers import CHECK_RESULTS, READER_KINDS
from voltline.store import Record, transaction

CHECK_INTERVAL_DAYS = 91


def register_reader(conn: sqlite3.Connection, *, actor: str,
                    charge_point_id: int, kind: str,
                    firmware: str, installed_on: date,
                    next_check_on: date) -> Record:
    """Register a card reader."""
    if kind not in READER_KINDS:
        raise ValidationError(f"unknown reader kind {kind!r}",
                              code="bad_reader_kind")
    with transaction(conn):
        point = load(conn, "charge_point", charge_point_id)
        return insert(conn, "card_reader", actor,
                      charge_point_id=as_int(point, "id"),
                      kind=kind, status="working",
                      firmware=require_text(
                          firmware, "a reader names its firmware",
                          code="blank_firmware"),
                      installed_on=installed_on.isoformat(),
                      next_check_on=next_check_on.isoformat())


def check_reader(conn: sqlite3.Connection, reader_id: int, *,
                 actor: str, result: str, reads_tested: int,
                 reads_failed: int, checked_on: date) -> Record:
    """Check a reader; failed reads cannot exceed tested."""
    if result not in CHECK_RESULTS:
        raise ValidationError(f"unknown check result {result!r}",
                              code="bad_check_result")
    if reads_failed > reads_tested:
        raise ValidationError(
            "failed reads cannot exceed tested reads",
            code="bad_read_counts")
    with transaction(conn):
        load(conn, "card_reader", reader_id)
        check = insert(conn, "reader_check", actor,
                       card_reader_id=reader_id, result=result,
                       reads_tested=reads_tested,
                       reads_failed=reads_failed,
                       checked_on=checked_on.isoformat())
        apply(conn, "card_reader", reader_id, actor,
              status="fault" if result == "fail" else "working",
              next_check_on=(checked_on + timedelta(
                  days=CHECK_INTERVAL_DAYS)).isoformat())
        return check


def readers_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Readers working and read failure rate in a period."""
    readers_period = checked_period(start, end)
    readers = conn.execute(
        "SELECT status, COUNT(*) AS n FROM card_readers"
        " GROUP BY status").fetchall()
    checks = conn.execute(
        "SELECT result, COUNT(*) AS n,"
        " SUM(reads_tested) AS tested,"
        " SUM(reads_failed) AS failed FROM reader_checks"
        " WHERE checked_on >= ? AND checked_on <= ?"
        " GROUP BY result",
        (readers_period[0], readers_period[1])).fetchall()
    total = sum(int(row["n"]) for row in readers)
    tested = sum(int(row["tested"]) for row in checks)
    return {"period": readers_period, "reader_count": total,
            "working_permille": permille_of(
                sum(int(row["n"]) for row in readers
                    if row["status"] == "working"), total),
            "check_count": sum(int(row["n"]) for row in checks),
            "read_failure_permille": (
                round_ratio(
                    sum(int(row["failed"]) for row in checks)
                    * 1000, tested) if tested else 0)}
