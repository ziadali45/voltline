"""Network read models: heartbeat staleness, firmware, heatmaps.

Heartbeat age is exact minutes from the stored timestamp; a charge
point that has never heartbeated is its own tier, not age zero.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, period_pair
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds

_STALE_TIERS = ("fresh", "aging", "stale", "silent", "never")
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday")


def heartbeat_staleness(conn: sqlite3.Connection, moment: datetime,
                        stale_minutes: int = 30) -> Record:
    """Charge points by heartbeat age: fresh, aging, stale, silent.

    Fresh is within ``stale_minutes``, aging within four times that,
    stale within a day and silent beyond; never-heartbeated units are
    listed separately. Future heartbeats count as fresh but are
    tallied, since they mean a clock problem somewhere.
    """
    if not 1 <= stale_minutes <= 360:
        raise ValidationError(
            "stale minutes must be between 1 and 360", code="bad_threshold")
    rows = conn.execute(
        "SELECT cp.id AS charge_point_id, cp.serial AS serial,"
        " cp.status AS status, cp.firmware_version AS firmware_version,"
        " cp.last_heartbeat_at AS last_heartbeat_at, si.code AS site_code"
        " FROM charge_points cp JOIN sites si ON si.id = cp.site_id"
        " ORDER BY si.code, cp.serial").fetchall()
    tiers = dict.fromkeys(_STALE_TIERS, 0)
    by_status: dict[str, int] = {}
    attention = []
    future_heartbeats = 0
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
        stamp = row["last_heartbeat_at"]
        if stamp is None:
            tier, age_minutes = "never", None
        else:
            age_minutes = int((moment - parse_ts(str(stamp))).total_seconds()) // 60
            if age_minutes < 0:
                future_heartbeats += 1
            if age_minutes <= stale_minutes:
                tier = "fresh"
            elif age_minutes <= stale_minutes * 4:
                tier = "aging"
            elif age_minutes <= 1440:
                tier = "stale"
            else:
                tier = "silent"
        tiers[tier] += 1
        if tier != "fresh":
            attention.append({
                "charge_point_id": int(row["charge_point_id"]),
                "serial": row["serial"], "site_code": row["site_code"],
                "status": row["status"], "tier": tier, "age_minutes": age_minutes,
                "last_heartbeat_at": stamp})
    rank = {"silent": 0, "never": 1, "stale": 2, "aging": 3}
    attention.sort(key=lambda item: (rank[str(item["tier"])],
                                     -(item["age_minutes"] or 0)))
    return {
        "at": format_ts(moment), "stale_minutes": stale_minutes,
        "charge_points": len(rows), "future_heartbeats": future_heartbeats,
        "tiers": [{"tier": label, "charge_points": tiers[label]}
                  for label in _STALE_TIERS],
        "by_status": by_status, "attention": attention,
    }


def firmware_compliance(conn: sqlite3.Connection, target_version: str) -> Record:
    """How much of the fleet runs a target firmware version.

    Decommissioned charge points are excluded from the denominator
    and counted separately; a missing version reads as ``unknown``
    rather than being folded into any real version.
    """
    target = target_version.strip()
    if not target:
        raise ValidationError("target version must not be blank", code="blank_value")
    rows = conn.execute(
        "SELECT point.id AS charge_point_id, point.serial AS serial,"
        " point.status AS status, point.firmware_version AS firmware_version,"
        " site.code AS site_code FROM charge_points point"
        " JOIN sites site ON site.id = point.site_id"
        " WHERE point.status != 'decommissioned'"
        " ORDER BY point.firmware_version, site.code, point.serial").fetchall()
    excluded = conn.execute(
        "SELECT COUNT(*) AS n FROM charge_points"
        " WHERE status = 'decommissioned'").fetchone()
    versions: dict[str, Record] = {}
    version_sites: dict[str, set[str]] = {}
    firmware_by_status: dict[str, int] = {}
    noncompliant = []
    compliant = 0
    for row in rows:
        version = str(row["firmware_version"]) if row["firmware_version"] else "unknown"
        entry = versions.setdefault(version, {
            "version": version, "charge_points": 0,
            "compliant": version == target})
        entry["charge_points"] = as_int(entry, "charge_points") + 1
        version_sites.setdefault(version, set()).add(str(row["site_code"]))
        status_key = str(row["status"])
        firmware_by_status[status_key] = firmware_by_status.get(status_key, 0) + 1
        if version == target:
            compliant += 1
        else:
            noncompliant.append({
                "charge_point_id": int(row["charge_point_id"]), "serial": row["serial"],
                "site_code": row["site_code"],
                "status": row["status"], "firmware_version": row["firmware_version"]})
    for version, entry in versions.items():
        entry["site_codes"] = sorted(version_sites[version])
    ordered_versions = sorted(
        versions.values(),
        key=lambda item: (not item["compliant"],
                          -as_int(item, "charge_points"), str(item["version"])))
    return {
        "target_version": target, "eligible_charge_points": len(rows),
        "compliant": compliant, "noncompliant": len(noncompliant),
        "compliance_permille": round_ratio(compliant * 1000, len(rows)) if rows else 0,
        "excluded_decommissioned": int(excluded["n"]),
        "by_status": firmware_by_status, "versions": ordered_versions,
        "noncompliant_charge_points": noncompliant,
    }


def connector_heatmap(conn: sqlite3.Connection, heat_start: date,
                      heat_end: date) -> Record:
    """Completed charging cells by weekday and start hour.

    Only active cells are listed; weekday totals always carry all
    seven days. The peak cell is greatest energy, earliest weekday
    then hour on a tie.
    """
    heat_bounds = period_bounds(heat_start, heat_end)
    rows = conn.execute(
        "SELECT CAST(strftime('%w', started_at) AS INTEGER) AS dow,"
        " CAST(strftime('%H', started_at) AS INTEGER) AS hour,"
        " COUNT(*) AS sessions, COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(idle_minutes), 0) AS idle_minutes FROM sessions"
        " WHERE status = 'completed' AND ended_at >= ? AND ended_at < ?"  # ended in period
        " GROUP BY dow, hour", heat_bounds).fetchall()
    total_energy = sum(int(row["energy_mwh"]) for row in rows)
    cells: list[Record] = []
    weekday_totals = [{"weekday": day, "weekday_name": _WEEKDAYS[day],
                       "sessions": 0, "energy_mwh": 0, "revenue_cents": 0}
                      for day in range(7)]
    for row in rows:
        weekday = (int(row["dow"]) + 6) % 7
        cell: Record = {
            "weekday": weekday, "weekday_name": _WEEKDAYS[weekday],
            "hour": int(row["hour"]), "sessions": int(row["sessions"]),
            "energy_mwh": int(row["energy_mwh"]), "revenue_cents": int(row["revenue_cents"]),
            "idle_minutes": int(row["idle_minutes"]),
            "energy_share_permille": round_ratio(int(row["energy_mwh"]) * 1000,
                                                 total_energy) if total_energy else 0}
        cells.append(cell)
        totals = weekday_totals[weekday]
        totals["sessions"] = as_int(totals, "sessions") + as_int(cell, "sessions")
        totals["energy_mwh"] = as_int(totals, "energy_mwh") + as_int(cell, "energy_mwh")
        totals["revenue_cents"] = (
            as_int(totals, "revenue_cents") + as_int(cell, "revenue_cents"))
    cells.sort(key=lambda cell: (as_int(cell, "weekday"), as_int(cell, "hour")))
    peak = min(cells, key=lambda cell: (-as_int(cell, "energy_mwh"),
                                        as_int(cell, "weekday"),
                                        as_int(cell, "hour")), default=None)
    return {
        "period": period_pair(heat_start, heat_end), "cells": cells,
        "active_cells": len(cells), "weekday_totals": weekday_totals,
        "sessions": sum(as_int(cell, "sessions") for cell in cells),
        "energy_mwh": total_energy, "revenue_cents": sum(
            as_int(cell, "revenue_cents") for cell in cells),
        "peak_cell": peak,
    }
