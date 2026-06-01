"""Drainage operations: assets and service visits."""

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
    require_choice,
    require_text,
    rows_share,
    rows_total,
)
from voltline.queries import grouped_rows
from voltline.specs_drainage import (
    ASSET_KINDS,
    SERVICE_KINDS,
    SERVICE_RESULTS,
)
from voltline.store import Record, transaction

SERVICE_INTERVAL_DAYS = 182


def register_asset(conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, location: str,
                   next_service_on: date) -> Record:
    """Register a drainage asset."""
    require_choice(kind, ASSET_KINDS, "asset kind", code="bad_asset_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "drainage_asset", actor,
                      site_id=as_int(site, "id"), kind=kind, location=require_text(
                          location, "an asset names its location",
                          code="blank_asset_location"),
                      status="clear",
                      next_service_on=next_service_on.isoformat())


def service_asset(conn: sqlite3.Connection, asset_id: int, *,
                  actor: str, kind: str, result: str,
                  serviced_on: date) -> Record:
    """Service a drainage asset."""
    require_choice(kind, SERVICE_KINDS, "service kind", code="bad_service_kind")
    require_choice(result, SERVICE_RESULTS, "service result", code="bad_service_result")
    with transaction(conn):
        load(conn, "drainage_asset", asset_id)
        service = insert(conn, "drainage_service", actor,
                         drainage_asset_id=asset_id, kind=kind,
                         result=result, serviced_on=serviced_on.isoformat())
        apply(conn, "drainage_asset", asset_id, actor,
              status="clear" if result == "clear" else "blocked",
              next_service_on=(serviced_on + timedelta(
                  days=SERVICE_INTERVAL_DAYS)).isoformat())
        return service


def drainage_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Assets clear and services in a period."""
    drainage_period = checked_period(start, end)
    assets = grouped_rows(conn, "drainage_asset", "status")
    services = grouped_rows(
        conn, "drainage_service", "result",
        date_field="serviced_on", period=drainage_period)
    total = rows_total(assets)
    return {"period": drainage_period, "asset_count": total,
            "clear_permille": permille_of(
                rows_share(assets, "status", "clear"), total),
            "service_count": rows_total(services)}
