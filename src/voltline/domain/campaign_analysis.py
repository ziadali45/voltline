"""Campaign analysis: portfolio, adoption, exposure and schedule.

Read models across every firmware campaign, complementing the
per-campaign progress and readiness reports. Target outcomes are
counted from campaign_targets; a campaign with no targets still
appears, because an empty rollout is a planning fact, not absence.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, permille_of, totals_of, typed_row, validate_limit
from voltline.money import average_milli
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
        **totals_of(status_mix_rows, ("campaigns", "targets", "open_targets", "overdue_campaigns")),
        "target_status_totals": {label: target_totals.get(label, 0) for label in
                                 ("pending", "updating", "updated", "failed", "rolled_back")},
    }


def version_adoption(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Target versions by rollout outcome and fleet adoption.

    Adoption counts charge points already reporting the version,
    whether or not a campaign put them there; success counts only
    decided campaign targets. Keeping the two apart stops a version
    that shipped on new hardware looking like a rollout triumph.
    """
    validate_limit(limit, maximum=311)
    adoption_source = conn.execute(
        "SELECT vf.target_version AS target_version,"
        " COUNT(DISTINCT vf.id) AS campaigns, COUNT(vt.id) AS targets,"
        " COALESCE(SUM(vt.status = 'updated'), 0) AS updated_targets,"
        " COALESCE(SUM(vt.status = 'failed'), 0) AS failed_targets,"
        " COALESCE(SUM(vt.status IN ('pending', 'updating')), 0) AS open_targets,"
        " COUNT(DISTINCT vp.site_id) AS sites,"
        " MIN(vf.scheduled_for) AS first_scheduled_for,"
        " MAX(vf.scheduled_for) AS last_scheduled_for"
        " FROM firmware_campaigns vf"
        " LEFT JOIN campaign_targets vt ON vt.campaign_id = vf.id"
        " LEFT JOIN charge_points vp ON vp.id = vt.charge_point_id"
        " GROUP BY vf.target_version"
        " ORDER BY targets DESC, vf.target_version").fetchall()
    fleet_source = conn.execute(
        "SELECT firmware_version AS fleet_version, COUNT(*) AS charge_points"
        " FROM charge_points WHERE firmware_version IS NOT NULL"
        " GROUP BY firmware_version").fetchall()
    fleet_by_version = {str(r["fleet_version"]): int(r["charge_points"]) for r in fleet_source}
    fleet_total = sum(fleet_by_version.values())
    adoption_rows: list[Record] = []
    for adoption_row in adoption_source[:limit]:
        adoption_entry = typed_row(
            adoption_row, ints=("campaigns", "targets", "updated_targets",
                                "failed_targets", "open_targets", "sites"),
            strs=("target_version",))
        adoption_entry["first_scheduled_for"] = adoption_row["first_scheduled_for"]
        adoption_entry["last_scheduled_for"] = adoption_row["last_scheduled_for"]
        decided_adoption = (as_int(adoption_entry, "updated_targets")
                            + as_int(adoption_entry, "failed_targets"))
        adoption_entry["decided_targets"] = decided_adoption
        adoption_entry["success_permille"] = permille_of(
            as_int(adoption_entry, "updated_targets"), decided_adoption)
        on_version = fleet_by_version.get(str(adoption_entry["target_version"]), 0)
        adoption_entry["charge_points_on_version"] = on_version
        adoption_entry["fleet_adoption_permille"] = permille_of(on_version, fleet_total)
        adoption_rows.append(adoption_entry)
    return {
        "versions": adoption_rows, "version_total": len(adoption_source),
        "truncated": len(adoption_source) > limit, "limit": limit,
        "fleet_charge_points": fleet_total,
        **totals_of(adoption_rows, ("targets", "open_targets")),
    }


