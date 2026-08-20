"""Firmware campaign read models: progress, failures, readiness."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, bump, count_by, load, permille_of, validate_limit
from voltline.specs_platform import TARGET_STATUSES
from voltline.store import Record

_DECIDED = ("updated", "failed", "rolled_back")


def _campaign_targets(conn: sqlite3.Connection, campaign_id: int) -> list[Record]:
    rows = conn.execute(
        "SELECT target.id AS target_id, target.status AS status,"
        " target.previous_version AS previous_version,"
        " target.reported_at AS reported_at,"
        " unit.id AS charge_point_id, unit.serial AS serial,"
        " unit.vendor AS vendor, unit.model AS model,"
        " unit.firmware_version AS firmware_version,"
        " unit.status AS charge_point_status,"
        " place.id AS site_id, place.code AS site_code"
        " FROM campaign_targets target"
        " JOIN charge_points unit ON unit.id = target.charge_point_id"
        " JOIN sites place ON place.id = unit.site_id"
        " WHERE target.campaign_id = ? ORDER BY target.id",
        (campaign_id,),
    ).fetchall()
    return [dict(target_row) for target_row in rows]


def _campaign_and_targets(
    conn: sqlite3.Connection, campaign_id: int
) -> tuple[Record, list[Record]]:
    return load(conn, "firmware_campaign", campaign_id), _campaign_targets(conn, campaign_id)


def _campaign_summary(campaign: Record) -> Record:
    return {
        "campaign_id": campaign["id"],
        "name": campaign["name"],
        "target_version": campaign["target_version"],
        "campaign_status": campaign["status"],
        "scheduled_for": campaign["scheduled_for"],
    }


def rollout_progress(conn: sqlite3.Connection, campaign_id: int) -> Record:
    """Target outcomes for one campaign, with who is still outstanding."""
    progress_campaign, targets = _campaign_and_targets(conn, campaign_id)
    status_counts = count_by((t["status"] for t in targets), TARGET_STATUSES)
    previous_versions = count_by(str(t["previous_version"] or "unknown") for t in targets)
    sites: dict[int, Record] = {}
    remaining: list[Record] = []
    reported: list[str] = []
    for target in targets:
        status = str(target["status"])
        site_entry = sites.setdefault(
            as_int(target, "site_id"),
            {
                "site_id": target["site_id"],
                "site_code": target["site_code"],
                "targets": 0,
                "decided": 0,
                "updated": 0,
                "failed": 0,
                "remaining": 0,
            },
        )
        bump(site_entry, "targets")
        if status in _DECIDED:
            bump(site_entry, "decided")
        if status in ("updated", "failed"):
            site_entry[status] = as_int(site_entry, status) + 1
        if status in ("pending", "updating"):
            bump(site_entry, "remaining")
            remaining.append(
                {
                    "target_id": target["target_id"],
                    "serial": target["serial"],
                    "site_code": target["site_code"],
                    "status": status,
                    "previous_version": target["previous_version"],
                    "charge_point_status": target["charge_point_status"],
                }
            )
        if target["reported_at"]:
            reported.append(str(target["reported_at"]))
    decided = sum(status_counts[label] for label in _DECIDED)
    total = len(targets)
    return {
        **_campaign_summary(progress_campaign),
        "targets": total,
        "status_counts": status_counts,
        "decided": decided,
        "remaining": len(remaining),
        "completion_permille": permille_of(decided, total),
        "success_permille": permille_of(status_counts["updated"], decided),
        "previous_versions": [
            {"version": version, "targets": count}
            for version, count in sorted(previous_versions.items())
        ],
        "by_site": [sites[key] for key in sorted(sites)],
        "remaining_targets": remaining,
        "first_reported_at": min(reported) if reported else None,
        "last_reported_at": max(reported) if reported else None,
    }


def _failure_cluster(failed: list[Record], key: str) -> list[Record]:
    counts = count_by(str(target[key] or "unknown") for target in failed)
    return [
        {"value": label, "failed": counts[label]}
        for label in sorted(counts, key=lambda item: (-counts[item], item))
    ]


def failure_clusters(conn: sqlite3.Connection, campaign_id: int) -> Record:
    """Where a progress_campaign's failures concentrate, if anywhere.

    Clusters are plain counts by site, vendor, model and previous
    version; a cluster holding every failure is the signal to pause
    that slice of the fleet, not a statistical claim.
    """
    failure_campaign, targets = _campaign_and_targets(conn, campaign_id)
    failed = [target for target in targets if target["status"] == "failed"]
    decided = sum(1 for target in targets if target["status"] in _DECIDED)
    return {
        **_campaign_summary(failure_campaign),
        "targets": len(targets),
        "decided": decided,
        "failed": len(failed),
        "updated": sum(1 for target in targets if target["status"] == "updated"),
        "failure_permille": permille_of(len(failed), decided),
        "by_site": _failure_cluster(failed, "site_code"),
        "by_vendor": _failure_cluster(failed, "vendor"),
        "by_model": _failure_cluster(failed, "model"),
        "by_previous_version": _failure_cluster(failed, "previous_version"),
        "failed_targets": [
            {
                "target_id": target["target_id"],
                "serial": target["serial"],
                "site_code": target["site_code"],
                "vendor": target["vendor"],
                "model": target["model"],
                "previous_version": target["previous_version"],
                "reported_at": target["reported_at"],
            }
            for target in failed
        ],
    }


_READINESS = (
    "eligible",
    "unknown_firmware",
    "enrolled",
    "already_current",
    "blocked_faulted",
    "blocked_maintenance",
    "decommissioned",
)


def campaign_readiness(conn: sqlite3.Connection, campaign_id: int, limit: int = 20) -> Record:
    """Who could still join this cluster_campaign, and who is blocked why.

    Classification is precedence-ordered: enrolled first, then
    decommissioned/faulted/maintenance blockers, then already on the
    target version, then unknown firmware, else eligible. Offline
    units are eligible; their status rides along in the list.
    """
    validate_limit(limit, maximum=150)
    cluster_campaign = load(conn, "firmware_campaign", campaign_id)
    enrolled_ids = {
        int(row["charge_point_id"])
        for row in conn.execute(
            "SELECT charge_point_id FROM campaign_targets WHERE campaign_id = ?", (campaign_id,)
        ).fetchall()
    }
    fleet = conn.execute(
        "SELECT candidate_unit.id AS charge_point_id, candidate_unit.serial AS serial,"
        " candidate_unit.vendor AS vendor, candidate_unit.model AS model,"
        " candidate_unit.firmware_version AS firmware_version,"
        " candidate_unit.status AS charge_point_status,"
        " depot.id AS site_id, depot.code AS site_code"
        " FROM charge_points candidate_unit JOIN sites depot ON depot.id = candidate_unit.site_id"
        " ORDER BY depot.id, candidate_unit.id"
    ).fetchall()
    counts = dict.fromkeys(_READINESS, 0)
    candidates: list[Record] = []
    eligible_by_site: dict[int, Record] = {}
    for row in fleet:
        firmware = row["firmware_version"]
        if int(row["charge_point_id"]) in enrolled_ids:
            classification = "enrolled"
        elif row["charge_point_status"] == "decommissioned":
            classification = "decommissioned"
        elif row["charge_point_status"] == "faulted":
            classification = "blocked_faulted"
        elif row["charge_point_status"] == "maintenance":
            classification = "blocked_maintenance"
        elif firmware == cluster_campaign["target_version"]:
            classification = "already_current"
        elif not firmware:
            classification = "unknown_firmware"
        else:
            classification = "eligible"
        counts[classification] += 1
        if classification in ("eligible", "unknown_firmware"):
            candidates.append(
                {
                    "charge_point_id": row["charge_point_id"],
                    "serial": row["serial"],
                    "site_code": row["site_code"],
                    "vendor": row["vendor"],
                    "model": row["model"],
                    "firmware_version": firmware,
                    "charge_point_status": row["charge_point_status"],
                    "classification": classification,
                }
            )
            site_entry = eligible_by_site.setdefault(
                int(row["site_id"]),
                {"site_id": row["site_id"], "site_code": row["site_code"], "candidates": 0},
            )
            bump(site_entry, "candidates")
    return {
        **_campaign_summary(cluster_campaign),
        "fleet": len(fleet),
        "counts": counts,
        "candidates_total": len(candidates),
        "candidates": candidates[:limit],
        "limit": limit,
        "truncated": len(candidates) > limit,
        "candidates_by_site": [eligible_by_site[key] for key in sorted(eligible_by_site)],
    }
