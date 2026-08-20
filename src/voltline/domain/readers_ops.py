"""Reader operations: card readers and health checks."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    checked_period,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, refuse_when
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.specs_readers import CHECK_RESULTS, READER_KINDS
from voltline.store import Record

CHECK_INTERVAL_DAYS = 91


def register_reader(
    conn: sqlite3.Connection,
    *,
    actor: str,
    charge_point_id: int,
    kind: str,
    firmware: str,
    installed_on: date,
    next_check_on: date,
) -> Record:
    """Register a card reader."""
    require_choice(kind, READER_KINDS, "reader kind", code="bad_reader_kind")
    return create_child(
        conn,
        actor,
        "card_reader",
        "charge_point",
        charge_point_id,
        "charge_point_id",
        kind=kind,
        status="working",
        firmware=require_text(firmware, "a reader names its firmware", code="blank_firmware"),
        installed_on=installed_on.isoformat(),
        next_check_on=next_check_on.isoformat(),
    )


def check_reader(
    conn: sqlite3.Connection,
    reader_id: int,
    *,
    actor: str,
    result: str,
    reads_tested: int,
    reads_failed: int,
    checked_on: date,
) -> Record:
    """Check a reader; failed reads cannot exceed tested."""
    require_choice(result, CHECK_RESULTS, "check result", code="bad_check_result")
    refuse_when(
        reads_failed > reads_tested,
        "failed reads cannot exceed tested reads",
        code="bad_read_counts",
        error=ValidationError,
    )
    return create_child(
        conn,
        actor,
        "reader_check",
        "card_reader",
        reader_id,
        "card_reader_id",
        {
            "status": "fault" if result == "fail" else "working",
            "next_check_on": (checked_on + timedelta(days=CHECK_INTERVAL_DAYS)).isoformat(),
        },
        result=result,
        reads_tested=reads_tested,
        reads_failed=reads_failed,
        checked_on=checked_on.isoformat(),
    )


def readers_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Readers working and read failure rate in a period."""
    readers_period = checked_period(start, end)
    readers = grouped_rows(conn, "card_reader", "status")
    checks = grouped_rows(
        conn,
        "reader_check",
        "result",
        date_field="checked_on",
        period=readers_period,
        sums=("reads_tested", "reads_failed"),
    )
    tested = rows_sum(checks, "reads_tested")
    return {
        "period": readers_period,
        "reader_count": rows_total(readers),
        "working_permille": permille_of(
            rows_share(readers, "status", "working"), rows_total(readers)
        ),
        "check_count": rows_total(checks),
        "read_failure_permille": round_ratio(rows_sum(checks, "reads_failed") * 1000, tested)
        if tested
        else 0,
    }
