"""Extinguisher operations: units and annual services."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_extinguisher import AGENT_KINDS, SERVICE_RESULTS
from voltline.store import Record

SERVICE_INTERVAL_DAYS = 365


def register_extinguisher(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    location: str,
    agent: str,
    size_kg: int,
    next_service_on: date,
) -> Record:
    """Register a fire extinguisher."""
    require_choice(agent, AGENT_KINDS, "agent", code="bad_agent")
    return create_child(
        conn,
        actor,
        "extinguisher",
        "site",
        site_id,
        "site_id",
        location=require_text(
            location, "an extinguisher names its location", code="blank_extinguisher_location"
        ),
        agent=agent,
        status="ready",
        size_kg=size_kg,
        next_service_on=next_service_on.isoformat(),
    )


def service_extinguisher(
    conn: sqlite3.Connection,
    extinguisher_id: int,
    *,
    actor: str,
    result: str,
    engineer: str,
    serviced_on: date,
) -> Record:
    """Service an extinguisher."""
    require_choice(result, SERVICE_RESULTS, "service result", code="bad_service_result")
    return create_child(
        conn,
        actor,
        "extinguisher_service",
        "extinguisher",
        extinguisher_id,
        "extinguisher_id",
        {
            "status": "condemned" if result == "condemned" else "ready",
            "next_service_on": (serviced_on + timedelta(days=SERVICE_INTERVAL_DAYS)).isoformat(),
        },
        result=result,
        serviced_on=serviced_on.isoformat(),
        engineer=require_text(engineer, "a service names its engineer", code="blank_engineer"),
    )


def extinguisher_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Units ready and services in a period."""
    return family_report(
        conn,
        start,
        end,
        "extinguisher",
        "extinguisher_service",
        child_group="result",
        child_date="serviced_on",
        count_key="unit_count",
        good_status="ready",
        permille_key="ready_permille",
        child_count_key="service_count",
    )


def extinguisher_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Extinguisher trend against the previous equal period.

    The extinguisher metrics for ``start``..``end`` beside the equal
    window before it, one delta per extinguisher metric.
    """
    return period_trend(conn, start, end, extinguisher_report)
