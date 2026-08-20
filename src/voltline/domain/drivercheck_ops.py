"""Driver check operations: recording, expiry, compliance."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply_many,
    checked_period,
    horizon_after,
    horizon_window,
    insert,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_total,
)
from voltline.domain.family import period_trend, refuse_invalid
from voltline.queries import child_rows, grouped_rows
from voltline.specs_drivercheck import CHECK_KINDS, CHECK_RESULTS
from voltline.store import Record, transaction

VALIDITY_DAYS = {"licence": 1_825, "medical": 1_095, "eyesight": 730, "cpc": 1_825}
MAX_POINTS = 12


def record_check(
    conn: sqlite3.Connection,
    *,
    actor: str,
    driver_name: str,
    kind: str,
    result: str,
    checked_on: date,
    points: int = 0,
) -> Record:
    """Record a driver check, superseding the previous one."""
    require_choice(kind, CHECK_KINDS, "check kind", code="bad_check_kind")
    require_choice(result, CHECK_RESULTS, "check result", code="bad_check_result")
    refuse_invalid(
        points > MAX_POINTS, "points exceed the licence maximum", code="bad_driver_points"
    )
    named_driver = require_text(driver_name, "a check names its driver", code="blank_driver_name")
    with transaction(conn):
        previous = child_rows(
            conn, "driver_check", {"driver_name": named_driver, "kind": kind, "status": "valid"}
        )
        if previous:
            apply_many(
                conn,
                "driver_check",
                [int(row["id"]) for row in previous],
                actor,
                status="superseded",
            )
        expires = checked_on + timedelta(days=VALIDITY_DAYS[kind])
        return insert(
            conn,
            "driver_check",
            actor,
            driver_name=named_driver,
            kind=kind,
            result=result,
            status="valid",
            checked_on=checked_on.isoformat(),
            expires_on=expires.isoformat(),
            points=points,
        )


def expiring_checks(conn: sqlite3.Connection, today: date, within_days: int = 60) -> Record:
    """Valid checks expiring within the horizon."""
    horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT driver_name, kind, expires_on FROM driver_checks WHERE status = 'valid'"
        " AND expires_on >= ? AND expires_on <= ? ORDER BY expires_on",
        (today.isoformat(), horizon.isoformat()),
    ).fetchall()
    return {**horizon_window(today, within_days), "expiring": [dict(row) for row in rows]}


def drivercheck_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Checks recorded and pass rate in a period."""
    check_period = checked_period(start, end)
    checks = grouped_rows(
        conn, "driver_check", "result", date_field="checked_on", period=check_period
    )
    total = rows_total(checks)
    passed = total - rows_share(checks, "result", "fail")
    return {
        "period": check_period,
        "check_count": total,
        "pass_permille": permille_of(passed, total),
    }


def drivercheck_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Drivercheck trend against the previous equal period.

    The drivercheck metrics for ``start``..``end`` beside the equal
    window before it, one delta per drivercheck metric.
    """
    return period_trend(conn, start, end, drivercheck_report)
