"""Campaign schedule: vendor outcomes and rollout horizon."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record


def vendor_outcomes(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Campaign outcomes by charge-point vendor and model family.

    Unknown vendor or model is named as such rather than dropped:
    missing asset data is itself a rollout risk. Success is updated
    over decided targets; open work never dilutes the rate.
    """
    validate_limit(limit, maximum=317)
    vendor_source = conn.execute(
        "SELECT COALESCE(cp.vendor, 'unknown') AS vendor,"
        " COALESCE(cp.model, 'unknown') AS model,"
        " COUNT(DISTINCT cp.id) AS charge_points, COUNT(wv.id) AS targets,"
        " COUNT(DISTINCT wv.campaign_id) AS campaigns,"
        " COUNT(DISTINCT cp.site_id) AS sites,"
        " COALESCE(SUM(wv.status = 'updated'), 0) AS updated_targets,"
        " COALESCE(SUM(wv.status = 'failed'), 0) AS failed_targets,"
        " COALESCE(SUM(wv.status IN ('pending', 'updating')), 0) AS open_targets,"
        " COUNT(DISTINCT wf.target_version) AS target_versions"
        " FROM charge_points cp"
        " LEFT JOIN campaign_targets wv ON wv.charge_point_id = cp.id"
        " LEFT JOIN firmware_campaigns wf ON wf.id = wv.campaign_id"
        " GROUP BY vendor, model"
        " ORDER BY failed_targets DESC, targets DESC, vendor, model").fetchall()
    vendor_outcome_rows: list[Record] = []
    for vendor_row in vendor_source[:limit]:
        vendor_entry = typed_row(
            vendor_row, ints=("charge_points", "targets", "campaigns", "sites",
                              "target_versions", "updated_targets",
                              "failed_targets", "open_targets"),
            strs=("vendor", "model"))
        decided_vendor = (as_int(vendor_entry, "updated_targets")
                          + as_int(vendor_entry, "failed_targets"))
        vendor_entry["decided_targets"] = decided_vendor
        vendor_entry["success_permille"] = permille_of(
            as_int(vendor_entry, "updated_targets"), decided_vendor)
        vendor_entry["open_permille"] = permille_of(
            as_int(vendor_entry, "open_targets"), as_int(vendor_entry, "targets"))
        vendor_entry["targets_per_point_milli"] = average_milli(
            as_int(vendor_entry, "targets"), as_int(vendor_entry, "charge_points"))
        vendor_outcome_rows.append(vendor_entry)
    return {
        "vendor_models": vendor_outcome_rows, "group_total": len(vendor_source),
        "truncated": len(vendor_source) > limit, "limit": limit,
        "targets": sum(as_int(r, "targets") for r in vendor_outcome_rows),
        "failed_targets": sum(as_int(r, "failed_targets") for r in vendor_outcome_rows),
        "unknown_groups": sum(1 for r in vendor_outcome_rows if r["vendor"] == "unknown"),
    }


def schedule_horizon(conn: sqlite3.Connection, today: date) -> Record:
    """Open campaigns by scheduled-date horizon bucket.

    Only draft and rolling campaigns are scheduled work; completed
    and rolled-back rows are history and excluded. Buckets are
    overdue, today, next seven days, next thirty days, later and
    unscheduled, each with its pending target load.
    """
    horizon_source = conn.execute(
        "SELECT CASE WHEN hf.scheduled_for IS NULL THEN 'unscheduled'"
        " WHEN hf.scheduled_for < ? THEN 'overdue'"
        " WHEN hf.scheduled_for = ? THEN 'today'"
        " WHEN hf.scheduled_for <= date(?, '+7 days') THEN 'next_7_days'"
        " WHEN hf.scheduled_for <= date(?, '+30 days') THEN 'next_30_days'"
        " ELSE 'later' END AS horizon,"
        " COUNT(DISTINCT hf.id) AS campaigns, COUNT(ht.id) AS targets,"
        " COALESCE(SUM(ht.status IN ('pending', 'updating')), 0) AS open_targets,"
        " COALESCE(SUM(ht.status = 'failed'), 0) AS failed_targets,"
        " COUNT(DISTINCT hf.target_version) AS target_versions,"
        " MIN(hf.scheduled_for) AS earliest_scheduled_for"
        " FROM firmware_campaigns hf"
        " LEFT JOIN campaign_targets ht ON ht.campaign_id = hf.id"
        " WHERE hf.status IN ('draft', 'rolling')"
        " GROUP BY horizon",
        (today.isoformat(), today.isoformat(), today.isoformat(),
         today.isoformat())).fetchall()
    horizon_found = {str(r["horizon"]): r for r in horizon_source}
    schedule_horizon_rows: list[Record] = []
    for horizon_label in ("overdue", "today", "next_7_days", "next_30_days",
                          "later", "unscheduled"):
        horizon_row = horizon_found.get(horizon_label)
        if horizon_row is None:
            schedule_horizon_rows.append({
                "horizon": horizon_label, "campaigns": 0, "targets": 0,
                "open_targets": 0, "failed_targets": 0, "target_versions": 0,
                "earliest_scheduled_for": None, "open_share_permille": 0})
        else:
            horizon_entry = typed_row(
                horizon_row, ints=("campaigns", "targets", "open_targets",
                                   "failed_targets", "target_versions"),
                strs=("horizon",))
            horizon_entry["earliest_scheduled_for"] = horizon_row["earliest_scheduled_for"]
            horizon_entry["open_share_permille"] = permille_of(
                as_int(horizon_entry, "open_targets"), as_int(horizon_entry, "targets"))
            schedule_horizon_rows.append(horizon_entry)
    open_campaigns = sum(as_int(r, "campaigns") for r in schedule_horizon_rows)
    return {
        "today": today.isoformat(), "horizons": schedule_horizon_rows,
        "open_campaigns": open_campaigns,
        "open_targets": sum(as_int(r, "open_targets") for r in schedule_horizon_rows),
        "overdue_campaigns": as_int(schedule_horizon_rows[0], "campaigns"),
        "unscheduled_campaigns": as_int(schedule_horizon_rows[-1], "campaigns"),
        "scheduled_permille": permille_of(
            open_campaigns - as_int(schedule_horizon_rows[-1], "campaigns"), open_campaigns),
    }
