"""Network quality: connector downtime, firmware mix, asset age."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, bump, count_by, period_pair, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def connector_downtime(
    conn: sqlite3.Connection, downtime_start: date, downtime_end: date, limit: int = 21
) -> Record:
    """Fault downtime per connector, intervals merged before summing.

    A connector fault downs that plug; a charge-point fault with no
    connector downs every plug on the point. Unresolved faults run
    to the period end. Overlapping faults on one plug are merged so
    availability can never go negative from double counting.
    """
    validate_limit(limit, maximum=151)
    bounds = period_bounds(downtime_start, downtime_end)
    period_minutes = int((parse_ts(bounds[1]) - parse_ts(bounds[0])).total_seconds() // 60)
    downtime_rows = conn.execute(
        "SELECT plug.id AS connector_id, plug.label AS label,"
        " plug.standard AS standard, plug.status AS connector_status,"
        " unit.serial AS serial, depot.code AS site_code,"
        " defect.id AS fault_id, defect.reported_at AS reported_at,"
        " defect.resolved_at AS resolved_at, defect.severity AS severity,"
        " defect.connector_id AS fault_connector_id"
        " FROM connectors plug JOIN charge_points unit"
        " ON unit.id = plug.charge_point_id JOIN sites depot"
        " ON depot.id = unit.site_id"
        " LEFT JOIN faults defect ON defect.reported_at < ?"
        " AND (defect.resolved_at IS NULL OR defect.resolved_at > ?)"
        " AND (defect.connector_id = plug.id"
        "   OR (defect.connector_id IS NULL"
        "       AND defect.charge_point_id = plug.charge_point_id))"
        " ORDER BY plug.id, defect.reported_at, defect.id",
        (bounds[1], bounds[0]),
    ).fetchall()
    plugs: dict[int, Record] = {}
    intervals: dict[int, list[tuple[datetime, datetime]]] = {}
    for downtime_row in downtime_rows:
        plug_id = int(downtime_row["connector_id"])
        plugs.setdefault(
            plug_id,
            {
                "connector_id": plug_id,
                "label": downtime_row["label"],
                "standard": downtime_row["standard"],
                "connector_status": downtime_row["connector_status"],
                "serial": downtime_row["serial"],
                "site_code": downtime_row["site_code"],
                "faults": 0,
                "connector_faults": 0,
                "charge_point_faults": 0,
                "open_faults": 0,
            },
        )
        if downtime_row["fault_id"] is None:
            continue  # plug with no overlapping fault
        plug_entry = plugs[plug_id]
        bump(plug_entry, "faults")
        scope_key = (
            "connector_faults" if downtime_row["fault_connector_id"] else "charge_point_faults"
        )
        plug_entry[scope_key] = as_int(plug_entry, scope_key) + 1
        if downtime_row["resolved_at"] is None:
            bump(plug_entry, "open_faults")
        fault_start = max(parse_ts(str(downtime_row["reported_at"])), parse_ts(bounds[0]))
        fault_end = min(
            parse_ts(str(downtime_row["resolved_at"]))
            if downtime_row["resolved_at"]
            else parse_ts(bounds[1]),
            parse_ts(bounds[1]),
        )
        if fault_end > fault_start:
            intervals.setdefault(plug_id, []).append((fault_start, fault_end))
    downtime_ordered: list[Record] = []
    for plug_id, plug_entry in plugs.items():
        downtime_minutes_total = 0
        merged_until: datetime | None = None
        for interval_start, interval_end in sorted(intervals.get(plug_id, [])):
            overlap_start = max(interval_start, merged_until or interval_start)
            if interval_end > overlap_start:
                downtime_minutes_total += int((interval_end - overlap_start).total_seconds() // 60)
                merged_until = interval_end
        downtime_ordered.append(
            {
                **plug_entry,
                "downtime_minutes": downtime_minutes_total,
                "period_minutes": period_minutes,
                "availability_permille": round_ratio(
                    (period_minutes - downtime_minutes_total) * 1000, period_minutes
                ),
            }
        )
    downtime_ordered.sort(
        key=lambda plug_entry: (
            -as_int(plug_entry, "downtime_minutes"),
            as_int(plug_entry, "connector_id"),
        )
    )
    return {
        "period": period_pair(downtime_start, downtime_end),
        "connectors": downtime_ordered[:limit],
        "connector_count": len(downtime_ordered),
        "connectors_with_downtime": sum(
            1 for plug_entry in downtime_ordered if as_int(plug_entry, "downtime_minutes")
        ),
        "total_downtime_minutes": sum(
            as_int(plug_entry, "downtime_minutes") for plug_entry in downtime_ordered
        ),
        "limit": limit,
        "truncated": len(downtime_ordered) > limit,
        "basis": "fault intervals merged; point faults down every plug",
    }


def firmware_distribution(conn: sqlite3.Connection, limit: int = 22) -> Record:
    """Charge points grouped by firmware version, unknowns named.

    Each version carries its fleet share, vendor/model spread, status
    mix, oldest install and how many points have ever heartbeat, so a
    rollout target can be judged against what is actually deployed.
    """
    validate_limit(limit, maximum=137)
    firmware_rows = conn.execute(
        "SELECT COALESCE(firmware_version, 'unknown') AS version,"
        " COALESCE(vendor, 'unknown') AS vendor,"
        " COALESCE(model, 'unknown') AS model, status,"
        " installed_on, last_heartbeat_at FROM charge_points"
        " ORDER BY version, id"
    ).fetchall()
    firmware_versions: dict[str, Record] = {}
    for firmware_row in firmware_rows:
        version = str(firmware_row["version"])
        version_entry = firmware_versions.setdefault(
            version,
            {
                "firmware_version": version,
                "charge_points": 0,
                "vendors": {},
                "models": {},
                "statuses": {},
                "oldest_installed_on": None,
                "with_heartbeat": 0,
                "without_heartbeat": 0,
            },
        )
        bump(version_entry, "charge_points")
        for tally_key, row_key in (
            ("vendors", "vendor"),
            ("models", "model"),
            ("statuses", "status"),
        ):
            tally = version_entry[tally_key]
            if not isinstance(tally, dict):
                raise ValidationError("firmware tally malformed", code="bad_tally")
            label = str(firmware_row[row_key])
            tally[label] = int(tally.get(label, 0)) + 1
        installed = firmware_row["installed_on"]
        if installed and (
            version_entry["oldest_installed_on"] is None
            or str(installed) < str(version_entry["oldest_installed_on"])
        ):
            version_entry["oldest_installed_on"] = installed
        heartbeat_key = (
            "with_heartbeat" if firmware_row["last_heartbeat_at"] else "without_heartbeat"
        )
        version_entry[heartbeat_key] = as_int(version_entry, heartbeat_key) + 1
    fleet_total = len(firmware_rows)
    firmware_ordered = sorted(
        firmware_versions.values(),
        key=lambda version_entry: (
            -as_int(version_entry, "charge_points"),
            str(version_entry["firmware_version"]),
        ),
    )
    for version_entry in firmware_ordered:
        version_entry["share_permille"] = (
            round_ratio(as_int(version_entry, "charge_points") * 1000, fleet_total)
            if fleet_total
            else 0
        )
        version_entry["vendor_count"] = len(version_entry["vendors"])  # type: ignore[arg-type]
        version_entry["model_count"] = len(version_entry["models"])  # type: ignore[arg-type]
    known = [
        version_entry
        for version_entry in firmware_ordered
        if version_entry["firmware_version"] != "unknown"
    ]
    return {
        "versions": firmware_ordered[:limit],
        "version_count": len(firmware_ordered),
        "known_versions": len(known),
        "charge_points": fleet_total,
        "unknown_firmware": sum(
            as_int(version_entry, "charge_points")
            for version_entry in firmware_ordered
            if version_entry["firmware_version"] == "unknown"
        ),
        "largest_version": firmware_ordered[0]["firmware_version"] if firmware_ordered else None,
        "limit": limit,
        "truncated": len(firmware_ordered) > limit,
    }


_AGE_BUCKETS = ("under_1y", "1_3y", "3_5y", "5y_plus", "unknown")


def age_days_on(today: date, installed: object) -> int | None:
    """Whole days from an installed_on value, None when undated."""
    if not installed:
        return None
    return (today - date.fromisoformat(str(installed))).days


def _age_bucket(age_days: int | None) -> str:
    if age_days is None:
        return "unknown"
    if age_days < 365:
        return "under_1y"
    if age_days < 3 * 365:
        return "1_3y"
    if age_days < 5 * 365:
        return "3_5y"
    return "5y_plus"


def asset_age_profile(conn: sqlite3.Connection, today: date, limit: int = 23) -> Record:
    """Installed-age buckets plus the oldest charge points by name.

    Age is whole days from ``installed_on`` to ``today``; points with
    no install date are bucketed unknown rather than aged from their
    creation row. Vendor averages use milli-days over dated points.
    """
    validate_limit(limit, maximum=139)
    age_rows = conn.execute(
        "SELECT aged.id AS charge_point_id, aged.serial AS serial,"
        " aged.vendor AS vendor, aged.model AS model,"
        " aged.status AS status, aged.installed_on AS installed_on,"
        " aged.firmware_version AS firmware_version, depot.code AS site_code,"
        " (SELECT COUNT(*) FROM faults age_defect"
        "   WHERE age_defect.charge_point_id = aged.id"
        "   AND age_defect.status IN ('open', 'acknowledged', 'in_progress')) AS open_faults,"
        " (SELECT COUNT(*) FROM sessions age_charging"
        "   JOIN connectors age_plug ON age_plug.id = age_charging.connector_id"
        "   WHERE age_plug.charge_point_id = aged.id"
        "   AND age_charging.status = 'completed') AS completed_sessions"
        " FROM charge_points aged JOIN sites depot"
        " ON depot.id = aged.site_id ORDER BY aged.id"
    ).fetchall()
    assets: list[Record] = []
    vendor_ages: dict[str, list[int]] = {}
    for age_row in age_rows:
        installed = age_row["installed_on"]
        age_days = age_days_on(today, installed)
        vendor = str(age_row["vendor"] or "unknown")
        if age_days is not None:
            vendor_ages.setdefault(vendor, []).append(age_days)
        assets.append(
            {
                "charge_point_id": age_row["charge_point_id"],
                "serial": age_row["serial"],
                "vendor": vendor,
                "model": age_row["model"],
                "status": age_row["status"],
                "site_code": age_row["site_code"],
                "firmware_version": age_row["firmware_version"],
                "installed_on": installed,
                "age_days": age_days,
                "age_bucket": _age_bucket(age_days),
                "open_faults": age_row["open_faults"],
                "completed_sessions": age_row["completed_sessions"],
            }
        )
    dated = [entry for entry in assets if entry["age_days"] is not None]
    oldest = sorted(
        dated,
        key=lambda aged_entry: (
            -as_int(aged_entry, "age_days"),
            as_int(aged_entry, "charge_point_id"),
        ),
    )
    return {
        "as_of": today.isoformat(),
        "charge_points": len(assets),
        "dated": len(dated),
        "unknown_installed": len(assets) - len(dated),
        "bucket_counts": count_by((entry["age_bucket"] for entry in assets), _AGE_BUCKETS),
        "average_age_milli_days": average_milli(
            sum(as_int(entry, "age_days") for entry in dated), len(dated)
        ),
        "vendor_average_age_milli_days": {
            vendor: average_milli(sum(ages), len(ages))
            for vendor, ages in sorted(vendor_ages.items())
        },
        "oldest": oldest[:limit],
        "limit": limit,
        "truncated": len(oldest) > limit,
    }
