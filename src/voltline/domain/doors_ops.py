"""Door operations: automatic doors and services."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_doors import DOOR_KINDS, SERVICE_RESULTS
from voltline.store import Record

SERVICE_INTERVAL_DAYS = 182


def register_door(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    entrance: str,
    kind: str,
    next_service_on: date,
) -> Record:
    """Register an automatic door."""
    require_choice(kind, DOOR_KINDS, "door kind", code="bad_door_kind")
    return create_child(
        conn,
        actor,
        "automatic_door",
        "site",
        site_id,
        "site_id",
        entrance=require_text(entrance, "a door names its entrance", code="blank_entrance"),
        kind=kind,
        status="working",
        next_service_on=next_service_on.isoformat(),
    )


def service_door(
    conn: sqlite3.Connection,
    door_id: int,
    *,
    actor: str,
    result: str,
    engineer: str,
    serviced_on: date,
) -> Record:
    """Service a door; failures stay faulted."""
    require_choice(result, SERVICE_RESULTS, "service result", code="bad_service_result")
    return create_child(
        conn,
        actor,
        "door_service",
        "automatic_door",
        door_id,
        "automatic_door_id",
        {
            "status": "fault" if result == "failed" else "working",
            "next_service_on": (serviced_on + timedelta(days=SERVICE_INTERVAL_DAYS)).isoformat(),
        },
        result=result,
        serviced_on=serviced_on.isoformat(),
        engineer=require_text(engineer, "a service names its engineer", code="blank_engineer"),
    )


def doors_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Doors working and services in a period."""
    return family_report(
        conn,
        start,
        end,
        "automatic_door",
        "door_service",
        child_group="result",
        child_date="serviced_on",
        count_key="door_count",
        good_status="working",
        permille_key="working_permille",
        child_count_key="service_count",
    )


def doors_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Doors trend against the previous equal period.

    The doors metrics for ``start``..``end`` beside the equal
    window before it, one delta per doors metric.
    """
    return period_trend(conn, start, end, doors_report)
