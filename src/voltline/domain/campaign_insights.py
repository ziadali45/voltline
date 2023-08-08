"""Firmware campaign read models: progress, failures, readiness."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, load, validate_limit
from voltline.money import round_ratio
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
        (campaign_id,)).fetchall()
    return [dict(target_row) for target_row in rows]


def _campaign_and_targets(conn: sqlite3.Connection,
                          campaign_id: int) -> tuple[Record, list[Record]]:
    return load(conn, "firmware_campaign", campaign_id), _campaign_targets(
        conn, campaign_id)


def _campaign_summary(campaign: Record) -> Record:
    return {"campaign_id": campaign["id"], "name": campaign["name"],
            "target_version": campaign["target_version"],
            "campaign_status": campaign["status"],
            "scheduled_for": campaign["scheduled_for"]}


def rollout_progress(conn: sqlite3.Connection, campaign_id: int) -> Record:
    """Target outcomes for one campaign, with who is still outstanding."""
    progress_campaign, targets = _campaign_and_targets(conn, campaign_id)
    status_counts = dict.fromkeys(TARGET_STATUSES, 0)
    previous_versions: dict[str, int] = {}
    sites: dict[int, Record] = {}
    remaining: list[Record] = []
    reported: list[str] = []
    for target in targets:
        status = str(target["status"])
        status_counts[status] = status_counts.get(status, 0) + 1
        previous = str(target["previous_version"] or "unknown")
        previous_versions[previous] = previous_versions.get(previous, 0) + 1
        site_entry = sites.setdefault(as_int(target, "site_id"), {
            "site_id": target["site_id"], "site_code": target["site_code"],
            "targets": 0, "decided": 0, "updated": 0, "failed": 0,
            "remaining": 0})
        site_entry["targets"] = as_int(site_entry, "targets") + 1
        if status in _DECIDED:
            site_entry["decided"] = as_int(site_entry, "decided") + 1
        if status in ("updated", "failed"):
            site_entry[status] = as_int(site_entry, status) + 1
        if status in ("pending", "updating"):
            site_entry["remaining"] = as_int(site_entry, "remaining") + 1
            remaining.append({
                "target_id": target["target_id"], "serial": target["serial"],
                "site_code": target["site_code"], "status": status,
                "previous_version": target["previous_version"],
                "charge_point_status": target["charge_point_status"]})
        if target["reported_at"]:
            reported.append(str(target["reported_at"]))
    decided = sum(status_counts[label] for label in _DECIDED)
    total = len(targets)
    return {
        **_campaign_summary(progress_campaign), "targets": total,
        "status_counts": status_counts, "decided": decided,
        "remaining": len(remaining),
        "completion_permille": round_ratio(decided * 1000, total) if total else 0,
        "success_permille": (round_ratio(status_counts["updated"] * 1000, decided)
                             if decided else 0),
        "previous_versions": [{"version": version, "targets": count}
                              for version, count in sorted(previous_versions.items())],
        "by_site": [sites[key] for key in sorted(sites)],
        "remaining_targets": remaining,
        "first_reported_at": min(reported) if reported else None,
        "last_reported_at": max(reported) if reported else None,
    }


def _failure_cluster(failed: list[Record], key: str) -> list[Record]:
    counts: dict[str, int] = {}
    for target in failed:
        label = str(target[key] or "unknown")
        counts[label] = counts.get(label, 0) + 1
    return [{"value": label, "failed": counts[label]}
            for label in sorted(counts, key=lambda item: (-counts[item], item))]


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
        **_campaign_summary(failure_campaign), "targets": len(targets),
        "decided": decided, "failed": len(failed),
        "updated": sum(1 for target in targets if target["status"] == "updated"),
        "failure_permille": round_ratio(len(failed) * 1000, decided) if decided else 0,
        "by_site": _failure_cluster(failed, "site_code"),
        "by_vendor": _failure_cluster(failed, "vendor"),
        "by_model": _failure_cluster(failed, "model"),
        "by_previous_version": _failure_cluster(failed, "previous_version"),
        "failed_targets": [{
            "target_id": target["target_id"], "serial": target["serial"],
            "site_code": target["site_code"], "vendor": target["vendor"],
            "model": target["model"],
            "previous_version": target["previous_version"],
            "reported_at": target["reported_at"]} for target in failed],
    }
