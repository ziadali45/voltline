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
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.queries import grouped_rows
from voltline.specs_bollards import BOLLARD_KINDS, STRIKE_SEVERITIES
from voltline.store import Record, transaction

STRIKE_COSTS = {"scuff": 2_500, "bent": 18_000, "destroyed": 45_000}


def register_bollard(conn: sqlite3.Connection, *, actor: str,
                     site_id: int, location: str, kind: str,
                     installed_on: date) -> Record:
    """Register a protective bollard."""
    require_choice(kind, BOLLARD_KINDS, "bollard kind", code="bad_bollard_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "bollard", actor,
                      site_id=as_int(site, "id"), location=require_text(
                          location, "a bollard names its location",
                          code="blank_bollard_location"),
                      kind=kind, status="sound", installed_on=installed_on.isoformat())


def record_strike(conn: sqlite3.Connection, bollard_id: int, *,
                  actor: str, severity: str,
                  struck_on: date) -> Record:
    """Record a vehicle strike on a bollard."""
    require_choice(severity, STRIKE_SEVERITIES, "severity", code="bad_severity")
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
    bollards = grouped_rows(conn, "bollard", "status")
    strikes = grouped_rows(
        conn, "bollard_strike", "severity",
        date_field="struck_on", period=bollards_period,
        sums=("repair_cost_cents",))
    total = rows_total(bollards)
    return {"period": bollards_period, "bollard_count": total,
            "sound_permille": permille_of(
                rows_share(bollards, "status", "sound"), total),
            "strike_count": rows_total(strikes),
            "repair_cost_cents": rows_sum(strikes,
                                          "repair_cost_cents")}
