"""Connector analysis: status, power, cable and outcome shape.

Read models over installed plugs. Nameplate power is summed from
connector rows; session energy and revenue join only completed
sessions where a report says so, and idle plugs remain listed with
zero use rather than disappearing from the estate.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record


def status_mix(conn: sqlite3.Connection) -> Record:
    """Connectors by operating status, empty statuses included.

    Cable length is averaged only over plugs whose length is known;
    missing lengths are counted beside the average so a precise
    looking mean over two plugs cannot hide fifty unknowns.
    """
    plug_source = conn.execute(
        "SELECT kp.status AS plug_status, COUNT(*) AS connectors,"
        " COUNT(DISTINCT kp.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT kcp.site_id) AS sites,"
        " COUNT(DISTINCT kp.standard) AS standards,"
        " COALESCE(SUM(kp.max_power_kw), 0) AS connector_power_kw,"
        " COALESCE(SUM(kp.cable_length_m IS NOT NULL), 0) AS cable_known,"
        " COALESCE(SUM(kp.cable_length_m), 0) AS cable_total_m,"
        " COALESCE(MAX(kp.max_power_kw), 0) AS fastest_kw"
        " FROM connectors kp"
        " JOIN charge_points kcp ON kcp.id = kp.charge_point_id"
        " GROUP BY kp.status ORDER BY kp.status").fetchall()
    plug_found = {str(r["plug_status"]): r for r in plug_source}
    plug_status_rows: list[Record] = []
    for plug_label in ("available", "charging", "reserved", "faulted", "offline"):
        plug_row = plug_found.get(plug_label)
        if plug_row is None:
            plug_status_rows.append({
                "plug_status": plug_label, "connectors": 0, "charge_points": 0,
                "sites": 0, "standards": 0, "connector_power_kw": 0,
                "cable_known": 0, "cable_total_m": 0, "fastest_kw": 0,
                "average_power_milli_kw": 0, "average_cable_milli_m": 0,
                "cable_known_permille": 0})
        else:
            plug_entry = typed_row(
                plug_row, ints=("connectors", "charge_points", "sites", "standards",
                                "connector_power_kw", "cable_known", "cable_total_m",
                                "fastest_kw"),
                strs=("plug_status",))
            plug_connectors = as_int(plug_entry, "connectors")
            plug_entry["average_power_milli_kw"] = average_milli(
                as_int(plug_entry, "connector_power_kw"), plug_connectors)
            plug_entry["average_cable_milli_m"] = (
                average_milli(as_int(plug_entry, "cable_total_m"),
                              as_int(plug_entry, "cable_known"))
                if as_int(plug_entry, "cable_known") else 0)
            plug_entry["cable_known_permille"] = permille_of(
                as_int(plug_entry, "cable_known"), plug_connectors)
            plug_status_rows.append(plug_entry)
    return {
        "statuses": plug_status_rows,
        "connectors": sum(as_int(r, "connectors") for r in plug_status_rows),
        "available_connectors": as_int(plug_status_rows[0], "connectors"),
        "faulted_connectors": as_int(plug_status_rows[3], "connectors"),
        "connector_power_kw": sum(as_int(r, "connector_power_kw")
                                  for r in plug_status_rows),
        "cable_known": sum(as_int(r, "cable_known") for r in plug_status_rows),
    }
