"""Driver check operations: recording, expiry, compliance."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply_many,
    checked_period,
    horizon_after,
    insert,
    permille_of,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_drivercheck import CHECK_KINDS, CHECK_RESULTS
from voltline.store import Record, transaction

VALIDITY_DAYS = {"licence": 1_825, "medical": 1_095,
                 "eyesight": 730, "cpc": 1_825}
MAX_POINTS = 12


def record_check(conn: sqlite3.Connection, *, actor: str,
                 driver_name: str, kind: str, result: str,
                 checked_on: date, points: int = 0) -> Record:
    """Record a driver check, superseding the previous one."""
    if kind not in CHECK_KINDS:
        raise ValidationError(f"unknown check kind {kind!r}",
                              code="bad_check_kind")
    if result not in CHECK_RESULTS:
        raise ValidationError(f"unknown check result {result!r}",
                              code="bad_check_result")
    if points > MAX_POINTS:
        raise ValidationError("points exceed the licence maximum",
                              code="bad_driver_points")
    named_driver = require_text(driver_name,
                                "a check names its driver",
                                code="blank_driver_name")
    with transaction(conn):
        previous = conn.execute(
            "SELECT id FROM driver_checks WHERE driver_name = ?"
            " AND kind = ? AND status = 'valid'",
            (named_driver, kind)).fetchall()
        if previous:
            apply_many(conn, "driver_check",
                       [int(row["id"]) for row in previous], actor,
                       status="superseded")
        expires = checked_on + timedelta(days=VALIDITY_DAYS[kind])
        return insert(conn, "driver_check", actor,
                      driver_name=named_driver, kind=kind,
                      result=result, status="valid",
                      checked_on=checked_on.isoformat(),
                      expires_on=expires.isoformat(),
                      points=points)


def expiring_checks(conn: sqlite3.Connection, today: date,
                    within_days: int = 60) -> Record:
    """Valid checks expiring within the horizon."""
    horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT driver_name, kind, expires_on FROM driver_checks"
        " WHERE status = 'valid' AND expires_on >= ?"
        " AND expires_on <= ? ORDER BY expires_on",
        (today.isoformat(), horizon.isoformat())).fetchall()
    return {"today": today.isoformat(),
            "within_days": within_days,
            "expiring": [dict(row) for row in rows]}


def drivercheck_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Checks recorded and pass rate in a period."""
    check_period = checked_period(start, end)
    checks = conn.execute(
        "SELECT kind, result, COUNT(*) AS n FROM driver_checks"
        " WHERE checked_on >= ? AND checked_on <= ?"
        " GROUP BY kind, result",
        (check_period[0], check_period[1])).fetchall()
    total = sum(int(row["n"]) for row in checks)
    passed = sum(int(row["n"]) for row in checks
                 if row["result"] != "fail")
    return {"period": check_period, "check_count": total,
            "pass_permille": permille_of(passed, total)}
