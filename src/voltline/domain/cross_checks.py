"""Cross-check reports: exposure joined across queues."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def campaign_target_charge_point_status(conn: sqlite3.Connection) -> Record:
    """Campaign targets by charge point status.

    Updating a faulted charger is wasted effort and updating an
    offline one is impossible. Targets by current charge point status
    shows how much of a rollout can actually land.
    """
    tgtcp_source = conn.execute(
        "SELECT tcp.status AS charge_point_status,"
        " COUNT(DISTINCT tcp.id) AS charge_points,"
        " COUNT(DISTINCT tcp.site_id) AS sites,"
        " COUNT(tct.id) AS targets,"
        " COALESCE(SUM(tct.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(tct.status = 'updating'), 0) AS updating,"
        " COALESCE(SUM(tct.status = 'updated'), 0) AS updated,"
        " COALESCE(SUM(tct.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(tct.status = 'rolled_back'), 0) AS rolled_back,"
        " COUNT(DISTINCT tct.campaign_id) AS campaigns,"
        " COUNT(DISTINCT tcc.target_version) AS versions"
        " FROM charge_points tcp LEFT JOIN campaign_targets tct ON tct.charge_point_id ="
        " tcp.id LEFT JOIN firmware_campaigns tcc ON tcc.id = tct.campaign_id"
        " GROUP BY charge_point_status ORDER BY charge_points DESC, charge_point_status").fetchall()
    tgtcp_rows = band_rows(tgtcp_source, key="charge_point_status",
                           labels=("online", "offline", "faulted", "maintenance",
                               "decommissioned"),
                           ints=("charge_points", "sites", "targets", "pending", "updating",
                               "updated", "failed", "rolled_back", "campaigns", "versions"))
    for tgtcp_entry in tgtcp_rows:
        tgtcp_entry["targets_per_point_milli"] = average_milli_or_zero(
            as_int(tgtcp_entry, "targets"), as_int(tgtcp_entry, "charge_points"))
        tgtcp_entry["updated_permille"] = permille_of(
            as_int(tgtcp_entry, "updated"), as_int(tgtcp_entry, "targets"))
        tgtcp_entry["failure_permille"] = permille_of(
            as_int(tgtcp_entry, "failed"), as_int(tgtcp_entry, "targets"))
    return {
        "statuses": tgtcp_rows,
        **totals_of(tgtcp_rows, ("charge_points", "targets", "updated", "failed")),
    }


def load_event_reason_site_country(conn: sqlite3.Connection,
                                   loadctry_start: date, loadctry_end: date) -> Record:
    """Load events by reason across site countries in a period.

    Grid signals are national, emergencies are local, and pooling them
    hides both. Reason rows carry country spread and capped duration
    beside cap size.
    """
    loadctry_bounds = period_bounds(loadctry_start, loadctry_end)
    loadctry_source = conn.execute(
        "SELECT lcr.reason AS reason,"
        " COUNT(*) AS events,"
        " COALESCE(SUM(lcr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(lcr.status = 'active'), 0) AS active_events,"
        " COALESCE(SUM(lcr.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(lcr.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(SUM(CAST(ROUND((julianday(lcr.ends_at) - julianday(lcr.starts_at)) *"
        " 1440) AS INTEGER)), 0) AS duration_minutes,"
        " COUNT(DISTINCT lcr.site_id) AS sites,"
        " COUNT(DISTINCT lcs.country_code) AS countries,"
        " COALESCE(SUM(lcs.status = 'active'), 0) AS active_site_events"
        " FROM load_events lcr JOIN sites lcs ON lcs.id = lcr.site_id"
        " WHERE lcr.starts_at >= ? AND lcr.starts_at < ?"
        " GROUP BY reason ORDER BY events DESC, reason", loadctry_bounds).fetchall()
    loadctry_rows = band_rows(loadctry_source, key="reason",
                              labels=("grid_signal", "peak_shaving", "maintenance", "emergency"),
                              ints=("events", "completed", "active_events", "scheduled",
                                  "cap_kw_total", "duration_minutes", "sites", "countries",
                                  "active_site_events"))
    for loadctry_entry in loadctry_rows:
        loadctry_entry["average_duration_milli_minutes"] = average_milli_or_zero(
            as_int(loadctry_entry, "duration_minutes"), as_int(loadctry_entry, "events"))
        loadctry_entry["average_cap_milli_kw"] = average_milli_or_zero(
            as_int(loadctry_entry, "cap_kw_total"), as_int(loadctry_entry, "events"))
        loadctry_entry["completion_permille"] = permille_of(
            as_int(loadctry_entry, "completed"), as_int(loadctry_entry, "events"))
    return {
        "period": period_pair(loadctry_start, loadctry_end), "reasons": loadctry_rows,
        **totals_of(loadctry_rows, ("events", "cap_kw_total", "duration_minutes")),
    }
