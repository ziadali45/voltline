"""Platform audit read models: campaign targets and tariff catalogue."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, count_by, load, permille_of, validate_limit
from voltline.money import average_milli
from voltline.store import Record


def campaign_target_audit(conn: sqlite3.Connection, campaign_id: int, limit: int = 22) -> Record:
    """One campaign's targets: outcomes, remaining points, blockers.

    Remaining targets on faulted or offline charge points are named
    as blocked, since rolling firmware to them is unlikely to land
    until the point recovers. Previous-version mix shows what the
    fleet is being moved from.
    """
    validate_limit(limit, maximum=142)
    audit_campaign = load(conn, "firmware_campaign", campaign_id)
    target_rows = conn.execute(
        "SELECT ct.id AS target_id, ct.status AS target_status,"
        " ct.previous_version AS previous_version, ct.reported_at AS reported_at,"
        " target_unit.id AS charge_point_id, target_unit.serial AS serial,"
        " target_unit.status AS charge_point_status,"
        " target_unit.firmware_version AS firmware_version, depot.code AS site_code"
        " FROM campaign_targets ct JOIN charge_points target_unit"
        " ON target_unit.id = ct.charge_point_id JOIN sites depot"
        " ON depot.id = target_unit.site_id"
        " WHERE ct.campaign_id = ? ORDER BY ct.id",
        (campaign_id,),
    ).fetchall()
    status_counts = count_by(
        (row["target_status"] for row in target_rows),
        ("pending", "updating", "updated", "failed", "rolled_back"),
    )
    remaining = [
        {
            "target_id": row["target_id"],
            "charge_point_id": row["charge_point_id"],
            "serial": row["serial"],
            "site_code": row["site_code"],
            "target_status": row["target_status"],
            "charge_point_status": row["charge_point_status"],
            "previous_version": row["previous_version"],
            "firmware": row["firmware_version"],
            "blocked": row["charge_point_status"] in ("faulted", "offline"),
        }
        for row in target_rows
        if row["target_status"] in ("pending", "updating")
    ]
    decided = status_counts["updated"] + status_counts["failed"] + status_counts["rolled_back"]
    return {
        "campaign_id": campaign_id,
        "name": audit_campaign["name"],
        "target_version": audit_campaign["target_version"],
        "campaign_status": audit_campaign["status"],
        "scheduled_for": audit_campaign["scheduled_for"],
        "targets": len(target_rows),
        "status_counts": status_counts,
        "decided": decided,
        "remaining": len(remaining),
        "updated_permille_of_targets": permille_of(status_counts["updated"], len(target_rows)),
        "success_permille_of_decided": permille_of(status_counts["updated"], decided),
        "previous_versions": count_by(
            str(row["previous_version"] or "unknown") for row in target_rows
        ),
        "sites": count_by(row["site_code"] for row in target_rows),
        "remaining_targets": remaining[:limit],
        "blocked_remaining": sum(1 for entry in remaining if entry["blocked"]),
        "limit": limit,
        "truncated": len(remaining) > limit,
        "basis": "targets joined to charge point and site state",
    }


def tariff_catalogue_audit(conn: sqlite3.Connection, limit: int = 23) -> Record:
    """The tariff catalogue: status/currency mix, bands and use.

    Active tariffs with no time-of-use bands are named, since they
    price flat all day whether or not that was intended. Session and
    revenue totals are all-time completed use per tariff.
    """
    validate_limit(limit, maximum=130)
    tariff_rows = conn.execute(
        "SELECT tariff.id AS tariff_id, tariff.name AS name,"
        " tariff.currency AS currency, tariff.status AS status,"
        " tariff.energy_rate_cents_per_kwh AS rate_cents,"
        " tariff.session_fee_cents AS session_fee_cents,"
        " tariff.idle_fee_cents_per_min AS idle_fee_cents,"
        " tariff.min_charge_cents AS min_charge_cents,"
        " tariff.tax_bps AS tax_bps,"
        " (SELECT COUNT(*) FROM tariff_bands band"
        "   WHERE band.tariff_id = tariff.id) AS bands,"
        " (SELECT COUNT(*) FROM sessions tariff_session"
        "   WHERE tariff_session.tariff_id = tariff.id AND tariff_session.status = 'completed')"
        "   AS sessions,"
        " (SELECT COALESCE(SUM(amount_cents), 0) FROM sessions revenue_session"
        "   WHERE revenue_session.tariff_id = tariff.id"
        "   AND revenue_session.status = 'completed') AS revenue_cents,"
        " (SELECT COALESCE(SUM(energy_mwh), 0) FROM sessions energy_session"
        "   WHERE energy_session.tariff_id = tariff.id"
        "   AND energy_session.status = 'completed') AS energy_mwh"
        " FROM tariffs tariff ORDER BY tariff.id"
    ).fetchall()
    tariffs: list[Record] = []
    for tariff_row in tariff_rows:
        tariffs.append(
            {
                "tariff_id": tariff_row["tariff_id"],
                "name": tariff_row["name"],
                "currency": tariff_row["currency"],
                "status": tariff_row["status"],
                "rate_cents_per_kwh": tariff_row["rate_cents"],
                "session_fee_cents": tariff_row["session_fee_cents"],
                "idle_fee_cents_per_min": tariff_row["idle_fee_cents"],
                "min_charge_cents": tariff_row["min_charge_cents"],
                "tax_bps": tariff_row["tax_bps"],
                "bands": tariff_row["bands"],
                "sessions": tariff_row["sessions"],
                "revenue_cents": tariff_row["revenue_cents"],
                "energy_mwh": tariff_row["energy_mwh"],
                "flat_all_day": int(tariff_row["bands"]) == 0,
            }
        )
    tariffs.sort(
        key=lambda tariff_entry: (
            -as_int(tariff_entry, "sessions"),
            as_int(tariff_entry, "tariff_id"),
        )
    )
    rates = [as_int(entry, "rate_cents_per_kwh") for entry in tariffs]
    active_flat = [
        entry["name"] for entry in tariffs if entry["status"] == "active" and entry["flat_all_day"]
    ]
    return {
        "tariffs": tariffs[:limit],
        "tariff_count": len(tariffs),
        "status_counts": count_by(
            (entry["status"] for entry in tariffs), ("draft", "active", "retired")
        ),
        "currencies": count_by(entry["currency"] for entry in tariffs),
        "bands_total": sum(as_int(entry, "bands") for entry in tariffs),
        "active_without_bands": active_flat,
        "rate_min_cents": min(rates, default=0),
        "rate_max_cents": max(rates, default=0),
        "rate_average_milli_cents": (average_milli(sum(rates), len(rates)) if rates else 0),
        "sessions": sum(as_int(entry, "sessions") for entry in tariffs),
        "revenue_cents": sum(as_int(entry, "revenue_cents") for entry in tariffs),
        "limit": limit,
        "truncated": len(tariffs) > limit,
        "basis": "all-time completed sessions per tariff",
    }
