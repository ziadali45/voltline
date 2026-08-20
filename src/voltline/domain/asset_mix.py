"""Connector standard mix: installed base against vehicle demand.

Split from asset_insights: scorecards describe one site or charge
point, while the standard mix is a network-wide planning read model
joining connectors, vehicles and completed charging by plug type.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, totals_of
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def standard_mix(conn: sqlite3.Connection, start_day: date, end_day: date) -> Record:
    """Plug standards: installed base, vehicle demand and charging.

    A standard with vehicles but no connectors, or connectors but no
    sessions, still appears, because that mismatch is the point.
    """
    mix_bounds = period_bounds(start_day, end_day)
    installed = {
        str(row["standard"]): dict(row)
        for row in conn.execute(
            "SELECT standard, COUNT(*) AS connectors,"
            " COALESCE(SUM(max_power_kw), 0) AS installed_kw,"
            " COALESCE(SUM(status = 'available'), 0) AS available_connectors,"
            " COALESCE(SUM(status = 'faulted'), 0) AS faulted FROM connectors"
            " GROUP BY standard"
        ).fetchall()
    }
    charging = {
        str(row["standard"]): dict(row)
        for row in conn.execute(
            "SELECT charging_plug.standard AS standard, COUNT(*) AS sessions,"
            " COALESCE(SUM(charging_session.energy_mwh), 0) AS energy_mwh,"
            " COALESCE(SUM(charging_session.amount_cents), 0) AS revenue_cents,"
            " COALESCE(SUM(charging_session.idle_minutes), 0) AS idle_minutes"
            " FROM sessions charging_session JOIN connectors charging_plug"
            " ON charging_plug.id = charging_session.connector_id"
            " WHERE charging_session.status = 'completed'"
            " AND charging_session.ended_at >= ?"
            " AND charging_session.ended_at < ? GROUP BY charging_plug.standard",
            mix_bounds,
        ).fetchall()
    }
    vehicle_rows = conn.execute(
        "SELECT COALESCE(connector_standard, 'unknown') AS standard,"
        " COUNT(*) AS vehicles FROM vehicles GROUP BY connector_standard"
    ).fetchall()
    vehicles = {str(row["standard"]): int(row["vehicles"]) for row in vehicle_rows}
    total_energy = sum(as_int(row, "energy_mwh") for row in charging.values())
    total_revenue = sum(as_int(row, "revenue_cents") for row in charging.values())
    standards: list[Record] = []
    for standard in sorted(set(installed) | set(charging) | set(vehicles)):
        base = installed.get(
            standard, {"connectors": 0, "installed_kw": 0, "available_connectors": 0, "faulted": 0}
        )
        use = charging.get(
            standard, {"sessions": 0, "energy_mwh": 0, "revenue_cents": 0, "idle_minutes": 0}
        )
        sessions = as_int(use, "sessions")
        standards.append(
            {
                "standard": standard,
                "connectors": as_int(base, "connectors"),
                "installed_kw": as_int(base, "installed_kw"),
                "available": as_int(base, "available_connectors"),
                "faulted": as_int(base, "faulted"),
                "vehicles": vehicles.get(standard, 0),
                "sessions": sessions,
                "energy_mwh": as_int(use, "energy_mwh"),
                "revenue_cents": as_int(use, "revenue_cents"),
                "idle_minutes": as_int(use, "idle_minutes"),
                "energy_share_permille": round_ratio(as_int(use, "energy_mwh") * 1000, total_energy)
                if total_energy
                else 0,
                "revenue_share_permille": round_ratio(
                    as_int(use, "revenue_cents") * 1000, total_revenue
                )
                if total_revenue
                else 0,
                "average_amount_milli_cents": average_milli(as_int(use, "revenue_cents"), sessions)
                if sessions
                else 0,
            }
        )
    return {
        "period": period_pair(start_day, end_day),
        "standards": standards,
        **totals_of(standards, ("connectors", "installed_kw", "vehicles", "sessions")),
        "energy_mwh": total_energy,
        "revenue_cents": total_revenue,
    }
