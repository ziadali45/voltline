"""Bollard operations: bollards and vehicle strikes."""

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
from voltline.specs_bollards import BOLLARD_KINDS, STRIKE_SEVERITIES
from voltline.store import Record, transaction

STRIKE_COSTS = {"scuff": 2_500, "bent": 18_000, "destroyed": 45_000}


def register_bollard(conn: sqlite3.Connection, *, actor: str,
                     site_id: int, location: str, kind: str,
                     installed_on: date) -> Record:
    """Register a protective bollard."""
    if kind not in BOLLARD_KINDS:
        raise ValidationError(f"unknown bollard kind {kind!r}",
                              code="bad_bollard_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "bollard", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "a bollard names its location",
                          code="blank_bollard_location"),
                      kind=kind, status="sound",
                      installed_on=installed_on.isoformat())


def record_strike(conn: sqlite3.Connection, bollard_id: int, *,
                  actor: str, severity: str,
                  struck_on: date) -> Record:
    """Record a vehicle strike on a bollard."""
    if severity not in STRIKE_SEVERITIES:
        raise ValidationError(f"unknown severity {severity!r}",
                              code="bad_severity")
    with transaction(conn):
        load(conn, "bollard", bollard_id)
        strike = insert(conn, "bollard_strike", actor,
                        bollard_id=bollard_id, severity=severity,
                        struck_on=struck_on.isoformat(),
                        repair_cost_cents=STRIKE_COSTS[severity])
        if severity != "scuff":
            apply(conn, "bollard", bollard_id, actor,
                  status="damaged")
        return strike


def bollards_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Bollards sound, strikes and cost in a period."""
    bollards_period = checked_period(start, end)
    bollards = conn.execute(
        "SELECT status, COUNT(*) AS n FROM bollards"
        " GROUP BY status").fetchall()
    strikes = conn.execute(
        "SELECT severity, COUNT(*) AS n,"
        " SUM(repair_cost_cents) AS cost FROM bollard_strikes"
        " WHERE struck_on >= ? AND struck_on <= ?"
        " GROUP BY severity",
        (bollards_period[0], bollards_period[1])).fetchall()
    total = sum(int(row["n"]) for row in bollards)
    return {"period": bollards_period, "bollard_count": total,
            "sound_permille": permille_of(
                sum(int(row["n"]) for row in bollards
                    if row["status"] == "sound"), total),
            "strike_count": sum(int(row["n"]) for row in strikes),
            "repair_cost_cents": sum(int(row["cost"])
                                     for row in strikes)}
