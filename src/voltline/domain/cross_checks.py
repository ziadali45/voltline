"""Cross-check reports: exposure joined across queues."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, band_rows, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record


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