def site_exposure(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Campaign target exposure per site, quiet sites included.

    Sites with no targets remain listed with zero exposure: rollout
    planning needs to see untouched depots beside saturated ones.
    Remaining share is open targets over all targets at the site.
    """
    validate_limit(limit, maximum=313)
    exposure_source = conn.execute(
        "SELECT st.id AS site_id, st.code AS site_code, st.status AS site_status,"
        " COUNT(DISTINCT cp.id) AS charge_points,"
        " COUNT(xt.id) AS targets, COUNT(DISTINCT xt.campaign_id) AS campaigns,"
        " COALESCE(SUM(xt.status = 'updated'), 0) AS updated_targets,"
        " COALESCE(SUM(xt.status = 'failed'), 0) AS failed_targets,"
        " COALESCE(SUM(xt.status IN ('pending', 'updating')), 0) AS open_targets,"
        " COUNT(DISTINCT xf.target_version) AS target_versions"
        " FROM sites st"
        " LEFT JOIN charge_points cp ON cp.site_id = st.id"
        " LEFT JOIN campaign_targets xt ON xt.charge_point_id = cp.id"
        " LEFT JOIN firmware_campaigns xf ON xf.id = xt.campaign_id"
        " GROUP BY st.id, st.code, st.status"
        " ORDER BY open_targets DESC, targets DESC, st.id").fetchall()
    site_exposure_rows: list[Record] = []
    for exposure_row in exposure_source[:limit]:
        exposure_entry = typed_row(
            exposure_row, ints=("site_id", "charge_points", "targets", "campaigns",
                                "updated_targets", "failed_targets", "open_targets",
                                "target_versions"),
            strs=("site_code", "site_status"))
        decided_exposure = (as_int(exposure_entry, "updated_targets")
                            + as_int(exposure_entry, "failed_targets"))
        exposure_entry["decided_targets"] = decided_exposure
        exposure_entry["failure_permille"] = permille_of(
            as_int(exposure_entry, "failed_targets"), decided_exposure)
        exposure_entry["remaining_permille"] = permille_of(
            as_int(exposure_entry, "open_targets"), as_int(exposure_entry, "targets"))
        exposure_entry["targets_per_charge_point_milli"] = average_milli(
            as_int(exposure_entry, "targets"), as_int(exposure_entry, "charge_points"))
        site_exposure_rows.append(exposure_entry)
    return {
        "sites": site_exposure_rows, "site_total": len(exposure_source),
        "truncated": len(exposure_source) > limit, "limit": limit,
        **totals_of(site_exposure_rows, ("targets", "open_targets")),
        "untouched_sites": sum(1 for r in site_exposure_rows if as_int(r, "targets") == 0),
    }


def target_status_mix(conn: sqlite3.Connection) -> Record:
    """Campaign targets by outcome status across every rollout.

    Per-campaign progress hides portfolio shape: a large pending
    tail with a small failed core needs scheduling, while the
    reverse needs engineering. Campaigns and points ride beside.
    """
    tgt_source = conn.execute(
        "SELECT ctg.status AS status, COUNT(*) AS targets,"
        " COUNT(DISTINCT ctg.campaign_id) AS campaigns,"
        " COUNT(DISTINCT ctg.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT cpg.target_version) AS versions,"
        " COUNT(DISTINCT cpp.vendor) AS vendors"
        " FROM campaign_targets ctg"
        " JOIN firmware_campaigns cpg ON cpg.id = ctg.campaign_id"
        " JOIN charge_points cpp ON cpp.id = ctg.charge_point_id"
        " GROUP BY ctg.status").fetchall()
    tgt_found = {str(r["status"]): r for r in tgt_source}
    tgt_total = sum(int(r["targets"]) for r in tgt_source)
    tgt_rows: list[Record] = []
    for tgt_label in ("pending", "updating", "updated", "failed", "rolled_back"):
        tgt_row = tgt_found.get(tgt_label)
        if tgt_row is None:
            tgt_rows.append({
                "status": tgt_label, "targets": 0, "campaigns": 0,
                "charge_points": 0, "versions": 0,
                "vendors": 0, "share_permille": 0})
        else:
            tgt_entry = typed_row(
                tgt_row, ints=("targets", "campaigns", "charge_points",
                               "versions", "vendors"), strs=("status",))
            tgt_entry["share_permille"] = permille_of(
                as_int(tgt_entry, "targets"), tgt_total)
            tgt_rows.append(tgt_entry)
    tgt_decided = (as_int(tgt_rows[2], "targets") + as_int(tgt_rows[3], "targets")
                   + as_int(tgt_rows[4], "targets"))
    return {
        "statuses": tgt_rows, "targets": tgt_total,
        "decided_targets": tgt_decided,
        "success_permille": permille_of(as_int(tgt_rows[2], "targets"), tgt_decided),
        "open_targets": as_int(tgt_rows[0], "targets") + as_int(tgt_rows[1], "targets"),
    }
