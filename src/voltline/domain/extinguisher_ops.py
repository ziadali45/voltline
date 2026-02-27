"""Extinguisher operations: units and annual services."""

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
from voltline.specs_extinguisher import AGENT_KINDS, SERVICE_RESULTS
from voltline.store import Record, transaction

SERVICE_INTERVAL_DAYS = 365


def register_extinguisher(conn: sqlite3.Connection, *,
                          actor: str, site_id: int,
                          location: str, agent: str,
                          size_kg: int,
                          next_service_on: date) -> Record:
    """Register a fire extinguisher."""
    if agent not in AGENT_KINDS:
        raise ValidationError(f"unknown agent {agent!r}",
                              code="bad_agent")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "extinguisher", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location,
                          "an extinguisher names its location",
                          code="blank_extinguisher_location"),
                      agent=agent, status="ready",
                      size_kg=size_kg,
                      next_service_on=next_service_on.isoformat())


def service_extinguisher(conn: sqlite3.Connection,
                         extinguisher_id: int, *, actor: str,
                         result: str, engineer: str,
                         serviced_on: date) -> Record:
    """Service an extinguisher."""
    if result not in SERVICE_RESULTS:
        raise ValidationError(f"unknown service result {result!r}",
                              code="bad_service_result")
    with transaction(conn):
        load(conn, "extinguisher", extinguisher_id)
        service = insert(conn, "extinguisher_service", actor,
                         extinguisher_id=extinguisher_id,
                         result=result,
                         engineer=require_text(
                             engineer,
                             "a service names its engineer",
                             code="blank_engineer"),
                         serviced_on=serviced_on.isoformat())
        apply(conn, "extinguisher", extinguisher_id, actor,
              status="condemned" if result == "condemned"
              else "ready",
              next_service_on=(serviced_on + timedelta(
                  days=SERVICE_INTERVAL_DAYS)).isoformat())
        return service


def extinguisher_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Units ready and services in a period."""
    extinguisher_period = checked_period(start, end)
    units = conn.execute(
        "SELECT status, COUNT(*) AS n FROM extinguishers"
        " GROUP BY status").fetchall()
    services = conn.execute(
        "SELECT result, COUNT(*) AS n"
        " FROM extinguisher_services"
        " WHERE serviced_on >= ? AND serviced_on <= ?"
        " GROUP BY result",
        (extinguisher_period[0],
         extinguisher_period[1])).fetchall()
    total = sum(int(row["n"]) for row in units)
    return {"period": extinguisher_period, "unit_count": total,
            "ready_permille": permille_of(
                sum(int(row["n"]) for row in units
                    if row["status"] == "ready"), total),
            "service_count": sum(int(row["n"])
                                 for row in services)}
