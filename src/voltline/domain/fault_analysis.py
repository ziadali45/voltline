"""Fault analysis: severity and source mix, density, repair bands.

Read models over reported faults. Open means open, acknowledged or
in progress; resolved and closed are history. Repair minutes are
whole minutes from report to resolution, rounded in SQL so float
julianday arithmetic cannot shave a minute off.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def severity_mix(conn: sqlite3.Connection, severity_start: date, severity_end: date) -> Record:
    """Faults by severity in the period, open share per severity.

    Every severity appears even at zero so a clean month for
    critical faults reads as zero, not as a missing row.
    """
    severity_window = period_bounds(severity_start, severity_end)
    rows = conn.execute(
        "SELECT fm.severity AS severity, COUNT(*) AS faults,"
        " COALESCE(SUM(fm.status IN ('open', 'acknowledged', 'in_progress')), 0)"
        " AS open_faults,"
        " COALESCE(SUM(fm.status IN ('resolved', 'closed')), 0) AS resolved,"
        " COUNT(DISTINCT fm.charge_point_id) AS charge_points,"
        " COALESCE(SUM(CAST(ROUND((julianday(fm.resolved_at)"
        " - julianday(fm.reported_at)) * 1440) AS INTEGER)), 0)"
        " AS repair_minutes_total"
        " FROM faults fm WHERE fm.reported_at >= ? AND fm.reported_at < ?"
        " GROUP BY fm.severity", severity_window).fetchall()
    found = {str(r["severity"]): dict(r) for r in rows}
    total_faults = sum(as_int(r, "faults") for r in found.values())
    severity_rows: list[Record] = []
    for label in ("critical", "high", "medium", "low"):
        cell = found.get(label, {"faults": 0, "open_faults": 0, "resolved": 0,
                                 "charge_points": 0, "repair_minutes_total": 0})
        severity_rows.append({
            "severity": label, "faults": as_int(cell, "faults"),
            "open_faults": as_int(cell, "open_faults"),
            "resolved": as_int(cell, "resolved"),
            "charge_points": as_int(cell, "charge_points"),
            "share_permille": permille_of(as_int(cell, "faults"), total_faults),
            "open_share_permille": permille_of(
                as_int(cell, "open_faults"), as_int(cell, "faults")),
            "average_repair_milli_minutes": average_milli(
                as_int(cell, "repair_minutes_total"),
                as_int(cell, "resolved")) if cell["resolved"] else 0})
    return {
        "period": period_pair(severity_start, severity_end), "severities": severity_rows,
        "faults": total_faults,
        "open_faults": sum(as_int(r, "open_faults") for r in severity_rows),
        "blocking_open": sum(as_int(r, "open_faults") for r in severity_rows[:2]),
    }


def source_mix(conn: sqlite3.Connection, source_start: date,
               source_end: date) -> Record:
    """Where fault reports come from, and how severe each source is.

    A source that only ever reports low faults is noise; a source
    whose faults are mostly critical is a sensor worth trusting.
    Severe share makes that distinction per source.
    """
    source_window = period_bounds(source_start, source_end)
    rows = conn.execute(
        "SELECT fs.source AS source, COUNT(*) AS faults,"
        " COALESCE(SUM(fs.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(fs.status IN ('open', 'acknowledged', 'in_progress')), 0) AS open_faults,"
        " COALESCE(SUM(fs.connector_id IS NOT NULL), 0) AS connector_faults,"
        " COUNT(DISTINCT fs.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT fs.code) AS distinct_codes"
        " FROM faults fs WHERE fs.reported_at >= ? AND fs.reported_at < ?"
        " GROUP BY fs.source ORDER BY faults DESC, fs.source",
        source_window).fetchall()
    total_faults = sum(int(r["faults"]) for r in rows)
    source_rows: list[Record] = []
    for row in rows:
        entry = typed_row(row, ints=("faults", "severe", "open_faults",
                                     "connector_faults", "charge_points",
                                     "distinct_codes"),
                          strs=("source",))
        entry["share_permille"] = permille_of(as_int(entry, "faults"),
                                              total_faults)
        entry["severe_share_permille"] = permille_of(
            as_int(entry, "severe"), as_int(entry, "faults"))
        source_rows.append(entry)
    for label in ("telemetry", "customer", "operator", "inspection"):
        if all(r["source"] != label for r in source_rows):
            source_rows.append({
                "source": label, "faults": 0, "severe": 0, "open_faults": 0,
                "connector_faults": 0, "charge_points": 0, "distinct_codes": 0,
                "share_permille": 0, "severe_share_permille": 0})
    return {
        "period": period_pair(source_start, source_end), "sources": source_rows,
        "faults": total_faults, "source_count": len(source_rows),
        **common.totals_of(source_rows, ("severe", "open_faults")),
    }


def charge_point_density(conn: sqlite3.Connection, fdensity_start: date,
                         fdensity_end: date, *, limit: int = 20) -> Record:
    """Fault pressure per charge point, quiet points included.

    Ranking is by severe faults first, then total, so a point with
    one critical fault outranks a point with five low ones.
    """
    common.validate_limit(limit, maximum=257)
    fdensity_window = period_bounds(fdensity_start, fdensity_end)
    fdensity_source = conn.execute(
        "SELECT dp.id AS charge_point_id, dp.serial AS serial,"
        " dp.status AS status, dsite.code AS site_code,"
        " COUNT(df.id) AS faults,"
        " COALESCE(SUM(df.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(df.status IN ('open', 'acknowledged', 'in_progress')), 0) AS open_faults,"
        " COALESCE(SUM(df.status IN ('resolved', 'closed')), 0) AS resolved,"
        " COUNT(DISTINCT df.code) AS distinct_codes,"
        " MAX(df.reported_at) AS last_reported_at"
        " FROM charge_points dp JOIN sites dsite ON dsite.id = dp.site_id"
        " LEFT JOIN faults df ON df.charge_point_id = dp.id"
        " AND df.reported_at >= ? AND df.reported_at < ?"
        " GROUP BY dp.id, dp.serial, dp.status, dsite.code"
        " ORDER BY severe DESC, faults DESC, dp.id", fdensity_window).fetchall()
    fdensity_rows: list[Record] = []
    for row in fdensity_source[:limit]:
        entry = typed_row(row, ints=("charge_point_id", "faults", "severe",
                                     "open_faults", "resolved",
                                     "distinct_codes"), strs=("serial", "status", "site_code"))
        entry["last_reported_at"] = row["last_reported_at"]
        entry["severe_share_permille"] = permille_of(as_int(entry, "severe"),
                                                    as_int(entry, "faults"))
        fdensity_rows.append(entry)
    return {
        "period": period_pair(fdensity_start, fdensity_end),
        "charge_points": fdensity_rows,
        "charge_point_total": len(fdensity_source),
        "truncated": len(fdensity_source) > limit,
        **common.totals_of(fdensity_rows, ("faults", "severe")),
    }


def repair_bands(conn: sqlite3.Connection, repair_start: date,
                 repair_end: date) -> Record:
    """Resolved faults by repair duration, edges half-open in minutes.

    Bands are under an hour, 1-4 hours, 4-24 hours and over a day,
    selected by resolution time. Still-open faults are counted
    apart so a growing backlog cannot hide inside a fast median.
    """
    repair_window = period_bounds(repair_start, repair_end)
    rows = conn.execute(
        "SELECT CASE WHEN repair < 60 THEN 'under_1h'"
        " WHEN repair < 240 THEN '1_to_4h'"
        " WHEN repair < 1440 THEN '4_to_24h' ELSE 'over_24h' END AS band,"
        " COUNT(*) AS resolved, COALESCE(SUM(repair), 0) AS repair_minutes,"
        " COALESCE(SUM(severity IN ('high', 'critical')), 0) AS severe"
        " FROM (SELECT severity,"
        " CAST(ROUND((julianday(resolved_at) - julianday(reported_at))"
        " * 1440) AS INTEGER) AS repair FROM faults"
        " WHERE resolved_at >= ? AND resolved_at < ?)"
        " GROUP BY band", repair_window).fetchall()
    open_row = conn.execute(
        "SELECT COUNT(*) AS open_faults FROM faults rf"
        " WHERE rf.status IN ('open', 'acknowledged', 'in_progress')"
        " AND rf.reported_at >= ? AND rf.reported_at < ?",
        repair_window).fetchone()
    found = {str(r["band"]): dict(r) for r in rows}
    total_resolved = sum(as_int(r, "resolved") for r in found.values())
    repair_rows: list[Record] = []
    for label in ("under_1h", "1_to_4h", "4_to_24h", "over_24h"):
        cell = found.get(label, {"resolved": 0, "repair_minutes": 0,
                                 "severe": 0})
        repair_rows.append({
            "band": label, "resolved": as_int(cell, "resolved"),
            "repair_minutes": as_int(cell, "repair_minutes"),
            "severe": as_int(cell, "severe"),
            "share_permille": permille_of(as_int(cell, "resolved"),
                                          total_resolved),
            "mean_repair_milli_minutes": average_milli(
                as_int(cell, "repair_minutes"), as_int(cell, "resolved"),
            ) if cell["resolved"] else 0})
    return {
        "period": period_pair(repair_start, repair_end), "bands": repair_rows,
        "resolved": total_resolved,
        "open_faults": int(open_row["open_faults"]),
        "repair_minutes": sum(as_int(r, "repair_minutes") for r in repair_rows),
    }


def code_recurrence(conn: sqlite3.Connection, code_start: date,
                    code_end: date, *, limit: int = 20) -> Record:
    """Fault codes that keep coming back, across the whole network.

    A code seen on many charge points points at firmware or a batch
    defect; a code seen repeatedly on one point points at that unit.
    Both counts are reported so the two patterns separate.
    """
    common.validate_limit(limit, maximum=263)
    code_window = period_bounds(code_start, code_end)
    code_source = conn.execute(
        "SELECT cf.code AS code, COUNT(*) AS faults,"
        " COUNT(DISTINCT cf.charge_point_id) AS charge_points,"
        " COALESCE(SUM(cf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(cf.status IN ('open', 'acknowledged', 'in_progress')), 0)"
        " AS open_faults, MIN(cf.reported_at) AS first_reported_at,"
        " MAX(cf.reported_at) AS last_reported_at"
        " FROM faults cf WHERE cf.reported_at >= ? AND cf.reported_at < ?"
        " GROUP BY cf.code ORDER BY faults DESC, cf.code",
        code_window).fetchall()
    code_rows: list[Record] = []
    for row in code_source[:limit]:
        entry = typed_row(row, ints=("faults", "charge_points", "severe",
                                     "open_faults"),
                          strs=("code",))
        entry["first_reported_at"] = row["first_reported_at"]
        entry["last_reported_at"] = row["last_reported_at"] or row["first_reported_at"]
        entry["repeat"] = as_int(entry, "faults") > 1
        entry["faults_per_point_milli"] = average_milli(
            as_int(entry, "faults"), as_int(entry, "charge_points"))
        code_rows.append(entry)
    return {
        "period": period_pair(code_start, code_end), "codes": code_rows,
        "code_total": len(code_source), "truncated": len(code_source) > limit,
        "recurring_codes": sum(1 for r in code_rows if r["repeat"]),
        "faults": sum(as_int(r, "faults") for r in code_rows),
    }


def source_severity_matrix(conn: sqlite3.Connection, srcmx_start: date,
                           srcmx_end: date) -> Record:
    """Faults by reporting source and severity, open weight beside.

    Telemetry finding only low faults while customers find the
    critical ones means monitoring misses what drivers hit; the
    matrix separates discovery channel from defect weight.
    """
    srcmx_bounds = period_bounds(srcmx_start, srcmx_end)
    srcmx_source = conn.execute(
        "SELECT fmx.source AS source, COUNT(*) AS faults,"
        " COALESCE(SUM(fmx.severity = 'low'), 0) AS low,"
        " COALESCE(SUM(fmx.severity = 'medium'), 0) AS medium,"
        " COALESCE(SUM(fmx.severity = 'high'), 0) AS high,"
        " COALESCE(SUM(fmx.severity = 'critical'), 0) AS critical,"
        " COALESCE(SUM(fmx.status IN ('open', 'acknowledged', 'in_progress')), 0)"
        " AS open_faults, COUNT(DISTINCT fmx.charge_point_id) AS charge_points"
        " FROM faults fmx WHERE fmx.reported_at >= ? AND fmx.reported_at < ?"
        " GROUP BY fmx.source", srcmx_bounds).fetchall()
    srcmx_found = {str(r["source"]): r for r in srcmx_source}
    srcmx_total = sum(int(r["faults"]) for r in srcmx_source)
    srcmx_rows: list[Record] = []
    for srcmx_label in ("telemetry", "customer", "operator", "inspection"):
        srcmx_row = srcmx_found.get(srcmx_label)
        if srcmx_row is None:
            srcmx_rows.append({
                "source": srcmx_label, "faults": 0, "low": 0, "medium": 0,
                "high": 0, "critical": 0, "open_faults": 0,
                "charge_points": 0, "severe_permille": 0, "share_permille": 0})
        else:
            srcmx_entry = typed_row(
                srcmx_row, ints=("faults", "low", "medium", "high",
                                  "critical", "open_faults", "charge_points"), strs=("source",))
            srcmx_count = as_int(srcmx_entry, "faults")
            srcmx_severe = (as_int(srcmx_entry, "high")
                             + as_int(srcmx_entry, "critical"))
            srcmx_entry["share_permille"] = permille_of(srcmx_count, srcmx_total)
            srcmx_entry["severe_permille"] = permille_of(srcmx_severe, srcmx_count)
            srcmx_rows.append(srcmx_entry)
    return {
        "period": period_pair(srcmx_start, srcmx_end), "sources": srcmx_rows,
        "faults": srcmx_total,
        **common.totals_of(srcmx_rows, ("low", "medium", "high", "critical",
                                         "open_faults")),
    }
