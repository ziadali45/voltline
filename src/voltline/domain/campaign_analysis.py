"""Campaign analysis: portfolio, adoption, exposure and schedule.

Read models across every firmware campaign, complementing the
per-campaign progress and readiness reports. Target outcomes are
counted from campaign_targets; a campaign with no targets still
appears, because an empty rollout is a planning fact, not absence.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, permille_of, typed_row
from voltline.store import Record


def status_mix(conn: sqlite3.Connection, today: date) -> Record:
    """Campaign portfolio by lifecycle status, targets included.

    Every status appears even at zero. Overdue counts draft or
    rolling campaigns whose scheduled date has passed; completed and
    rolled-back campaigns cannot be overdue, however old they are.
    Completion is decided targets over all targets in the status.
    """
    mix_source = conn.execute(
        "SELECT fc.status AS campaign_status, COUNT(DISTINCT fc.id) AS campaigns,"
        " COUNT(ct.id) AS targets, COUNT(DISTINCT fc.target_version) AS versions,"
        " COALESCE(SUM(ct.status = 'updated'), 0) AS updated_targets,"
        " COALESCE(SUM(ct.status = 'failed'), 0) AS failed_targets,"
        " COALESCE(SUM(ct.status IN ('pending', 'updating')), 0) AS open_targets,"
        " COUNT(DISTINCT CASE WHEN fc.scheduled_for IS NOT NULL"
        " AND fc.scheduled_for < ? AND fc.status IN ('draft', 'rolling')"
        " THEN fc.id END) AS overdue_campaigns,"
        " MIN(fc.scheduled_for) AS earliest_scheduled_for"
        " FROM firmware_campaigns fc"
        " LEFT JOIN campaign_targets ct ON ct.campaign_id = fc.id"
        " GROUP BY fc.status ORDER BY fc.status",
        (today.isoformat(),)).fetchall()
    target_source = conn.execute(
        "SELECT status AS target_status, COUNT(*) AS targets"
        " FROM campaign_targets GROUP BY status").fetchall()
    target_totals = {str(r["target_status"]): int(r["targets"]) for r in target_source}
    mix_found = {str(r["campaign_status"]): r for r in mix_source}
    status_mix_rows: list[Record] = []
    for label in ("draft", "rolling", "completed", "rolled_back"):
        mix_row = mix_found.get(label)
        if mix_row is None:
            status_mix_rows.append({
                "campaign_status": label, "campaigns": 0, "targets": 0, "versions": 0,
                "updated_targets": 0, "failed_targets": 0, "open_targets": 0,
                "overdue_campaigns": 0, "earliest_scheduled_for": None,
                "decided_targets": 0, "completion_permille": 0, "failure_permille": 0})
        else:
            mix_entry = typed_row(mix_row, ints=("campaigns", "targets", "versions",
                                                 "updated_targets", "failed_targets",
                                                 "open_targets", "overdue_campaigns"),
                                  strs=("campaign_status",))
            mix_entry["earliest_scheduled_for"] = mix_row["earliest_scheduled_for"]
            decided_mix = (as_int(mix_entry, "updated_targets")
                           + as_int(mix_entry, "failed_targets"))
            mix_entry["decided_targets"] = decided_mix
            mix_entry["completion_permille"] = permille_of(
                decided_mix, as_int(mix_entry, "targets"))
            mix_entry["failure_permille"] = permille_of(
                as_int(mix_entry, "failed_targets"), decided_mix)
            status_mix_rows.append(mix_entry)
    return {
        "today": today.isoformat(), "statuses": status_mix_rows,
        "campaigns": sum(as_int(r, "campaigns") for r in status_mix_rows),
        "targets": sum(as_int(r, "targets") for r in status_mix_rows),
        "open_targets": sum(as_int(r, "open_targets") for r in status_mix_rows),
        "overdue_campaigns": sum(as_int(r, "overdue_campaigns") for r in status_mix_rows),
        "target_status_totals": {label: target_totals.get(label, 0) for label in
                                 ("pending", "updating", "updated", "failed", "rolled_back")},
    }
