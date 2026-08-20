"""Drainage operations: assets and service visits."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_drainage import ASSET_KINDS, SERVICE_KINDS, SERVICE_RESULTS
from voltline.store import Record

SERVICE_INTERVAL_DAYS = 182


def register_asset(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    kind: str,
    location: str,
    next_service_on: date,
) -> Record:
    """Register a drainage asset."""
    require_choice(kind, ASSET_KINDS, "asset kind", code="bad_asset_kind")
    return create_child(
        conn,
        actor,
        "drainage_asset",
        "site",
        site_id,
        "site_id",
        kind=kind,
        status="clear",
        next_service_on=next_service_on.isoformat(),
        location=require_text(location, "an asset names its location", code="blank_asset_location"),
    )


def service_asset(
    conn: sqlite3.Connection,
    asset_id: int,
    *,
    actor: str,
    kind: str,
    result: str,
    serviced_on: date,
) -> Record:
    """Service a drainage asset."""
    require_choice(kind, SERVICE_KINDS, "service kind", code="bad_service_kind")
    require_choice(result, SERVICE_RESULTS, "service result", code="bad_service_result")
    return create_child(
        conn,
        actor,
        "drainage_service",
        "drainage_asset",
        asset_id,
        "drainage_asset_id",
        {
            "status": "clear" if result == "clear" else "blocked",
            "next_service_on": (serviced_on + timedelta(days=SERVICE_INTERVAL_DAYS)).isoformat(),
        },
        kind=kind,
        result=result,
        serviced_on=serviced_on.isoformat(),
    )


def drainage_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Assets clear and services in a period."""
    return family_report(
        conn,
        start,
        end,
        "drainage_asset",
        "drainage_service",
        child_group="result",
        child_date="serviced_on",
        count_key="asset_count",
        good_status="clear",
        permille_key="clear_permille",
        child_count_key="service_count",
    )


def drainage_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Drainage trend against the previous equal period.

    The drainage metrics for ``start``..``end`` beside the equal
    window before it, one delta per drainage metric.
    """
    return period_trend(conn, start, end, drainage_report)
