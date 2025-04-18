"""Battery passport operations: health tests and second life.

A health test supersedes the previous one and updates the
passport's state of health in the same transaction, so the
grade shown anywhere is always the latest measurement.
Repurposing checks the destination against that grade.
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
    transition,
)
from voltline.errors import ValidationError
from voltline.store import Record, transaction

CHEMISTRIES = ("nmc", "lfp", "nca", "lto")
DESTINATION_FLOOR = {"stationary_storage": 600, "second_vehicle": 800,
                     "recycling": 0}


def health_grade(soh_permille: int) -> str:
    """Letter grade for a state of health in permille."""
    if soh_permille >= 900:
        return "A"
    if soh_permille >= 800:
        return "B"
    if soh_permille >= 700:
        return "C"
    return "D"


def register_passport(conn: sqlite3.Connection, *, actor: str,
                      serial: str, chemistry: str, capacity_mwh: int,
                      manufactured_on: date,
                      vehicle_id: int | None = None) -> Record:
    """Register a battery passport at manufacture health."""
    if chemistry not in CHEMISTRIES:
        raise ValidationError(f"unknown chemistry {chemistry!r}",
                              code="bad_chemistry")
    if capacity_mwh < 1:
        raise ValidationError("capacity must be positive",
                              code="bad_capacity")
    battery_serial = require_text(serial, "a battery carries its serial",
                                  code="blank_battery_serial")
    with transaction(conn):
        passport_vehicle_id = None
        if vehicle_id is not None:
            passport_vehicle = load(conn, "vehicle", vehicle_id)
            passport_vehicle_id = as_int(passport_vehicle, "id")
        return insert(conn, "battery_passport", actor,
                      vehicle_id=passport_vehicle_id,
                      status="in_vehicle", serial=battery_serial,
                      chemistry=chemistry, capacity_mwh=capacity_mwh,
                      manufactured_on=manufactured_on.isoformat(),
                      soh_permille=1000, cycle_count=0)


def record_health_test(conn: sqlite3.Connection, passport_id: int, *,
                       actor: str, tested_on: date, soh_permille: int,
                       cycle_count: int, tester: str) -> Record:
    """Record a health test, superseding the previous measurement."""
    if not 0 <= soh_permille <= 1000:
        raise ValidationError("soh_permille must be 0..1000",
                              code="bad_soh")
    if cycle_count < 0:
        raise ValidationError("cycle count must not be negative",
                              code="bad_cycle_count")
    test_tester = require_text(tester, "a test names its tester",
                               code="blank_tester")
    with transaction(conn):
        passport = load(conn, "battery_passport", passport_id)
        require_status(passport, "battery_passport",
                       ("in_vehicle", "removed"), "test")
        if cycle_count < as_int(passport, "cycle_count"):
            raise ValidationError("cycle count cannot go backwards",
                                  code="cycles_regressed")
        previous = conn.execute(
            "SELECT id FROM battery_health_tests"
            " WHERE battery_passport_id = ? AND status = 'recorded'"
            " ORDER BY id", (passport_id,)).fetchall()
        for row in previous:
            apply(conn, "battery_health_test", int(row["id"]), actor,
                  status="superseded")
        test = insert(conn, "battery_health_test", actor,
                      battery_passport_id=passport_id, status="recorded",
                      tested_on=tested_on.isoformat(),
                      soh_permille=soh_permille,
                      cycle_count=cycle_count, tester=test_tester)
        apply(conn, "battery_passport", passport_id, actor,
              soh_permille=soh_permille, cycle_count=cycle_count)
        return test


def remove_battery(conn: sqlite3.Connection, passport_id: int, *,
                   actor: str) -> Record:
    """Remove a battery from its vehicle for assessment."""
    return transition(conn, "battery_passport", passport_id, actor=actor,
                      allowed=("in_vehicle",), target="removed",
                      verb="remove", vehicle_id=None)

