"""Environment operations: readings, water, biodiversity."""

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
from voltline.specs_environment import ACTION_KINDS, READING_KINDS
from voltline.store import Record, transaction

READING_LIMITS = {"noise_db": 85, "pm25": 25, "no2": 40,
                  "co2_ppm": 1_000}


def record_reading(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, kind: str, value: int,
                   read_on: date) -> Record:
    """Record an environmental reading."""
    if kind not in READING_KINDS:
        raise ValidationError(f"unknown reading kind {kind!r}",
                              code="bad_reading_kind")
    if value < 0:
        raise ValidationError("reading must not be negative",
                              code="bad_reading_value")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "env_reading", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      value=value, read_on=read_on.isoformat())


def record_water(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, litres: int,
                 period_end: date) -> Record:
    """Record monthly water usage for a site."""
    if litres < 0:
        raise ValidationError("water litres must not be negative",
                              code="bad_water_litres")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "water_usage", actor,
                      site_id=as_int(site, "id"), litres=litres,
                      period_end=period_end.isoformat())


def plan_action(conn: sqlite3.Connection, *, actor: str,
                site_id: int, kind: str, quantity: int,
                planned_on: date) -> Record:
    """Plan a biodiversity action."""
    if kind not in ACTION_KINDS:
        raise ValidationError(f"unknown action kind {kind!r}",
                              code="bad_action_kind")
    if quantity < 1:
        raise ValidationError("action quantity must be positive",
                              code="bad_action_quantity")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "biodiversity_action", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      status="planned", quantity=quantity,
                      planned_on=planned_on.isoformat())


def complete_action(conn: sqlite3.Connection, action_id: int, *,
                    actor: str, done_on: date) -> Record:
    """Mark a biodiversity action done."""
    with transaction(conn):
        action = load(conn, "biodiversity_action", action_id)
        require_status(action, "biodiversity_action",
                       ("planned",), "complete")
        return apply(conn, "biodiversity_action", action_id, actor,
                     status="done", done_on=done_on.isoformat())


def environment_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Readings, exceedances, water and actions in a period."""
    env_period = checked_period(start, end)
    readings = conn.execute(
        "SELECT kind, COUNT(*) AS n, SUM(value) AS total,"
        " MAX(value) AS peak FROM env_readings"
        " WHERE read_on >= ? AND read_on <= ? GROUP BY kind",
        (env_period[0], env_period[1])).fetchall()
    water = conn.execute(
        "SELECT COALESCE(SUM(litres), 0) AS litres FROM water_usages"
        " WHERE period_end >= ? AND period_end <= ?",
        (env_period[0], env_period[1])).fetchone()
    actions = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(quantity) AS quantity"
        " FROM biodiversity_actions WHERE planned_on >= ?"
        " AND planned_on <= ? GROUP BY status",
        (env_period[0], env_period[1])).fetchall()
    exceedances = sum(int(row["n"]) for row in readings
                      if int(row["peak"]) > READING_LIMITS[row["kind"]])
    return {"period": env_period,
            "reading_count": sum(int(row["n"]) for row in readings),
            "kinds_over_limit": exceedances,
            "water_litres": int(water["litres"]),
            "action_count": sum(int(row["n"]) for row in actions),
            "actions_done_permille": permille_of(
                sum(int(row["n"]) for row in actions
                    if row["status"] in ("done", "verified")),
                sum(int(row["n"]) for row in actions))}
