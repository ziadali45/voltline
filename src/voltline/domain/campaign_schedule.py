"""Campaign schedule: vendor outcomes and rollout horizon."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, permille_of, totals_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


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
        **totals_of(vendor_outcome_rows, ("targets", "failed_targets")),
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


def age_profile(conn: sqlite3.Connection, today: date) -> Record:
    """Campaigns by scheduled age against today, target weight beside.

    A rolling campaign scheduled a month ago is stalled, not
    rolling; the overdue bands name that instead of letting status
    alone describe the portfolio. Targets are distinct counts.
    """
    age_stamp = today.isoformat()
    age_source = conn.execute(
        "SELECT CASE WHEN julianday(agec.scheduled_for) - julianday(?) < -30"
        " THEN 'overdue_30plus'"
        " WHEN julianday(agec.scheduled_for) - julianday(?) < 0 THEN 'overdue'"
        " WHEN julianday(agec.scheduled_for) - julianday(?) <= 7 THEN 'due_7_days'"
        " WHEN julianday(agec.scheduled_for) - julianday(?) <= 30 THEN 'due_30_days'"
        " ELSE 'later' END AS age_band, COUNT(DISTINCT agec.id) AS campaigns,"
        " COALESCE(SUM(agec.status = 'rolling'), 0) AS rolling,"
        " COUNT(DISTINCT aget.id) AS targets,"
        " COALESCE(SUM(aget.status = 'updated'), 0) AS updated,"
        " COALESCE(SUM(aget.status = 'failed'), 0) AS failed"
        " FROM firmware_campaigns agec"
        " LEFT JOIN campaign_targets aget ON aget.campaign_id = agec.id"
        " GROUP BY age_band", (age_stamp, age_stamp, age_stamp, age_stamp)).fetchall()
    age_found = {str(r["age_band"]): r for r in age_source}
    age_total = sum(int(r["campaigns"]) for r in age_source)
    age_rows: list[Record] = []
    for age_label in ("overdue_30plus", "overdue", "due_7_days", "due_30_days",
                      "later"):
        age_row = age_found.get(age_label)
        if age_row is None:
            age_rows.append({
                "age_band": age_label, "campaigns": 0, "rolling": 0,
                "targets": 0, "updated": 0, "failed": 0, "share_permille": 0,
                "success_permille": 0})
        else:
            age_entry = typed_row(
                age_row, ints=("campaigns", "rolling", "targets", "updated",
                               "failed"), strs=("age_band",))
            age_decided = as_int(age_entry, "updated") + as_int(age_entry, "failed")
            age_entry["share_permille"] = permille_of(
                as_int(age_entry, "campaigns"), age_total)
            age_entry["success_permille"] = permille_of(
                as_int(age_entry, "updated"), age_decided)
            age_rows.append(age_entry)
    return {
        "as_of": age_stamp, "bands": age_rows, "campaigns": age_total,
        "overdue_campaigns": as_int(age_rows[0], "campaigns")
        + as_int(age_rows[1], "campaigns"),
        **totals_of(age_rows, ("targets", "updated", "failed", "rolling")),
    }


def scheduled_weekday(conn: sqlite3.Connection, cday_start: date,
                      cday_end: date) -> Record:
    """Firmware campaigns by scheduled weekday, target outcomes beside.

    A rollout scheduled into the weekend reaches charge points
    when field cover is thinnest; target failures ride with the
    weekday so scheduling risk is visible before the next window.
    """
    cday_bounds = period_bounds(cday_start, cday_end)
    cday_source = conn.execute(
        "SELECT CAST(strftime('%w', cfw.scheduled_for) AS INTEGER) AS weekday,"
        " COUNT(DISTINCT cfw.id) AS campaigns, COUNT(ctw.id) AS targets,"
        " COALESCE(SUM(ctw.status = 'updated'), 0) AS updated_targets,"
        " COALESCE(SUM(ctw.status = 'failed'), 0) AS failed_targets,"
        " COUNT(DISTINCT cfw.target_version) AS versions"
        " FROM firmware_campaigns cfw"
        " LEFT JOIN campaign_targets ctw ON ctw.campaign_id = cfw.id"
        " WHERE cfw.scheduled_for >= substr(?, 1, 10)"
        " AND cfw.scheduled_for < substr(?, 1, 10) GROUP BY weekday",
        cday_bounds).fetchall()
    cday_found = {int(r["weekday"]): r for r in cday_source}
    cday_total = sum(int(r["campaigns"]) for r in cday_source)
    cday_rows: list[Record] = []
    for cday_number, cday_label in common.WEEKDAY_ORDER:
        cday_row = cday_found.get(cday_number)
        if cday_row is None:
            cday_rows.append({
                "weekday": cday_label, "campaigns": 0, "targets": 0,
                "updated_targets": 0, "failed_targets": 0, "versions": 0,
                "share_permille": 0, "failure_permille": 0})
        else:
            cday_entry = typed_row(
                cday_row, ints=("campaigns", "targets", "updated_targets",
                                "failed_targets", "versions"))
            cday_campaigns = as_int(cday_entry, "campaigns")
            cday_targets = as_int(cday_entry, "targets")
            cday_entry["weekday"] = cday_label
            cday_entry["share_permille"] = permille_of(cday_campaigns, cday_total)
            cday_entry["failure_permille"] = (
                permille_of(as_int(cday_entry, "failed_targets"), cday_targets)
                if cday_targets else 0)
            cday_rows.append(cday_entry)
    cday_busiest = max(cday_rows, key=lambda r: as_int(r, "campaigns"))
    return {
        "period": common.period_pair(cday_start, cday_end), "weekdays": cday_rows,
        "campaigns": cday_total, "busiest_weekday": cday_busiest["weekday"],
        "weekend_campaigns": as_int(cday_rows[5], "campaigns")
        + as_int(cday_rows[6], "campaigns"),
        **totals_of(cday_rows, ("targets", "updated_targets", "failed_targets")),
    }
