"""Operations planning: maintenance schedule, expansion, energy forecast."""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, period_pair
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds

_WEEKDAYS = tuple(name.lower() for name in calendar.day_name)


def maintenance_schedule_plan(conn: sqlite3.Connection, today: date,
                              horizon_days: int = 14) -> Record:
    """Open maintenance jobs by urgency, technician and day.

    Buckets are in-progress, overdue, due within the horizon and
    later. Equipment in maintenance/faulted state with no open job,
    and blocking faults with no job, are listed as uncovered.
    """
    if horizon_days not in range(91):
        raise ValidationError(
            "schedule horizon must be 0 to 90 days", code="bad_horizon")
    plan_horizon_end = today + timedelta(days=horizon_days)
    job_rows = conn.execute(
        "SELECT job.id AS job_id, job.title AS title, job.status AS status,"
        " job.scheduled_for AS scheduled_for, job.technician AS technician,"
        " job.estimated_cost_cents AS estimated_cost_cents,"
        " job.fault_id AS fault_id, unit.serial AS serial,"
        " depot.code AS site_code FROM maintenance_jobs job"
        " JOIN charge_points unit ON unit.id = job.charge_point_id"
        " JOIN sites depot ON depot.id = unit.site_id"
        " WHERE job.status IN ('scheduled', 'in_progress')"
        " ORDER BY job.scheduled_for, job.id").fetchall()
    plan_buckets: dict[str, Record] = {label: {
        "bucket": label, "jobs": 0, "estimated_cost_cents": 0}
        for label in ("in_progress", "overdue", "due_within_horizon", "later")}
    technicians: dict[str, Record] = {}
    days: dict[str, Record] = {}
    jobs: list[Record] = []

    def add_estimate(entry: Record, amount: int) -> None:
        entry["estimated_cost_cents"] = as_int(entry, "estimated_cost_cents") + amount

    for row in job_rows:
        scheduled = str(row["scheduled_for"])
        job_status = str(row["status"])
        if job_status == "in_progress":
            bucket_label = "in_progress"
        elif scheduled < today.isoformat():
            bucket_label = "overdue"
        elif scheduled <= plan_horizon_end.isoformat():
            bucket_label = "due_within_horizon"
        else:
            bucket_label = "later"
        bucket = plan_buckets[bucket_label]
        bucket["jobs"] = as_int(bucket, "jobs") + 1
        add_estimate(bucket, int(row["estimated_cost_cents"]))
        technician = str(row["technician"] or "unassigned")
        tech_entry = technicians.setdefault(technician, {
            "technician": technician, "jobs": 0, "overdue": 0,
            "estimated_cost_cents": 0})
        tech_entry["jobs"] = as_int(tech_entry, "jobs") + 1
        add_estimate(tech_entry, int(row["estimated_cost_cents"]))
        if bucket_label == "overdue":
            tech_entry["overdue"] = as_int(tech_entry, "overdue") + 1
        if bucket_label in ("overdue", "due_within_horizon", "in_progress"):
            day_entry = days.setdefault(scheduled, {
                "date": scheduled, "jobs": 0, "estimated_cost_cents": 0})
            day_entry["jobs"] = as_int(day_entry, "jobs") + 1
            add_estimate(day_entry, int(row["estimated_cost_cents"]))
        jobs.append({**dict(row), "bucket": bucket_label})
    uncovered_units = [dict(row) for row in conn.execute(
        "SELECT unit.id AS charge_point_id, unit.serial AS serial,"
        " unit.status AS status, depot.code AS site_code"
        " FROM charge_points unit JOIN sites depot ON depot.id = unit.site_id"
        " WHERE unit.status IN ('maintenance', 'faulted')"
        " AND NOT EXISTS (SELECT 1 FROM maintenance_jobs open_job"
        "   WHERE open_job.charge_point_id = unit.id"
        "   AND open_job.status IN ('scheduled', 'in_progress'))"
        " ORDER BY unit.id").fetchall()]
    uncovered_faults = [dict(row) for row in conn.execute(
        "SELECT fault.id AS fault_id, fault.code AS code,"
        " fault.severity AS severity, fault.status AS status,"
        " unit.serial AS serial FROM faults fault"
        " JOIN charge_points unit ON unit.id = fault.charge_point_id"
        " WHERE fault.severity IN ('high', 'critical')"
        " AND fault.status IN ('open', 'acknowledged', 'in_progress')"
        " AND NOT EXISTS (SELECT 1 FROM maintenance_jobs linked"
        "   WHERE linked.fault_id = fault.id"
        "   AND linked.status IN ('scheduled', 'in_progress'))"
        " ORDER BY fault.id").fetchall()]
    return {
        "horizon_days": horizon_days, "horizon_end": plan_horizon_end.isoformat(),
        "as_of": today.isoformat(), "open_jobs": len(jobs),
        "buckets": [plan_buckets[name] for name in
                    ("in_progress", "overdue", "due_within_horizon", "later")],
        "jobs": jobs,
        "estimated_cost_cents": sum(as_int(bucket, "estimated_cost_cents")
                                    for bucket in plan_buckets.values()),
        "by_technician": [technicians[name] for name in sorted(technicians)],
        "by_day": [days[day] for day in sorted(days)],
        "uncovered_charge_points": uncovered_units,
        "uncovered_blocking_faults": uncovered_faults,
    }


