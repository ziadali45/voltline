"""Forecast operations: publishing, actuals and error.

One published forecast per site, scenario and month; publishing
a replacement supersedes the previous one transactionally.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    apply_many,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_forecast import SCENARIOS
from voltline.store import Record, transaction


def draft_forecast(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, scenario: str, month: date,
                   forecast_sessions: int,
                   forecast_kwh: int) -> Record:
    """Draft a monthly demand forecast for a site."""
    if scenario not in SCENARIOS:
        raise ValidationError(f"unknown scenario {scenario!r}",
                              code="bad_scenario")
    if forecast_sessions < 0 or forecast_kwh < 0:
        raise ValidationError("forecast values must not be negative",
                              code="bad_forecast_values")
    month_start = month.replace(day=1)
    with transaction(conn):
        forecast_site = load(conn, "site", site_id)
        return insert(conn, "demand_forecast", actor,
                      site_id=as_int(forecast_site, "id"),
                      status="draft", scenario=scenario,
                      month=month_start.isoformat(),
                      forecast_sessions=forecast_sessions,
                      forecast_kwh=forecast_kwh)


def publish_forecast(conn: sqlite3.Connection, forecast_id: int, *, actor: str) -> Record:
    """Publish a draft, superseding the previous published one."""
    with transaction(conn):
        forecast = load(conn, "demand_forecast", forecast_id)
        require_status(forecast, "demand_forecast", ("draft",),
                       "publish")
        previous = conn.execute(
            "SELECT id FROM demand_forecasts WHERE site_id = ?"
            " AND scenario = ? AND month = ?"
            " AND status = 'published'",
            (forecast["site_id"], forecast["scenario"],
             forecast["month"])).fetchall()
        apply_many(conn, "demand_forecast",
                   [int(row["id"]) for row in previous], actor,
                   status="superseded")
        return apply(conn, "demand_forecast", forecast_id, actor, status="published")


def record_actuals(conn: sqlite3.Connection, forecast_id: int, *,
                   actor: str, actual_sessions: int,
                   actual_kwh: int) -> Record:
    """Record actual demand against a published forecast."""
    if actual_sessions < 0 or actual_kwh < 0:
        raise ValidationError("actuals must not be negative",
                              code="bad_actuals")
    with transaction(conn):
        forecast = load(conn, "demand_forecast", forecast_id)
        require_status(forecast, "demand_forecast", ("published",),
                       "record actuals on")
        return apply(conn, "demand_forecast", forecast_id, actor, actual_sessions=actual_sessions,
                     actual_kwh=actual_kwh)


def add_assumption(conn: sqlite3.Connection, forecast_id: int, *,
                   actor: str, description: str,
                   impact_permille: int = 0) -> Record:
    """Record an assumption behind a forecast."""
    if not -1000 <= impact_permille <= 1000:
        raise ValidationError("impact sits outside -1000..1000",
                              code="bad_impact_permille")
    stated = require_text(description,
                          "an assumption states its basis",
                          code="blank_assumption")
    with transaction(conn):
        load(conn, "demand_forecast", forecast_id)
        return insert(conn, "forecast_assumption", actor,
                      demand_forecast_id=forecast_id,
                      description=stated,
                      impact_permille=impact_permille)


def forecast_error(conn: sqlite3.Connection, forecast_id: int) -> Record:
    """Signed error of a forecast against its actuals."""
    forecast = load(conn, "demand_forecast", forecast_id)
    if forecast["actual_sessions"] is None:
        raise ValidationError("actuals not recorded yet",
                              code="actuals_missing")
    forecast_sessions = as_int(forecast, "forecast_sessions")
    actual_sessions = as_int(forecast, "actual_sessions")
    return {"forecast_id": forecast_id,
            "forecast_sessions": forecast_sessions,
            "actual_sessions": actual_sessions,
            "error_sessions": actual_sessions - forecast_sessions,
            "error_permille": permille_of(
                abs(actual_sessions - forecast_sessions),
                forecast_sessions)}


def forecast_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Forecast accuracy across sites in a period."""
    forecast_period = checked_period(start, end)
    rows = conn.execute(
        "SELECT scenario, COUNT(*) AS n,"
        " SUM(ABS(actual_sessions - forecast_sessions)) AS error"
        " FROM demand_forecasts WHERE month >= ? AND month <= ?"
        " AND actual_sessions IS NOT NULL GROUP BY scenario",
        (forecast_period[0], forecast_period[1])).fetchall()
    scored = sum(int(row["n"]) for row in rows)
    return {"period": forecast_period, "scored_count": scored,
            "scored_by_scenario": {row["scenario"]: int(row["n"])
                                   for row in rows},
            "mean_absolute_error": round_ratio(
                sum(int(row["error"]) for row in rows), scored)
            if scored else 0}
