"""Cross-estate reports: heartbeat, grid load and maintenance crosses."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import cast

from voltline.domain.common import (
    POWER_BANDS,
    as_int,
    band_report,
    period_bands,
)
from voltline.store import Record


def charge_point_heartbeat_bands(conn: sqlite3.Connection, today: date) -> Record:
    """Charge points by heartbeat age against an explicit today.

    A point that has never heartbeat was never commissioned; a
    point dark for a week is a site visit. Keeping those apart
    stops commissioning backlog reading as network failure.
    Online share per band shows whether status agrees with the
    heartbeat evidence.
    """
    report = band_report(
        conn,
        "SELECT CASE WHEN hb.last_heartbeat_at IS NULL THEN 'never' "
        "WHEN julianday(?) - julianday(substr(hb.last_heartbeat_at, 1, 10)) <= 1 THEN "
        "'fresh' WHEN julianday(?) - julianday(substr(hb.last_heartbeat_at, 1, 10)) <= 7 "
        "THEN 'stale' ELSE 'dark' END AS heartbeat_band, COUNT(*) AS charge_points, "
        "COALESCE(SUM(hb.status = 'online'), 0) AS online, COALESCE(SUM(hb.status = "
        "'faulted'), 0) AS faulted, COALESCE(SUM(hb.max_power_kw), 0) AS total_power_kw, "
        "COUNT(DISTINCT hb.site_id) AS sites FROM charge_points hb GROUP BY heartbeat_band",
        (today.isoformat(), today.isoformat()),
        rows_key="bands",
        key="heartbeat_band",
        labels=("never", "fresh", "stale", "dark"),
        totals=("charge_points",),
        today=today,
        ints=("charge_points", "online", "faulted", "total_power_kw", "sites"),
        derived=(
            ("online_permille", "permille", "online", "charge_points"),
            ("share_permille", "share", "charge_points", "charge_points"),
        ),
    )
    bands = cast(list[Record], report["bands"])
    report["dark_power_kw"] = as_int(bands[3], "total_power_kw")
    report["never_commissioned"] = as_int(bands[0], "charge_points")
    return report


def site_grid_load_events(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by site grid capacity band in a period.

    Curtailment on a small connection is routine shaping;
    curtailment on a large connection signals a grid problem
    upstream. Banding events by the size of connection they
    capped, with emergency events named, separates the two.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN st.grid_capacity_kw < 100 THEN 'under_100' "
        "WHEN st.grid_capacity_kw < 250 THEN '100_to_249' WHEN st.grid_capacity_kw < 500 "
        "THEN '250_to_499' ELSE '500_plus' END AS grid_band, COUNT(DISTINCT st.id) AS "
        "sites, COUNT(le.id) AS load_events, COALESCE(SUM(CAST(ROUND((julianday(le.ends_at) "
        "- julianday(le.starts_at)) * 1440) AS INTEGER)), 0) AS capped_minutes, "
        "COALESCE(SUM(le.cap_kw), 0) AS cap_kw_total, COALESCE(SUM(le.reason = "
        "'emergency'), 0) AS emergency_events FROM sites st LEFT JOIN load_events le ON "
        "le.site_id = st.id AND le.starts_at >= ? AND le.starts_at < ? GROUP BY grid_band",
        start,
        end,
        rows_key="bands",
        key="grid_band",
        labels=("under_100", "100_to_249", "250_to_499", "500_plus"),
        totals=("load_events", "capped_minutes", "emergency_events"),
        drop=("cap_kw_total",),
        ints=("sites", "load_events", "capped_minutes", "cap_kw_total", "emergency_events"),
        derived=(
            ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "load_events"),
            ("emergency_permille", "permille", "emergency_events", "load_events"),
        ),
    )


def charge_point_power_maintenance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance jobs by charge point power band in a period.

    Rapid points carry power electronics that cost more to fix;
    banding jobs by nameplate shows whether estimate overruns
    concentrate there or spread evenly. Jobs count by scheduled
    date; actuals only exist once a job completes.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN mp.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "mp.max_power_kw < 50 THEN '22_to_49kw' WHEN mp.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT mp.id) AS "
        "charge_points, COUNT(mj.id) AS jobs, COALESCE(SUM(mj.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(mj.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents FROM charge_points mp LEFT "
        "JOIN maintenance_jobs mj ON mj.charge_point_id = mp.id AND mj.scheduled_for >= "
        "substr(?, 1, 10) AND mj.scheduled_for < substr(?, 1, 10) GROUP BY power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=POWER_BANDS,
        totals=("estimated_cents", "actual_cents", "jobs"),
        ints=("charge_points", "jobs", "completed", "cancelled", "estimated_cents", "actual_cents"),
        derived=(
            ("completion_permille", "permille", "completed", "jobs"),
            ("actual_of_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
    )