def site_expansion_ranking(conn: sqlite3.Connection, expansion_start: date,
                           expansion_end: date) -> Record:
    """Sites ranked by completed sessions per connector in a period.

    Recommendation is a stated planning heuristic: expand at ten or
    more sessions per connector with grid headroom left, watch at
    five, otherwise hold; a site with no connectors is named as such
    rather than ranked on a division by zero.
    """
    expansion_bounds = period_bounds(expansion_start, expansion_end)
    rows = conn.execute(
        "WITH connector_agg AS ("
        " SELECT asset_unit.site_id AS site_id, COUNT(*) AS connectors,"
        " COALESCE(SUM(asset_plug.max_power_kw), 0) AS installed_kw,"
        " COALESCE(SUM(asset_plug.status = 'available'), 0) AS available"
        " FROM connectors asset_plug"
        " JOIN charge_points asset_unit ON asset_unit.id = asset_plug.charge_point_id"
        " GROUP BY asset_unit.site_id),"
        " session_agg AS ("
        " SELECT session_unit.site_id AS site_id, COUNT(*) AS sessions,"
        " COALESCE(SUM(billed.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(billed.amount_cents), 0) AS revenue_cents"
        " FROM sessions billed"
        " JOIN connectors session_plug ON session_plug.id = billed.connector_id"
        " JOIN charge_points session_unit"
        " ON session_unit.id = session_plug.charge_point_id"
        " WHERE billed.status = 'completed' AND billed.ended_at >= ?"
        " AND billed.ended_at < ? GROUP BY session_unit.site_id),"
        " fault_agg AS ("
        " SELECT fault_unit.site_id AS site_id, COUNT(*) AS faults"
        " FROM faults reported_fault"
        " JOIN charge_points fault_unit"
        " ON fault_unit.id = reported_fault.charge_point_id"
        " WHERE reported_fault.reported_at >= ?"
        " AND reported_fault.reported_at < ? GROUP BY fault_unit.site_id)"
        " SELECT depot.id AS site_id, depot.code AS site_code,"
        " depot.name AS site_name, depot.status AS status,"
        " depot.grid_capacity_kw AS grid_capacity_kw,"
        " COALESCE(connector_agg.connectors, 0) AS connectors,"
        " COALESCE(connector_agg.installed_kw, 0) AS installed_kw,"
        " COALESCE(connector_agg.available, 0) AS available_connectors,"
        " COALESCE(session_agg.sessions, 0) AS sessions,"
        " COALESCE(session_agg.energy_mwh, 0) AS energy_mwh,"
        " COALESCE(session_agg.revenue_cents, 0) AS revenue_cents,"
        " COALESCE(fault_agg.faults, 0) AS faults"
        " FROM sites depot"
        " LEFT JOIN connector_agg ON connector_agg.site_id = depot.id"
        " LEFT JOIN session_agg ON session_agg.site_id = depot.id"
        " LEFT JOIN fault_agg ON fault_agg.site_id = depot.id"
        " ORDER BY depot.id", (*expansion_bounds, *expansion_bounds)).fetchall()
    sites: list[Record] = []
    for row in rows:
        connectors = int(row["connectors"])
        sessions = int(row["sessions"])
        installed = int(row["installed_kw"])
        grid = int(row["grid_capacity_kw"])
        grid_headroom = grid - installed
        per_connector = average_milli(sessions, connectors) if connectors else 0
        if not connectors:
            recommendation = "no_connectors"
        elif per_connector >= 10_000 and grid_headroom > 0:
            recommendation = "expand"
        elif per_connector >= 5_000:
            recommendation = "watch"
        else:
            recommendation = "hold"
        energy_per_connector = round_ratio(int(row["energy_mwh"]), connectors) if connectors else 0
        faults_per_connector = average_milli(int(row["faults"]), connectors) if connectors else 0
        sites.append({
            "site_id": row["site_id"], "site_code": row["site_code"],
            "site_name": row["site_name"],
            "status": row["status"], "grid_capacity_kw": grid, "installed_kw": installed,
            "grid_headroom_kw": grid_headroom,
            "installed_permille_of_grid": (round_ratio(installed * 1000, grid)
                                           if grid else 0),
            "connectors": connectors,
            "available_connectors": int(row["available_connectors"]),
            "sessions": sessions, "energy_mwh": int(row["energy_mwh"]),
            "revenue_cents": int(row["revenue_cents"]), "faults": int(row["faults"]),
            "sessions_per_connector_milli": per_connector,
            "energy_per_connector_mwh": energy_per_connector,
            "faults_per_connector_milli": faults_per_connector,
            "recommendation": recommendation})
    sites.sort(key=lambda entry: (-as_int(entry, "sessions_per_connector_milli"),
                                  -as_int(entry, "energy_per_connector_mwh"),
                                  -as_int(entry, "grid_headroom_kw"),
                                  as_int(entry, "site_id")))
    return {
        "period": period_pair(expansion_start, expansion_end), "sites": sites,
        "site_count": len(sites),
        "expand_candidates": [entry["site_code"] for entry in sites
                              if entry["recommendation"] == "expand"],
        "heuristic": "expand >=10 sessions/connector with headroom; watch >=5",
    }


