"""Plant operations: indoor plants and visits."""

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
from voltline.specs_plants import PLANT_KINDS, VISIT_RESULTS
from voltline.store import Record, transaction

REPLACEMENT_CHARGE_CENTS = 4_500


def register_plant(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, location: str, kind: str,
                   installed_on: date) -> Record:
    """Register an indoor plant."""
    if kind not in PLANT_KINDS:
        raise ValidationError(f"unknown plant kind {kind!r}",
                              code="bad_plant_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "indoor_plant", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "a plant names its location",
                          code="blank_plant_location"),
                      kind=kind, status="healthy",
                      installed_on=installed_on.isoformat())


def visit_plant(conn: sqlite3.Connection, plant_id: int, *,
                actor: str, result: str,
                visited_on: date) -> Record:
    """Maintain a plant; replacements are charged."""
    if result not in VISIT_RESULTS:
        raise ValidationError(f"unknown visit result {result!r}",
                              code="bad_visit_result")
    with transaction(conn):
        load(conn, "indoor_plant", plant_id)
        visit = insert(conn, "plant_visit", actor,
                       indoor_plant_id=plant_id, result=result,
                       visited_on=visited_on.isoformat(),
                       charge_cents=(REPLACEMENT_CHARGE_CENTS
                                     if result == "replaced"
                                     else 0))
        apply(conn, "indoor_plant", plant_id, actor,
              status="healthy")
        return visit


def plants_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Plants healthy, visits and charges in a period."""
    plants_period = checked_period(start, end)
    plants = conn.execute(
        "SELECT status, COUNT(*) AS n FROM indoor_plants"
        " GROUP BY status").fetchall()
    visits = conn.execute(
        "SELECT result, COUNT(*) AS n, SUM(charge_cents) AS charge"
        " FROM plant_visits WHERE visited_on >= ?"
        " AND visited_on <= ? GROUP BY result",
        (plants_period[0], plants_period[1])).fetchall()
    total = sum(int(row["n"]) for row in plants)
    return {"period": plants_period, "plant_count": total,
            "healthy_permille": permille_of(
                sum(int(row["n"]) for row in plants
                    if row["status"] == "healthy"), total),
            "visit_count": sum(int(row["n"]) for row in visits),
            "charge_cents": sum(int(row["charge"])
                                for row in visits)}
