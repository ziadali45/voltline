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
    apply_many,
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
from voltline.specs_battery import CHEMISTRIES
from voltline.store import Record, transaction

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
        raise ValidationError("capacity must be positive", code="bad_capacity")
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
        apply_many(conn, "battery_health_test",
                   [int(row["id"]) for row in previous], actor,
                   status="superseded")
        test = insert(conn, "battery_health_test", actor,
                      battery_passport_id=passport_id, status="recorded",
                      tested_on=tested_on.isoformat(),
                      soh_permille=soh_permille,
                      cycle_count=cycle_count, tester=test_tester)
        apply(conn, "battery_passport", passport_id, actor,
              soh_permille=soh_permille, cycle_count=cycle_count)
        return test


def remove_battery(conn: sqlite3.Connection, passport_id: int, *, actor: str) -> Record:
    """Remove a battery from its vehicle for assessment."""
    return transition(conn, "battery_passport", passport_id, actor=actor,
                      allowed=("in_vehicle",), target="removed",
                      verb="remove", vehicle_id=None)


def repurpose_battery(conn: sqlite3.Connection, passport_id: int, *,
                      actor: str, destination: str, recipient: str,
                      assigned_on: date) -> Record:
    """Assign a removed battery to a destination its health allows."""
    if destination not in DESTINATION_FLOOR:
        raise ValidationError(f"unknown destination {destination!r}",
                              code="bad_destination")
    repurpose_recipient = require_text(recipient,
                                       "name who receives the battery",
                                       code="blank_recipient")
    with transaction(conn):
        passport = load(conn, "battery_passport", passport_id)
        require_status(passport, "battery_passport", ("removed",),
                       "repurpose")
        soh = as_int(passport, "soh_permille")
        if soh < DESTINATION_FLOOR[destination]:
            raise StateError(
                f"health {soh} permille is below the {destination} floor "
                f"{DESTINATION_FLOOR[destination]}",
                code="health_below_destination_floor")
        assignment = insert(conn, "battery_repurpose", actor,
                            battery_passport_id=passport_id,
                            status="assigned", destination=destination,
                            recipient=repurpose_recipient,
                            assigned_on=assigned_on.isoformat())
        apply(conn, "battery_passport", passport_id, actor,
              status="recycled" if destination == "recycling"
              else "repurposed")
        return assignment


def complete_repurpose(conn: sqlite3.Connection, repurpose_id: int, *,
                       actor: str, completed_on: date) -> Record:
    """Mark a repurposing assignment completed."""
    return transition(conn, "battery_repurpose", repurpose_id,
                      actor=actor, allowed=("assigned",),
                      target="completed", verb="complete",
                      completed_on=completed_on.isoformat())


def passport_summary(conn: sqlite3.Connection, passport_id: int) -> Record:
    """One passport: grade, usable capacity and test history."""
    passport = load(conn, "battery_passport", passport_id)
    tests = conn.execute(
        "SELECT status, soh_permille FROM battery_health_tests"
        " WHERE battery_passport_id = ?", (passport_id,)).fetchall()
    soh = as_int(passport, "soh_permille")
    return {"passport_id": passport_id, "serial": passport["serial"],
            "chemistry": passport["chemistry"],
            "status": passport["status"], "soh_permille": soh,
            "grade": health_grade(soh),
            "capacity_mwh": as_int(passport, "capacity_mwh"),
            "usable_mwh": as_int(passport, "capacity_mwh") * soh // 1000,
            "cycle_count": as_int(passport, "cycle_count"),
            "tests": len(tests)}


def fleet_health(conn: sqlite3.Connection) -> Record:
    """All passports by status, chemistry and grade."""
    passports = conn.execute(
        "SELECT status, chemistry, COUNT(*) AS n,"
        " SUM(soh_permille) AS soh, SUM(capacity_mwh) AS capacity,"
        " SUM(CASE WHEN soh_permille >= 900 THEN 1 ELSE 0 END)"
        " AS grade_a,"
        " SUM(CASE WHEN soh_permille >= 800"
        " AND soh_permille < 900 THEN 1 ELSE 0 END) AS grade_b,"
        " SUM(CASE WHEN soh_permille >= 700"
        " AND soh_permille < 800 THEN 1 ELSE 0 END) AS grade_c,"
        " SUM(CASE WHEN soh_permille < 700 THEN 1 ELSE 0 END)"
        " AS grade_d FROM battery_passports"
        " GROUP BY status, chemistry").fetchall()
    total = sum(int(row["n"]) for row in passports)
    by_status: dict[str, int] = {}
    by_chemistry: dict[str, int] = {}
    for row in passports:
        by_status[row["status"]] = (
            by_status.get(row["status"], 0) + int(row["n"]))
        by_chemistry[row["chemistry"]] = (
            by_chemistry.get(row["chemistry"], 0) + int(row["n"]))
    grades = {grade: sum(int(row[f"grade_{grade.lower()}"])
                         for row in passports)
              for grade in ("A", "B", "C", "D")}
    return {"passports": total, "by_status": by_status,
            "by_chemistry": by_chemistry,
            "by_grade": {grade: count for grade, count
                         in grades.items() if count},
            "mean_soh_permille": (
                sum(int(row["soh"]) for row in passports) // total
                if total else None),
            "capacity_mwh": sum(int(row["capacity"])
                                for row in passports)}


def battery_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Health tests and repurposing assignments in a period."""
    battery_period = checked_period(start, end)
    tests = conn.execute(
        "SELECT COUNT(*) AS n," " SUM(CASE WHEN soh_permille < 800 THEN 1 ELSE 0 END)"
        " AS below FROM battery_health_tests"
        " WHERE tested_on >= ? AND tested_on <= ?",
        (start.isoformat(), end.isoformat())).fetchone()
    assignments = conn.execute(
        "SELECT destination, COUNT(*) AS n FROM battery_repurposes"
        " WHERE assigned_on >= ? AND assigned_on <= ?"
        " GROUP BY destination",
        (start.isoformat(), end.isoformat())).fetchall()
    test_count = int(tests["n"])
    below_vehicle = int(tests["below"] or 0)
    return {"period": battery_period, "tests": test_count,
            "below_vehicle_grade": below_vehicle,
            "below_vehicle_permille": permille_of(below_vehicle,
                                                  test_count)
            if test_count else None,
            "assignments": sum(int(row["n"]) for row in assignments),
            "by_destination": {row["destination"]: int(row["n"])
                               for row in assignments}}
