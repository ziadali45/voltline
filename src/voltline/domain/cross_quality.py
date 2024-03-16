"""Cross-quality reports: service outcomes joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_severity_source_matrix(conn: sqlite3.Connection,
                                 sevsrc_start: date, sevsrc_end: date) -> Record:
    """Faults by severity with reporting source split in a period.

    Severity without source cannot tell a telemetry alarm from a
    driver complaint about the same fault. Severity rows carry the
    source split so triage can trust the right channel first.
    """
    sevsrc_bounds = period_bounds(sevsrc_start, sevsrc_end)
    sevsrc_source = conn.execute(
        "SELECT svf.severity AS severity,"
        " COUNT(*) AS faults,"
        " COALESCE(SUM(svf.source = 'telemetry'), 0) AS telemetry,"
        " COALESCE(SUM(svf.source = 'customer'), 0) AS customer,"
        " COALESCE(SUM(svf.source = 'operator'), 0) AS operator,"
        " COALESCE(SUM(svf.source = 'inspection'), 0) AS inspection,"
        " COALESCE(SUM(svf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(svf.status IN ('resolved', 'closed')), 0) AS resolved_faults,"
        " COUNT(DISTINCT svf.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT svf.connector_id) AS connectors"
        " FROM faults svf"
        " WHERE svf.reported_at >= ? AND svf.reported_at < ?"
        " GROUP BY severity ORDER BY faults DESC, severity", sevsrc_bounds).fetchall()
    sevsrc_total = sum(int(r["faults"]) for r in sevsrc_source)
    sevsrc_rows = band_rows(sevsrc_source, key="severity",
                            labels=("low", "medium", "high", "critical"),
                            ints=("faults", "telemetry", "customer", "operator", "inspection",
                                "open_faults", "resolved_faults", "charge_points",
                                "connectors"))
    for sevsrc_entry in sevsrc_rows:
        sevsrc_entry["telemetry_permille"] = permille_of(
            as_int(sevsrc_entry, "telemetry"), as_int(sevsrc_entry, "faults"))
        sevsrc_entry["open_permille"] = permille_of(
            as_int(sevsrc_entry, "open_faults"), as_int(sevsrc_entry, "faults"))
        sevsrc_entry["fault_share_permille"] = permille_of(
            as_int(sevsrc_entry, "faults"), sevsrc_total)
    return {
        "period": period_pair(sevsrc_start, sevsrc_end), "severities": sevsrc_rows,
        **totals_of(sevsrc_rows, ("faults", "telemetry", "customer", "open_faults")),
    }


def maintenance_estimate_band_outcomes(conn: sqlite3.Connection,
                                       estband_start: date, estband_end: date) -> Record:
    """Maintenance outcomes by estimate size band in a period.

    Small jobs overrun for different reasons than large ones, and
    unestimated jobs overrun by definition. Outcomes by estimate band,
    no-estimate apart, shows where estimating discipline pays.
    """
    estband_bounds = period_bounds(estband_start, estband_end)
    estband_source = conn.execute(
        "SELECT CASE WHEN ebj.estimated_cost_cents = 0 THEN 'no_estimate' WHEN"
        " ebj.estimated_cost_cents < 5000 THEN 'under_50' WHEN ebj.estimated_cost_cents <"
        " 20000 THEN '50_to_199' ELSE '200_plus' END AS estimate_band,"
        " COUNT(*) AS jobs,"
        " COALESCE(SUM(ebj.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(ebj.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(ebj.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(ebj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(ebj.actual_cost_cents), 0) AS actual_cents,"
        " COALESCE(SUM(ebj.fault_id IS NOT NULL), 0) AS fault_linked,"
        " COALESCE(SUM(ebf.severity IN ('high', 'critical')), 0) AS severe_linked,"
        " COUNT(DISTINCT ebj.technician) AS technicians"
        " FROM maintenance_jobs ebj LEFT JOIN faults ebf ON ebf.id = ebj.fault_id"
        " WHERE ebj.scheduled_for >= substr(?, 1, 10) AND ebj.scheduled_for < substr(?, 1,"
        " 10)"
        " GROUP BY estimate_band ORDER BY jobs DESC, estimate_band", estband_bounds).fetchall()
    estband_rows = band_rows(estband_source, key="estimate_band",
                             labels=("no_estimate", "under_50", "50_to_199", "200_plus"),
                             ints=("jobs", "completed", "scheduled", "cancelled",
                                 "estimated_cents", "actual_cents", "fault_linked",
                                 "severe_linked", "technicians"))
    for estband_entry in estband_rows:
        estband_entry["completion_permille"] = permille_of(
            as_int(estband_entry, "completed"), as_int(estband_entry, "jobs"))
        estband_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(estband_entry, "actual_cents"), as_int(estband_entry, "estimated_cents"))
        estband_entry["fault_linked_permille"] = permille_of(
            as_int(estband_entry, "fault_linked"), as_int(estband_entry, "jobs"))
    return {
        "period": period_pair(estband_start, estband_end), "bands": estband_rows,
        **totals_of(estband_rows, ("jobs", "completed", "estimated_cents", "actual_cents")),
    }
