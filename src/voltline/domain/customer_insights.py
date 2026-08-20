"""Customer read models: vehicle compatibility and message backlog."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, bump, count_by, load, permille_of, validate_limit
from voltline.store import Record


def vehicle_compatibility(conn: sqlite3.Connection, vehicle_id: int) -> Record:
    """Whether a vehicle can charge here, and how fast at best.

    The estimate is 10-to-80 percent of battery capacity at the lower
    of vehicle acceptance and the fastest matching connector, rounded
    up to whole minutes. A vehicle with no recorded standard gets an
    explicit unknown verdict, not a guessed match.
    """
    vehicle_record = load(conn, "vehicle", vehicle_id)
    owner = load(conn, "customer", as_int(vehicle_record, "customer_id"))
    standard = vehicle_record.get("connector_standard")
    standards = [
        dict(row)
        for row in conn.execute(
            "SELECT installed_plug.standard AS standard, COUNT(*) AS connectors,"
            " COALESCE(SUM(installed_plug.status = 'available'), 0) AS available,"
            " COALESCE(SUM(installed_plug.max_power_kw), 0) AS installed_kw,"
            " MAX(installed_plug.max_power_kw) AS fastest_kw FROM connectors installed_plug"
            " GROUP BY installed_plug.standard ORDER BY installed_plug.standard"
        ).fetchall()
    ]
    matching = next((row for row in standards if row["standard"] == standard), None)
    matching_site_rows: list[Record] = []
    fastest = None
    if standard:
        matching_site_rows = [
            dict(row)
            for row in conn.execute(
                "SELECT location.id AS site_id, location.code AS site_code,"
                " COUNT(*) AS connectors,"
                " COALESCE(SUM(plug.status = 'available'), 0) AS available,"
                " MAX(plug.max_power_kw) AS fastest_kw FROM connectors plug"
                " JOIN charge_points unit ON unit.id = plug.charge_point_id"
                " JOIN sites location ON location.id = unit.site_id"
                " WHERE plug.standard = ?"
                " GROUP BY location.id, location.code"
                " ORDER BY available DESC, location.id",
                (standard,),
            ).fetchall()
        ]
        fastest_row = conn.execute(
            "SELECT candidate.id AS connector_id, candidate.label AS label,"
            " candidate.status AS status,"
            " candidate.max_power_kw AS max_power_kw, station.serial AS serial,"
            " place.code AS site_code FROM connectors candidate"
            " JOIN charge_points station"
            " ON station.id = candidate.charge_point_id"
            " JOIN sites place ON place.id = station.site_id"
            " WHERE candidate.standard = ?"
            " ORDER BY candidate.max_power_kw DESC, candidate.id LIMIT 1",
            (standard,),
        ).fetchone()
        fastest = dict(fastest_row) if fastest_row else None
    raw_vehicle_kw = vehicle_record.get("max_charge_kw")
    vehicle_kw = raw_vehicle_kw if isinstance(raw_vehicle_kw, int) else None
    raw_battery = vehicle_record.get("battery_capacity_kwh")
    battery = raw_battery if isinstance(raw_battery, int) else None
    effective_kw = None
    minutes = None
    if fastest is not None:
        connector_kw = int(fastest["max_power_kw"])
        effective_kw = min(int(vehicle_kw), connector_kw) if vehicle_kw else connector_kw
        if battery and effective_kw:
            numerator = int(battery) * 70 * 60
            denominator = 100 * effective_kw
            minutes = (numerator + denominator - 1) // denominator
    if not standard:
        verdict = "unknown_standard"
    elif matching is None:
        verdict = "incompatible"
    elif int(matching["available"]) > 0:
        verdict = "compatible"
    else:
        verdict = "matching_but_unavailable"
    return {
        "vehicle_id": vehicle_id,
        "plate": vehicle_record["plate"],
        "customer_id": as_int(vehicle_record, "customer_id"),
        "customer_name": owner["name"],
        "connector_standard": standard,
        "max_charge_kw": vehicle_kw,
        "battery_capacity_kwh": battery,
        "verdict": verdict,
        "matching_connectors": int(matching["connectors"]) if matching else 0,
        "available_connectors": int(matching["available"]) if matching else 0,
        "fastest_connector": fastest,
        "effective_power_kw": effective_kw,
        "estimated_10_to_80_minutes": minutes,
        "matching_sites": matching_site_rows,
        "installed_standards": standards,
    }


def notification_backlog(conn: sqlite3.Connection, limit: int = 20) -> Record:
    """Queued customer messages and delivery outcomes so far.

    Notifications carry no creation timestamp, so the queue is
    ordered by id and says so; failure rate is failed over decided
    (sent plus failed), in permille.
    """
    validate_limit(limit, maximum=200)
    rows = conn.execute(
        "SELECT n.id AS notification_id, n.customer_id AS customer_id,"
        " cu.name AS customer_name, n.channel AS channel,"
        " n.template AS template, n.status AS status, n.sent_at AS sent_at,"
        " n.payload_summary AS payload_summary FROM notifications n"
        " JOIN customers cu ON cu.id = n.customer_id ORDER BY n.id"
    ).fetchall()
    status_totals = count_by(str(row["status"]) for row in rows)
    channels: dict[str, Record] = {}
    templates: dict[str, Record] = {}
    queued_by_customer: dict[int, Record] = {}
    queued = []
    for row in rows:
        message_status = str(row["status"])
        for group, key in ((channels, str(row["channel"])), (templates, str(row["template"]))):
            entry = group.setdefault(
                key, {"name": key, "total": 0, "queued": 0, "sent": 0, "failed": 0}
            )
            bump(entry, "total")
            if message_status in ("queued", "sent", "failed"):
                entry[message_status] = as_int(entry, message_status) + 1
        if message_status == "queued":
            queued.append(
                {
                    "notification_id": int(row["notification_id"]),
                    "customer_id": int(row["customer_id"]),
                    "customer_name": row["customer_name"],
                    "channel": row["channel"],
                    "template": row["template"],
                    "payload_summary": row["payload_summary"],
                }
            )
            customer_entry = queued_by_customer.setdefault(
                int(row["customer_id"]),
                {
                    "customer_id": int(row["customer_id"]),
                    "customer_name": row["customer_name"],
                    "queued": 0,
                },
            )
            # one queue entry per customer, however many messages wait
            bump(customer_entry, "queued")
    sent, failed = status_totals.get("sent", 0), status_totals.get("failed", 0)
    decided = sent + failed
    return {
        "total_notifications": len(rows),
        "status_totals": status_totals,
        "queued": len(queued),
        "sent": sent,
        "failed": failed,
        "failure_permille": permille_of(failed, decided),
        "by_channel": [channels[key] for key in sorted(channels)],
        "by_template": [templates[key] for key in sorted(templates)],
        "queued_by_customer": sorted(
            queued_by_customer.values(),
            key=lambda item: (-as_int(item, "queued"), as_int(item, "customer_id")),
        ),
        "queue": queued[:limit],
        "limit": limit,
        "truncated": len(queued) > limit,
        "oldest_queued_id": queued[0]["notification_id"] if queued else None,
    }
