"""Environment operations: readings, water, biodiversity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    permille_of,
    require_choice,
    rows_share,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    move_record,
    period_trend,
    refuse_invalid,
)
from voltline.queries import grouped_rows
from voltline.specs_environment import ACTION_KINDS, READING_KINDS
from voltline.store import Record

READING_LIMITS = {"noise_db": 85, "pm25": 25, "no2": 40, "co2_ppm": 1_000}


def record_reading(
    conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, value: int, read_on: date
) -> Record:
    """Record an environmental reading."""
    require_choice(kind, READING_KINDS, "reading kind", code="bad_reading_kind")
    refuse_invalid(value < 0, "reading must not be negative", code="bad_reading_value")
    return create_child(
        conn,
        actor,
        "env_reading",
        "site",
        site_id,
        "site_id",
        kind=kind,
        value=value,
        read_on=read_on.isoformat(),
    )


def record_water(
    conn: sqlite3.Connection, *, actor: str, site_id: int, litres: int, period_end: date
) -> Record:
    """Record monthly water usage for a site."""
    refuse_invalid(litres < 0, "water litres must not be negative", code="bad_water_litres")
    return create_child(
        conn,
        actor,
        "water_usage",
        "site",
        site_id,
        "site_id",
        litres=litres,
        period_end=period_end.isoformat(),
    )


def plan_action(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    kind: str,
    quantity: int,
    planned_on: date,
) -> Record:
    """Plan a biodiversity action."""
    require_choice(kind, ACTION_KINDS, "action kind", code="bad_action_kind")
    refuse_invalid(quantity < 1, "action quantity must be positive", code="bad_action_quantity")
    return create_child(
        conn,
        actor,
        "biodiversity_action",
        "site",
        site_id,
        "site_id",
        kind=kind,
        status="planned",
        quantity=quantity,
        planned_on=planned_on.isoformat(),
    )


def complete_action(
    conn: sqlite3.Connection, action_id: int, *, actor: str, done_on: date
) -> Record:
    """Mark a biodiversity action done."""
    return move_record(
        conn,
        "biodiversity_action",
        action_id,
        actor,
        ("planned",),
        "done",
        verb="complete",
        done_on=done_on.isoformat(),
    )


def environment_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Readings, exceedances, water and actions in a period."""
    period = checked_period(start, end)
    readings = conn.execute(
        "SELECT kind, COUNT(*) AS n, MAX(value) AS peak FROM env_readings"
        " WHERE read_on >= ? AND read_on <= ? GROUP BY kind",
        (period[0], period[1]),
    ).fetchall()
    water = conn.execute(
        "SELECT COALESCE(SUM(litres), 0) AS litres FROM water_usages"
        " WHERE period_end >= ? AND period_end <= ?",
        (period[0], period[1]),
    ).fetchone()
    actions = grouped_rows(
        conn,
        "biodiversity_action",
        "status",
        date_field="planned_on",
        period=period,
        sums=("quantity",),
    )
    exceedances = sum(
        int(row["n"]) for row in readings if int(row["peak"]) > READING_LIMITS[row["kind"]]
    )
    action_total = rows_total(actions)
    done = rows_share(actions, "status", "done") + rows_share(actions, "status", "verified")
    return {
        "period": period,
        "reading_count": rows_total(readings),
        "kinds_over_limit": exceedances,
        "water_litres": int(water["litres"]),
        "action_count": action_total,
        "actions_done_permille": permille_of(done, action_total),
    }


def environment_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Environment trend against the previous equal period.

    The environment metrics for ``start``..``end`` beside the equal
    window before it, one delta per environment metric.
    """
    return period_trend(conn, start, end, environment_report)
