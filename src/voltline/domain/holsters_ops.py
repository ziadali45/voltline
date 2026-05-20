"""Holster operations: connector holsters and repairs."""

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
    require_status,
)
from voltline.errors import ValidationError
from voltline.specs_holsters import HOLSTER_KINDS, REPAIR_KINDS
from voltline.store import Record, transaction


def register_holster(conn: sqlite3.Connection, *, actor: str,
                     charge_point_id: int, kind: str,
                     installed_on: date) -> Record:
    """Register a connector holster."""
    if kind not in HOLSTER_KINDS:
        raise ValidationError(f"unknown holster kind {kind!r}",
                              code="bad_holster_kind")
    with transaction(conn):
        point = load(conn, "charge_point", charge_point_id)
        return insert(conn, "connector_holster", actor,
                      charge_point_id=as_int(point, "id"),
                      kind=kind, status="sound",
                      installed_on=installed_on.isoformat())


def report_broken(conn: sqlite3.Connection, holster_id: int, *,
                  actor: str) -> Record:
    """Mark a holster broken."""
    with transaction(conn):
        holster = load(conn, "connector_holster", holster_id)
        require_status(holster, "connector_holster",
                       ("sound",), "report broken")
        return apply(conn, "connector_holster", holster_id,
                     actor, status="broken")


def repair_holster(conn: sqlite3.Connection, holster_id: int, *,
                   actor: str, kind: str, repaired_on: date,
                   cost_cents: int) -> Record:
    """Repair a connector holster."""
    if kind not in REPAIR_KINDS:
        raise ValidationError(f"unknown repair kind {kind!r}",
                              code="bad_repair_kind")
    with transaction(conn):
        load(conn, "connector_holster", holster_id)
        repair = insert(conn, "holster_repair", actor,
                        connector_holster_id=holster_id,
                        kind=kind,
                        repaired_on=repaired_on.isoformat(),
                        cost_cents=cost_cents)
        apply(conn, "connector_holster", holster_id, actor,
              status="sound")
        return repair


def holsters_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Holsters sound and repair cost in a period."""
    holsters_period = checked_period(start, end)
    holsters = conn.execute(
        "SELECT status, COUNT(*) AS n FROM connector_holsters"
        " GROUP BY status").fetchall()
    repairs = conn.execute(
        "SELECT kind, COUNT(*) AS n, SUM(cost_cents) AS cost"
        " FROM holster_repairs WHERE repaired_on >= ?"
        " AND repaired_on <= ? GROUP BY kind",
        (holsters_period[0], holsters_period[1])).fetchall()
    total = sum(int(row["n"]) for row in holsters)
    return {"period": holsters_period, "holster_count": total,
            "sound_permille": permille_of(
                sum(int(row["n"]) for row in holsters
                    if row["status"] == "sound"), total),
            "repair_count": sum(int(row["n"]) for row in repairs),
            "repair_cost_cents": sum(int(row["cost"])
                                     for row in repairs)}
