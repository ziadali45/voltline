"""Cable operations: charging cables and inspections."""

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
from voltline.specs_cables import CONNECTOR_KINDS, INSPECTION_RESULTS
from voltline.store import Record, transaction

INSPECTION_INTERVAL_DAYS = 182
REPLACEMENT_COSTS = {"ccs": 85_000, "chademo": 72_000,
                     "type2": 34_000, "type1": 28_000}


def register_cable(conn: sqlite3.Connection, *, actor: str,
                   charge_point_id: int, connector: str,
                   length_m: int, installed_on: date,
                   next_inspection_on: date) -> Record:
    """Register a tethered charging cable."""
    if connector not in CONNECTOR_KINDS:
        raise ValidationError(f"unknown connector {connector!r}",
                              code="bad_connector")
    with transaction(conn):
        point = load(conn, "charge_point", charge_point_id)
        return insert(conn, "charging_cable", actor,
                      charge_point_id=as_int(point, "id"),
                      connector=connector,
                      status="in_service", length_m=length_m,
                      installed_on=installed_on.isoformat(),
                      next_inspection_on=(
                          next_inspection_on.isoformat()))


def inspect_cable(conn: sqlite3.Connection, cable_id: int, *,
                  actor: str, result: str, inspector: str,
                  inspected_on: date) -> Record:
    """Inspect a cable; failures are costed for replacement."""
    if result not in INSPECTION_RESULTS:
        raise ValidationError(f"unknown result {result!r}",
                              code="bad_inspection_result")
    with transaction(conn):
        cable = load(conn, "charging_cable", cable_id)
        inspection = insert(
            conn, "cable_inspection", actor,
            charging_cable_id=cable_id, result=result,
            inspector=require_text(
                inspector, "an inspection names its inspector",
                code="blank_inspector"),
            inspected_on=inspected_on.isoformat(),
            replacement_cost_cents=(
                REPLACEMENT_COSTS[str(cable["connector"])]
                if result == "fail" else 0))
        apply(conn, "charging_cable", cable_id, actor,
              status="damaged" if result == "fail"
              else "in_service",
              next_inspection_on=(inspected_on + timedelta(
                  days=INSPECTION_INTERVAL_DAYS)).isoformat())
        return inspection


def cables_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cables in service and inspections in a period."""
    cables_period = checked_period(start, end)
    cables = conn.execute(
        "SELECT status, COUNT(*) AS n FROM charging_cables"
        " GROUP BY status").fetchall()
    inspections = conn.execute(
        "SELECT result, COUNT(*) AS n,"
        " SUM(replacement_cost_cents) AS cost"
        " FROM cable_inspections WHERE inspected_on >= ?"
        " AND inspected_on <= ? GROUP BY result",
        (cables_period[0], cables_period[1])).fetchall()
    total = sum(int(row["n"]) for row in cables)
    return {"period": cables_period, "cable_count": total,
            "in_service_permille": permille_of(
                sum(int(row["n"]) for row in cables
                    if row["status"] == "in_service"), total),
            "inspection_count": sum(int(row["n"])
                                    for row in inspections),
            "replacement_cost_cents": sum(
                int(row["cost"]) for row in inspections)}
