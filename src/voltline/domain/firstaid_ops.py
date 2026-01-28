"""First aid operations: devices, checks, expiry."""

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
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_firstaid import CHECK_RESULTS, DEVICE_KINDS
from voltline.store import Record, transaction


def register_device(conn: sqlite3.Connection, *, actor: str,
                    site_id: int, kind: str, location: str,
                    pads_expire_on: date | None) -> Record:
    """Register a first aid device."""
    if kind not in DEVICE_KINDS:
        raise ValidationError(f"unknown device kind {kind!r}",
                              code="bad_device_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "firstaid_device", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      location=require_text(
                          location, "a device names its location",
                          code="blank_device_location"),
                      status="ready",
                      pads_expire_on=(pads_expire_on.isoformat()
                                      if pads_expire_on else None))


def check_device(conn: sqlite3.Connection, device_id: int, *,
                 actor: str, result: str, checker: str,
                 checked_on: date) -> Record:
    """Check a device and update its readiness."""
    if result not in CHECK_RESULTS:
        raise ValidationError(f"unknown check result {result!r}",
                              code="bad_check_result")
    with transaction(conn):
        load(conn, "firstaid_device", device_id)
        check = insert(conn, "firstaid_check", actor,
                       firstaid_device_id=device_id,
                       result=result,
                       checker=require_text(
                           checker, "a check names its checker",
                           code="blank_checker"),
                       checked_on=checked_on.isoformat())
        apply(conn, "firstaid_device", device_id, actor,
              status="ready" if result != "fault"
              else "needs_attention",
              last_checked_on=checked_on.isoformat())
        return check


def firstaid_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Devices ready and checks in a period."""
    firstaid_period = checked_period(start, end)
    devices = conn.execute(
        "SELECT status, COUNT(*) AS n FROM firstaid_devices"
        " GROUP BY status").fetchall()
    checks = conn.execute(
        "SELECT result, COUNT(*) AS n FROM firstaid_checks"
        " WHERE checked_on >= ? AND checked_on <= ?"
        " GROUP BY result",
        (firstaid_period[0], firstaid_period[1])).fetchall()
    total = sum(int(row["n"]) for row in devices)
    return {"period": firstaid_period, "device_count": total,
            "ready_permille": permille_of(
                sum(int(row["n"]) for row in devices
                    if row["status"] == "ready"), total),
            "check_count": sum(int(row["n"]) for row in checks)}