def energy_weekday_forecast(conn: sqlite3.Connection, today: date,
                            history_days: int = 28,
                            forecast_days: int = 7) -> Record:
    """Expected sessions and energy per weekday, from recent history.

    History is completed sessions ending in [today-history, today).
    Each weekday's expectation divides by how many times that weekday
    occurred in the window, so a 28-day window weights weekdays
    equally and a partial window says so through sample_days.
    Forecast starts tomorrow, never on a partial today.
    """
    if history_days not in range(7, 366):
        raise ValidationError(
            "history days must be 7 to 365", code="bad_history")
    if forecast_days not in range(1, 32):
        raise ValidationError(
            "forecast days must be 1 to 31", code="bad_forecast")
    history_start = today - timedelta(days=history_days)
    history_bounds = period_bounds(history_start, today - timedelta(days=1))
    rows = conn.execute(
        "SELECT done.ended_at AS ended_at, done.energy_mwh AS energy_mwh,"
        " done.amount_cents AS amount_cents FROM sessions done"
        " WHERE done.status = 'completed' AND done.ended_at >= ?"
        " AND done.ended_at < ? ORDER BY done.ended_at, done.id",
        history_bounds).fetchall()
    sample_days = [0] * 7
    cursor = history_start
    while cursor < today:
        sample_days[cursor.weekday()] += 1
        cursor += timedelta(days=1)
    totals = [{"sessions": 0, "energy_mwh": 0, "revenue_cents": 0}
              for _ in range(7)]
    for row in rows:
        weekday = parse_ts(str(row["ended_at"])).weekday()
        totals[weekday]["sessions"] += 1
        totals[weekday]["energy_mwh"] += int(row["energy_mwh"])
        totals[weekday]["revenue_cents"] += int(row["amount_cents"])
    weekday_rows: list[Record] = []
    for weekday, name in enumerate(_WEEKDAYS):
        samples = sample_days[weekday]
        numerators = {"sessions": totals[weekday]["sessions"] * 1000,
                      "energy_mwh": totals[weekday]["energy_mwh"],
                      "revenue_cents": totals[weekday]["revenue_cents"]}
        expected = {key: round_ratio(value, samples) if samples else 0
                    for key, value in numerators.items()}
        weekday_rows.append({
            "weekday": name, "sample_days": samples,
            "historical_sessions": totals[weekday]["sessions"],
            "historical_energy_mwh": totals[weekday]["energy_mwh"],
            "historical_revenue_cents": totals[weekday]["revenue_cents"],
            "expected_sessions_milli": expected["sessions"],
            "expected_energy_mwh": expected["energy_mwh"],
            "expected_revenue_cents": expected["revenue_cents"]})
    forecast: list[Record] = []
    for offset in range(1, forecast_days + 1):
        forecast_date = today + timedelta(days=offset)
        basis = weekday_rows[forecast_date.weekday()]
        forecast.append({
            "date": forecast_date.isoformat(),
            "weekday": _WEEKDAYS[forecast_date.weekday()],
            "expected_sessions_milli": basis["expected_sessions_milli"],
            "expected_energy_mwh": basis["expected_energy_mwh"],
            "expected_revenue_cents": basis["expected_revenue_cents"],
            "sample_days": basis["sample_days"]})
    return {
        "as_of": today.isoformat(), "history_days": history_days,
        "history_start": history_start.isoformat(),
        "forecast_days": forecast_days, "weekdays": weekday_rows,
        "forecast": forecast,
        "forecast_energy_mwh": sum(as_int(entry, "expected_energy_mwh")
                                   for entry in forecast),
        "forecast_sessions_milli": sum(
            as_int(entry, "expected_sessions_milli") for entry in forecast),
    }
