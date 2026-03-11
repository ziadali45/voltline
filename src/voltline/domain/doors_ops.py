"""Door operations: automatic doors and services."""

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
from voltline.specs_doors import DOOR_KINDS, SERVICE_RESULTS
from voltline.store import Record, transaction

SERVICE_INTERVAL_DAYS = 182


def register_door(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, entrance: str, kind: str,
                  next_service_on: date) -> Record:
    """Register an automatic door."""
    if kind not in DOOR_KINDS:
        raise ValidationError(f"unknown door kind {kind!r}",
                              code="bad_door_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "automatic_door", actor,
                      site_id=as_int(site, "id"),
                      entrance=require_text(
                          entrance, "a door names its entrance",
                          code="blank_entrance"),
                      kind=kind, status="working",
                      next_service_on=next_service_on.isoformat())


def service_door(conn: sqlite3.Connection, door_id: int, *,
                 actor: str, result: str, engineer: str,
                 serviced_on: date) -> Record:
    """Service a door; failures stay faulted."""
    if result not in SERVICE_RESULTS:
        raise ValidationError(f"unknown service result {result!r}",
                              code="bad_service_result")
    with transaction(conn):
        load(conn, "automatic_door", door_id)
        service = insert(conn, "door_service", actor,
                         automatic_door_id=door_id,
                         result=result,
                         engineer=require_text(
                             engineer,
                             "a service names its engineer",
                             code="blank_engineer"),
                         serviced_on=serviced_on.isoformat())
        apply(conn, "automatic_door", door_id, actor,
              status="fault" if result == "failed" else "working",
              next_service_on=(serviced_on + timedelta(
                  days=SERVICE_INTERVAL_DAYS)).isoformat())
        return service


def doors_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Doors working and services in a period."""
    doors_period = checked_period(start, end)
    doors = conn.execute(
        "SELECT status, COUNT(*) AS n FROM automatic_doors"
        " GROUP BY status").fetchall()
    services = conn.execute(
        "SELECT result, COUNT(*) AS n FROM door_services"
        " WHERE serviced_on >= ? AND serviced_on <= ?"
        " GROUP BY result",
        (doors_period[0], doors_period[1])).fetchall()
    total = sum(int(row["n"]) for row in doors)
    return {"period": doors_period, "door_count": total,
            "working_permille": permille_of(
                sum(int(row["n"]) for row in doors
                    if row["status"] == "working"), total),
            "service_count": sum(int(row["n"])
                                 for row in services)}
