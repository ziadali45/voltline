"""Charging quality: completion funnel, external ids, site energy, idle fees."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, count_by, period_pair, permille_of, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def completion_funnel(conn: sqlite3.Connection, funnel_start: date,
                      funnel_end: date) -> Record:
    """Sessions started in period, by outcome and linkage.

    Completion share is completed over started. Linkage counts show
    how many started sessions carry a customer, vehicle, roaming
    partner, reservation or external id, so missing attribution is
    visible next to the outcomes it affects.
    """
    bounds = period_bounds(funnel_start, funnel_end)
    funnel_rows = conn.execute(
        "SELECT status, started_at, ended_at, energy_mwh, amount_cents,"
        " customer_id, vehicle_id, roaming_partner_id, reservation_id,"
        " external_id, invoice_id FROM sessions WHERE started_at >= ?"
        " AND started_at < ? ORDER BY id", bounds).fetchall()
    status_counts = count_by(
        (row["status"] for row in funnel_rows),
        ("active", "completed", "cancelled", "faulted"))
    started_total = len(funnel_rows)
    completed_rows = [row for row in funnel_rows
                      if row["status"] == "completed"]
    duration_minutes = sum(
        int((parse_ts(str(row["ended_at"]))
             - parse_ts(str(row["started_at"]))).total_seconds() // 60)
        for row in completed_rows if row["ended_at"])
    linkage = {
        label: sum(1 for row in funnel_rows if row[column] is not None)
        for label, column in (
            ("with_customer", "customer_id"), ("with_vehicle", "vehicle_id"),
            ("with_roaming_partner", "roaming_partner_id"),
            ("with_reservation", "reservation_id"),
            ("with_external_id", "external_id"),
            ("with_invoice", "invoice_id"))}
    return {
        "period": period_pair(funnel_start, funnel_end),
        "started": started_total, "status_counts": status_counts,
        "completion_permille": permille_of(status_counts["completed"], started_total),
        "faulted_permille": permille_of(status_counts["faulted"], started_total),
        "cancelled_permille": permille_of(status_counts["cancelled"], started_total),
        "still_active": status_counts["active"],
        "completed_energy_mwh": sum(int(r["energy_mwh"]) for r in completed_rows),
        "completed_revenue_cents": sum(int(r["amount_cents"]) for r in completed_rows),
        "average_completed_duration_milli_minutes": (
            average_milli(duration_minutes, len(completed_rows))
            if completed_rows else 0),
        "linkage": linkage,
        "linkage_permille": {label: permille_of(count, started_total)
                             for label, count in linkage.items()},
        "basis": "sessions by started_at in period",
    }


def external_id_audit(conn: sqlite3.Connection, audit_start: date,
                      audit_end: date, limit: int = 20) -> Record:
    """External-id coverage and case-insensitive duplicates.

    Roaming sessions should always carry the partner's external id;
    exact duplicates are refused by the unique constraint, but ids
    differing only by case can coexist and confuse reconciliation,
    so those groups are named with their session ids.
    """
    validate_limit(limit, maximum=152)
    audit_bounds = period_bounds(audit_start, audit_end)
    audit_rows = conn.execute(
        "SELECT audit_session.id AS session_id, audit_session.external_id AS external_id,"
        " audit_session.roaming_partner_id AS partner_id,"
        " partner.name AS partner_name, audit_session.ended_at AS ended_at"
        " FROM sessions audit_session"
        " LEFT JOIN roaming_partners partner"
        " ON partner.id = audit_session.roaming_partner_id"
        " WHERE audit_session.status = 'completed'"
        " AND audit_session.ended_at >= ? AND audit_session.ended_at < ?"
        " ORDER BY audit_session.id", audit_bounds).fetchall()
    with_external = [row for row in audit_rows if row["external_id"]]
    partner_rows = [row for row in audit_rows if row["partner_id"]]
    partner_missing = [int(audit_row["session_id"]) for audit_row in partner_rows
                       if not audit_row["external_id"]]
    folded: dict[str, list[int]] = {}
    for audit_row in with_external:
        folded.setdefault(str(audit_row["external_id"]).lower(),
                          []).append(int(audit_row["session_id"]))
    duplicate_groups = [{
        "folded_external_id": folded_id, "sessions": len(session_ids),
        "session_ids": sorted(session_ids),
    } for folded_id, session_ids in sorted(folded.items())
        if len(session_ids) > 1]
    length_buckets = count_by(
        ("short" if len(str(row["external_id"])) < 4 else
         "medium" if len(str(row["external_id"])) <= 16 else "long"
         for row in with_external), ("short", "medium", "long"))
    total = len(audit_rows)
    return {
        "period": period_pair(audit_start, audit_end), "completed_sessions": total,
        "with_external_id": len(with_external),
        "missing_external_id": total - len(with_external),
        "external_coverage_permille": permille_of(len(with_external), total),
        "partner_sessions": len(partner_rows),
        "partner_missing_external_id": len(partner_missing),
        "partner_missing_session_ids": partner_missing[:limit],
        "case_duplicate_groups": duplicate_groups[:limit],
        "case_duplicate_group_count": len(duplicate_groups),
        "length_buckets": length_buckets,
        "clean": not partner_missing and not duplicate_groups,
        "limit": limit,
        "truncated": len(partner_missing) > limit
        or len(duplicate_groups) > limit,
        "basis": "completed sessions by ended_at; ids case-folded",
    }


def energy_by_site(conn: sqlite3.Connection, site_start: date,
                   site_end: date, limit: int = 20) -> Record:
    """Completed charging per site, with share of fleet energy.

    Sites with no completed sessions still appear with zero energy,
    so a silent site is distinguishable from a missing one. Energy
    per connector divides by every plug installed at the site.
    """
    validate_limit(limit, maximum=140)
    bounds = period_bounds(site_start, site_end)
    site_rows = conn.execute(
        "SELECT depot.id AS site_id, depot.code AS site_code, depot.name AS site_name,"
        " depot.city AS city, depot.status AS site_status, depot.grid_capacity_kw,"
        " COUNT(DISTINCT unit.id) AS charge_points,"
        " COUNT(DISTINCT plug.id) AS connectors,"
        " COUNT(site_session.id) AS sessions,"
        " COALESCE(SUM(site_session.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(site_session.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(CAST(ROUND((julianday(site_session.ended_at)"
        "   - julianday(site_session.started_at)) * 1440) AS INTEGER)), 0)"
        "   AS duration_minutes,"
        " COUNT(DISTINCT site_session.customer_id) AS customers,"
        " COUNT(DISTINCT site_session.connector_id) AS active_connectors"
        " FROM sites depot LEFT JOIN charge_points unit ON unit.site_id = depot.id"
        " LEFT JOIN connectors plug ON plug.charge_point_id = unit.id"
        " LEFT JOIN sessions site_session ON site_session.connector_id = plug.id"
        " AND site_session.status = 'completed'"
        " AND site_session.ended_at >= ? AND site_session.ended_at < ?"
        " GROUP BY depot.id ORDER BY depot.id", bounds).fetchall()
    site_entries: list[Record] = []
    total_energy = sum(int(row["energy_mwh"]) for row in site_rows)
    for site_row in site_rows:
        connectors = int(site_row["connectors"])
        energy = int(site_row["energy_mwh"])
        site_entries.append({
            "site_id": site_row["site_id"], "city": site_row["city"],
            "site_code": site_row["site_code"], "site_name": site_row["site_name"],
            "site_status": site_row["site_status"], "connectors": connectors,
            "grid_capacity_kw": site_row["grid_capacity_kw"],
            "charge_points": site_row["charge_points"], "sessions": site_row["sessions"],
            "active_connectors": site_row["active_connectors"],
            "energy_mwh": energy, "revenue_cents": site_row["revenue_cents"],
            "duration_minutes": site_row["duration_minutes"], "customers": site_row["customers"],
            "energy_share_permille": permille_of(energy, total_energy),
            "energy_per_connector_mwh": (round_ratio(energy, connectors)
                                         if connectors else 0),
            "revenue_per_session_cents": (
                round_ratio(int(site_row["revenue_cents"]),
                            int(site_row["sessions"]))
                if int(site_row["sessions"]) else 0)})
    site_entries.sort(key=lambda e: (-as_int(e, "energy_mwh"), as_int(e, "site_id")))
    return {
        "period": period_pair(site_start, site_end),
        "sites": site_entries[:limit], "site_count": len(site_entries),
        "sites_with_sessions": sum(1 for site_entry in site_entries
                                   if as_int(site_entry, "sessions")),
        "sessions": sum(as_int(site_entry, "sessions") for site_entry in site_entries),
        "energy_mwh": total_energy, "revenue_cents": sum(
            as_int(e, "revenue_cents") for e in site_entries),
        "limit": limit, "truncated": len(site_entries) > limit,
        "basis": "completed sessions by ended_at; silent sites included",
    }


def idle_fee_simulation(conn: sqlite3.Connection, idle_start: date,
                        idle_end: date, fee_cents_per_minute: int = 20,
                        grace_minutes: int = 10) -> Record:
    """Reprice stored idle minutes under a scenario fee and grace.

    Current-policy fees are recomputed from each session's tariff
    idle fee/grace, exactly as pricing applied them; the scenario
    applies one fee/grace pair to every completed session. This is
    a scenario calculator over stored idle minutes, not a forecast
    of how drivers would change behaviour.
    """
    if fee_cents_per_minute not in range(10_001):
        raise ValidationError(
            "idle fee must be 0 to 10000 cents", code="bad_idle_fee")
    if grace_minutes not in range(1441):
        raise ValidationError(
            "idle grace must be 0 to 1440 minutes", code="bad_idle_grace")
    bounds = period_bounds(idle_start, idle_end)
    idle_rows = conn.execute(
        "SELECT idle_session.id AS session_id,"
        " idle_session.idle_minutes AS idle_minutes, idle_session.amount_cents,"
        " tariff.id AS tariff_id, tariff.name AS tariff_name,"
        " tariff.idle_fee_cents_per_min AS tariff_fee,"
        " tariff.idle_grace_min AS tariff_grace"
        " FROM sessions idle_session JOIN tariffs tariff"
        " ON tariff.id = idle_session.tariff_id"
        " WHERE idle_session.status = 'completed'"
        " AND idle_session.ended_at >= ? AND idle_session.ended_at < ?"
        " ORDER BY idle_session.id", bounds).fetchall()  # idle rows
    current_total = 0
    scenario_total = 0
    affected = 0
    idle_total = 0
    max_idle = 0
    buckets = {"no_idle": 0, "within_grace": 0, "billable": 0}
    by_tariff: dict[int, Record] = {}
    for idle_row in idle_rows:
        idle = int(idle_row["idle_minutes"])
        idle_total += idle
        max_idle = max(max_idle, idle)
        current_fee = (max(0, idle - int(idle_row["tariff_grace"]))
                       * int(idle_row["tariff_fee"]))
        scenario_fee = max(0, idle - grace_minutes) * fee_cents_per_minute
        current_total += current_fee
        scenario_total += scenario_fee
        if scenario_fee:
            affected += 1
            buckets["billable"] += 1
        elif idle:
            buckets["within_grace"] += 1
        else:
            buckets["no_idle"] += 1
        tariff_entry = by_tariff.setdefault(int(idle_row["tariff_id"]), {
            "tariff_id": idle_row["tariff_id"],
            "tariff_name": idle_row["tariff_name"], "sessions": 0,
            "idle_minutes": 0, "current_fee_cents": 0,
            "scenario_fee_cents": 0})
        tariff_entry["sessions"] = as_int(tariff_entry, "sessions") + 1
        tariff_entry["idle_minutes"] = as_int(tariff_entry, "idle_minutes") + idle
        tariff_entry["current_fee_cents"] = (
            as_int(tariff_entry, "current_fee_cents") + current_fee)
        tariff_entry["scenario_fee_cents"] = (
            as_int(tariff_entry, "scenario_fee_cents") + scenario_fee)
    sessions = len(idle_rows)
    return {
        "period": period_pair(idle_start, idle_end),
        "scenario_fee_cents_per_minute": fee_cents_per_minute,
        "scenario_grace_minutes": grace_minutes,
        "sessions": sessions, "idle_minutes": idle_total,
        "average_idle_milli_minutes": (average_milli(idle_total, sessions)
                                       if sessions else 0),
        "max_idle_minutes": max_idle, "buckets": buckets,
        "affected_sessions": affected,
        "current_idle_fee_cents": current_total,
        "scenario_idle_fee_cents": scenario_total,
        "delta_cents": scenario_total - current_total,
        "by_tariff": sorted(by_tariff.values(),
                            key=lambda entry: as_int(entry, "tariff_id")),
        "basis": "stored idle minutes repriced; behaviour not modelled",
    }
