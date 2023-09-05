"""Asset quality: standard utilisation, replacement scoring, capacity."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import as_int, period_pair, validate_limit
from voltline.domain.network_quality import age_days_on
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import UTC, format_ts, parse_ts, period_bounds


def utilisation_by_standard(conn: sqlite3.Connection, util_start: date,
                            util_end: date) -> Record:
    """Completed charging split by connector standard.

    Utilisation is plugged duration over connector-minutes available
    in the period (every plug of that standard, whole period), so a
    standard with many idle plugs reads low even with busy sessions.
    Average power is energy over plugged duration.
    """
    bounds = period_bounds(util_start, util_end)
    period_minutes = (util_end - util_start).days * 1440 + 1440
    util_rows = conn.execute(
        "SELECT plug.standard AS standard, plug.id AS connector_id,"
        " charging.id AS session_id, charging.started_at AS started_at,"
        " charging.ended_at AS ended_at, charging.energy_mwh AS energy_mwh,"
        " charging.amount_cents AS amount_cents"
        " FROM connectors plug LEFT JOIN sessions charging"
        " ON charging.connector_id = plug.id"
        " AND charging.status = 'completed'"
        " AND charging.ended_at >= ? AND charging.ended_at < ?"
        " ORDER BY plug.standard, plug.id, charging.id", bounds).fetchall()
    standards: dict[str, Record] = {}
    seen_plugs: dict[str, set[int]] = {}
    for util_row in util_rows:
        standard = str(util_row["standard"])
        standard_entry = standards.setdefault(standard, {
            "standard": standard, "connectors": 0, "sessions": 0,
            "energy_mwh": 0, "revenue_cents": 0, "duration_minutes": 0})
        plug_set = seen_plugs.setdefault(standard, set())
        if int(util_row["connector_id"]) not in plug_set:
            plug_set.add(int(util_row["connector_id"]))
            standard_entry["connectors"] = as_int(standard_entry, "connectors") + 1
        if util_row["session_id"] is None:
            continue  # standard with plugs but no completed session
        duration = int((parse_ts(str(util_row["ended_at"]))
                        - parse_ts(str(util_row["started_at"])))
                       .total_seconds() // 60)
        standard_entry["sessions"] = as_int(standard_entry, "sessions") + 1
        standard_entry["energy_mwh"] = (as_int(standard_entry, "energy_mwh")
                               + int(util_row["energy_mwh"]))
        standard_entry["revenue_cents"] = (as_int(standard_entry, "revenue_cents")
                                  + int(util_row["amount_cents"]))
        standard_entry["duration_minutes"] = as_int(standard_entry, "duration_minutes") + duration
    standard_ordered: list[Record] = []
    for standard_entry in standards.values():
        connectors = as_int(standard_entry, "connectors")
        duration = as_int(standard_entry, "duration_minutes")
        energy = as_int(standard_entry, "energy_mwh")
        standard_ordered.append({
            **standard_entry,
            "utilisation_permille": round_ratio(
                duration * 1000, connectors * period_minutes),
            "average_power_milli_kw": (round_ratio(energy * 60, duration * 1000)
                                       if duration else 0),
            "revenue_per_connector_cents": round_ratio(
                as_int(standard_entry, "revenue_cents"), connectors)})
    standard_ordered.sort(key=lambda standard_entry: (-as_int(standard_entry, "energy_mwh"),
                                    str(standard_entry["standard"])))
    return {
        "period": period_pair(util_start, util_end), "period_minutes": period_minutes,
        "standards": standard_ordered,
        "standard_count": len(standard_ordered),
        "connectors": sum(as_int(e, "connectors") for e in standard_ordered),
        "sessions": sum(as_int(e, "sessions") for e in standard_ordered),
        "energy_mwh": sum(as_int(e, "energy_mwh") for e in standard_ordered),
        "basis": "plugged minutes over connector-minutes in period",
    }


def replacement_candidates(conn: sqlite3.Connection, today: date, limit: int = 24) -> Record:
    """Charge points scored for replacement, factors stated.

    Points: age five years or more 40, three to five 25, unknown
    install date 10; an open high/critical fault 30, any other open
    fault 15; no completed session in ninety days 20; faulted or
    offline status 10. Replace at 60, plan at 35, otherwise monitor.
    """
    validate_limit(limit, maximum=141)
    recent_since = format_ts(
        datetime.combine(today - timedelta(days=90),
                         datetime.min.time()).replace(tzinfo=UTC))
    candidate_rows = conn.execute(
        "SELECT candidate.id AS charge_point_id, candidate.serial AS serial,"
        " candidate.vendor AS vendor, candidate.status AS status,"
        " candidate.installed_on AS installed_on,"
        " candidate.firmware_version AS firmware_version, depot.code AS site_code,"
        " (SELECT COUNT(*) FROM faults cand_defect"
        "   WHERE cand_defect.charge_point_id = candidate.id"
        "   AND cand_defect.status IN ('open', 'acknowledged', 'in_progress')) AS open_faults,"
        " (SELECT COUNT(*) FROM faults cand_severe"
        "   WHERE cand_severe.charge_point_id = candidate.id"
        "   AND cand_severe.severity IN ('high', 'critical')"
        "   AND cand_severe.status IN ('open', 'acknowledged', 'in_progress'))"
        "   AS severe_open_faults,"
        " (SELECT COUNT(*) FROM sessions cand_charging"
        "   JOIN connectors cand_plug ON cand_plug.id = cand_charging.connector_id"
        "   WHERE cand_plug.charge_point_id = candidate.id"
        "   AND cand_charging.status = 'completed' AND cand_charging.ended_at >= ?)"
        "   AS recent_sessions"
        " FROM charge_points candidate JOIN sites depot"
        " ON depot.id = candidate.site_id ORDER BY candidate.id",
        (recent_since,)).fetchall()
    replacement_list: list[Record] = []
    for candidate_row in candidate_rows:
        installed = candidate_row["installed_on"]
        age_days = age_days_on(today, installed)
        factors: list[str] = []
        score = 0

        def score_factor(points: int, factor: str,
                 bucket: list[str] = factors) -> None:
            nonlocal score
            score += points
            bucket.append(factor)

        if age_days is None:
            score_factor(10, "unknown_install_date")
        elif age_days >= 5 * 365:
            score_factor(40, "age_5y_plus")
        elif age_days >= 3 * 365:
            score_factor(25, "age_3_5y")
        if int(candidate_row["severe_open_faults"]):
            score_factor(30, "severe_open_fault")
        elif int(candidate_row["open_faults"]):
            score_factor(15, "open_fault")
        if not int(candidate_row["recent_sessions"]):
            score_factor(20, "no_recent_sessions")
        if candidate_row["status"] in ("faulted", "offline"):
            score_factor(10, "faulted_or_offline")
        tier = ("replace" if score >= 60 else
                "plan" if score >= 35 else "monitor")
        replacement_list.append({
            "charge_point_id": candidate_row["charge_point_id"],
            "serial": candidate_row["serial"],
            "vendor": candidate_row["vendor"],
            "status": candidate_row["status"],
            "site_code": candidate_row["site_code"],
            "firmware_version": candidate_row["firmware_version"],
            "installed_on": installed, "age_days": age_days,
            "open_faults": candidate_row["open_faults"],
            "severe_open_faults": candidate_row["severe_open_faults"],
            "recent_sessions": candidate_row["recent_sessions"],
            "score": score, "tier": tier, "factors": factors})
    replacement_list.sort(key=lambda cand_entry: (-as_int(cand_entry, "score"),
                                                  as_int(cand_entry, "charge_point_id")))
    return {
        "as_of": today.isoformat(), "recent_since": recent_since,
        "candidates": replacement_list[:limit],
        "charge_points": len(replacement_list),
        "tier_counts": {tier: sum(1 for entry in replacement_list
                                  if entry["tier"] == tier)
                        for tier in ("replace", "plan", "monitor")},
        "limit": limit, "truncated": len(replacement_list) > limit,
        "basis": "age, open faults, ninety-day use and status points",
    }


def power_capacity_audit(conn: sqlite3.Connection, limit: int = 25) -> Record:
    """Nameplate plug power versus site grid and charge-point caps.

    Oversubscribed means summed connector nameplate exceeds the site
    grid connection; tight is above eighty percent of it. Charge
    points whose plugs exceed the point's own cap are named too,
    since load management must then curtail below nameplate.
    """
    validate_limit(limit, maximum=128)
    site_rows = conn.execute(
        "SELECT depot.id AS site_id, depot.code AS site_code,"
        " depot.name AS site_name, depot.status AS site_status, depot.grid_capacity_kw,"
        " COUNT(DISTINCT site_unit.id) AS charge_points,"
        " COUNT(site_plug.id) AS connectors,"
        " COALESCE(SUM(site_plug.max_power_kw), 0) AS connector_kw,"
        " COALESCE(MAX(site_plug.max_power_kw), 0) AS largest_connector_kw"
        " FROM sites depot LEFT JOIN charge_points site_unit"
        " ON site_unit.site_id = depot.id"
        " LEFT JOIN connectors site_plug ON site_plug.charge_point_id = site_unit.id"
        " GROUP BY depot.id ORDER BY depot.id").fetchall()
    capacity_sites: list[Record] = []
    for site_row in site_rows:
        grid_kw = int(site_row["grid_capacity_kw"])
        connector_kw = int(site_row["connector_kw"])
        ratio = round_ratio(connector_kw * 1000, grid_kw)
        verdict = ("oversubscribed" if connector_kw > grid_kw else
                   "tight" if ratio > 800 else "ok")
        capacity_sites.append({
            "site_id": site_row["site_id"], "site_code": site_row["site_code"],
            "site_name": site_row["site_name"],
            "site_status": site_row["site_status"],
            "grid_capacity_kw": grid_kw,
            "charge_points": site_row["charge_points"],
            "connectors": site_row["connectors"],
            "connector_nameplate_kw": connector_kw,
            "largest_connector_kw": site_row["largest_connector_kw"],
            "headroom_kw": grid_kw - connector_kw,
            "nameplate_ratio_permille": ratio, "verdict": verdict})
    point_rows = conn.execute(
        "SELECT capped.id AS charge_point_id, capped.serial AS serial,"
        " capped.max_power_kw AS point_cap_kw, depot.code AS site_code,"
        " COUNT(capped_plug.id) AS connectors,"
        " COALESCE(SUM(capped_plug.max_power_kw), 0) AS connector_kw"
        " FROM charge_points capped JOIN sites depot"
        " ON depot.id = capped.site_id"
        " LEFT JOIN connectors capped_plug ON capped_plug.charge_point_id = capped.id"
        " GROUP BY capped.id ORDER BY capped.id").fetchall()
    capped_points = [{
        "charge_point_id": point_row["charge_point_id"],
        "serial": point_row["serial"], "site_code": point_row["site_code"],
        "point_cap_kw": point_row["point_cap_kw"],
        "connectors": point_row["connectors"],
        "connector_nameplate_kw": point_row["connector_kw"],
        "excess_kw": int(point_row["connector_kw"])
        - int(point_row["point_cap_kw"]),
    } for point_row in point_rows
        if int(point_row["connector_kw"]) > int(point_row["point_cap_kw"])]
    capacity_sites.sort(key=lambda site_entry: (-as_int(site_entry, "nameplate_ratio_permille"),
                                                as_int(site_entry, "site_id")))
    return {
        "sites": capacity_sites[:limit], "site_count": len(capacity_sites),
        "verdict_counts": {verdict: sum(1 for entry in capacity_sites
                                        if entry["verdict"] == verdict)
                           for verdict in ("oversubscribed", "tight", "ok")},
        "total_grid_kw": sum(as_int(entry, "grid_capacity_kw")
                             for entry in capacity_sites),
        "total_connector_nameplate_kw": sum(
            as_int(entry, "connector_nameplate_kw") for entry in capacity_sites),
        "points_over_own_cap": capped_points,
        "points_over_own_cap_count": len(capped_points),
        "limit": limit, "truncated": len(capacity_sites) > limit,
        "basis": "summed connector nameplate versus grid and point caps",
    }
