"""Session mix read models: connector yield and day-type charging."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def connector_yield(conn: sqlite3.Connection, yield_start: date,
                    yield_end: date, limit: int = 20) -> Record:
    """Revenue and energy per installed kW, connector by connector.

    Idle connectors still appear with zero yield: a plug earning
    nothing against its nameplate is exactly what this report exists
    to surface. Ranking is by revenue per kW, ties by connector id.
    """
    validate_limit(limit, maximum=500)
    yield_bounds = period_bounds(yield_start, yield_end)
    rows = conn.execute(
        "SELECT yp.id AS connector_id, yp.label AS label,"
        " yp.standard AS standard, yp.max_power_kw AS max_power_kw,"
        " yp.status AS status, ypoint.serial AS charge_point_serial,"
        " ysite.code AS site_code, COUNT(ys.id) AS sessions,"
        " COALESCE(SUM(ys.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ys.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(ys.idle_minutes), 0) AS idle_minutes"
        " FROM connectors yp"
        " JOIN charge_points ypoint ON ypoint.id = yp.charge_point_id"
        " JOIN sites ysite ON ysite.id = ypoint.site_id"
        " LEFT JOIN sessions ys ON ys.connector_id = yp.id"
        " AND ys.status = 'completed' AND ys.started_at >= ?"
        " AND ys.started_at < ?"
        " GROUP BY yp.id, yp.label, yp.standard, yp.max_power_kw,"
        " yp.status, ypoint.serial, ysite.code", yield_bounds).fetchall()
    yield_rows: list[Record] = []
    for row in rows:
        entry = typed_row(
            row, ints=("connector_id", "max_power_kw", "sessions",
                       "energy_mwh", "revenue_cents", "idle_minutes"),
            strs=("label", "standard", "status", "site_code",
                  "charge_point_serial"))
        nameplate = as_int(entry, "max_power_kw")
        entry["revenue_per_kw_milli_cents"] = average_milli(
            as_int(entry, "revenue_cents"), nameplate) if nameplate else 0
        entry["energy_per_kw_milli_mwh"] = average_milli(
            as_int(entry, "energy_mwh"), nameplate) if nameplate else 0
        yield_rows.append(entry)
    yield_rows.sort(key=lambda r: (-as_int(r, "revenue_per_kw_milli_cents"),
                                   as_int(r, "connector_id")))
    return {
        "period": period_pair(yield_start, yield_end),
        "connectors": yield_rows[:limit], "connector_total": len(yield_rows),
        "truncated": len(yield_rows) > limit, "limit": limit,
        "revenue_cents": sum(as_int(r, "revenue_cents") for r in yield_rows),
    }


def day_type_mix(conn: sqlite3.Connection, daytype_start: date,
                 daytype_end: date) -> Record:
    """Weekday against weekend completed charging, per active day.

    Averages divide by days that actually saw a completed session of
    that type, not calendar days, so a network closed on Sundays is
    not diluted by days it never traded.
    """
    daytype_bounds = period_bounds(daytype_start, daytype_end)
    rows = conn.execute(
        "SELECT CASE WHEN strftime('%w', dt.started_at) IN ('0', '6')"
        " THEN 'weekend' ELSE 'weekday' END AS day_type,"
        " COUNT(*) AS sessions,"
        " COUNT(DISTINCT substr(dt.started_at, 1, 10)) AS active_days,"
        " COALESCE(SUM(dt.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(dt.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(dt.idle_minutes), 0) AS idle_minutes"
        " FROM sessions dt WHERE dt.status = 'completed'"
        " AND dt.started_at >= ? AND dt.started_at < ? GROUP BY day_type",
        daytype_bounds).fetchall()
    found = {str(row["day_type"]): dict(row) for row in rows}
    total_revenue = sum(as_int(row, "revenue_cents") for row in found.values())
    kinds: list[Record] = []
    for label in ("weekday", "weekend"):
        cell = found.get(label, {"sessions": 0, "active_days": 0,
                                 "energy_mwh": 0, "revenue_cents": 0,
                                 "idle_minutes": 0})
        active = as_int(cell, "active_days")
        kinds.append({
            "day_type": label, "sessions": as_int(cell, "sessions"),
            "active_days": active, "energy_mwh": as_int(cell, "energy_mwh"),
            "revenue_cents": as_int(cell, "revenue_cents"),
            "idle_minutes": as_int(cell, "idle_minutes"), "traded": active > 0,
            "revenue_share_permille": permille_of(
                as_int(cell, "revenue_cents"), total_revenue),
            "sessions_per_active_day_milli": average_milli(
                as_int(cell, "sessions"), active) if active else 0,
            "revenue_per_active_day_milli_cents": average_milli(
                as_int(cell, "revenue_cents"), active) if active else 0})
    return {
        "period": period_pair(daytype_start, daytype_end), "day_types": kinds,
        "sessions": sum(as_int(row, "sessions") for row in kinds),
        "revenue_cents": total_revenue, "day_type_count": len(kinds),
        "energy_mwh": sum(as_int(row, "energy_mwh") for row in kinds),
    }


def linkage_mix(conn: sqlite3.Connection, link_start: date, link_end: date) -> Record:
    """What completed sessions are linked to, flag by flag.

    Vehicle, reservation, invoice, external id and roaming partner
    are independent flags, not a partition: one session can carry
    several, so shares are of all completed sessions and need not
    sum to a thousand. External ids are counted, never shown.
    """
    link_bounds = period_bounds(link_start, link_end)
    link_row = conn.execute(
        "SELECT COUNT(*) AS sessions, COALESCE(SUM(ls.vehicle_id IS NOT NULL), 0)"
        " AS with_vehicle,"
        " COALESCE(SUM(ls.reservation_id IS NOT NULL), 0) AS with_reservation,"
        " COALESCE(SUM(ls.invoice_id IS NOT NULL), 0) AS with_invoice,"
        " COALESCE(SUM(ls.external_id IS NOT NULL), 0) AS with_external_id,"
        " COALESCE(SUM(ls.roaming_partner_id IS NOT NULL), 0) AS with_partner,"
        " COALESCE(SUM(ls.customer_id IS NOT NULL), 0) AS with_customer,"
        " COALESCE(SUM(ls.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ls.amount_cents), 0) AS amount_cents"
        " FROM sessions ls WHERE ls.status = 'completed'"
        " AND ls.ended_at >= ? AND ls.ended_at < ?", link_bounds).fetchone()
    link_entry = typed_row(
        link_row, ints=("sessions", "with_vehicle", "with_reservation",
                        "with_invoice", "with_external_id", "with_partner",
                        "with_customer", "energy_mwh", "amount_cents"))
    link_sessions = as_int(link_entry, "sessions")
    for link_flag in ("vehicle", "reservation", "invoice", "external_id",
                      "partner", "customer"):
        link_entry[f"{link_flag}_permille"] = permille_of(
            as_int(link_entry, f"with_{link_flag}"), link_sessions)
    return {"period": period_pair(link_start, link_end), **link_entry}


def payer_mix(conn: sqlite3.Connection, payer_start: date, payer_end: date) -> Record:
    """Completed charging by who paid: customer, partner, or nobody named.

    Unattributed completed sessions should not exist -- start
    refuses a session with no payer -- so that row is an integrity
    signal kept visible at zero rather than assumed away.
    """
    payermix_bounds = period_bounds(payer_start, payer_end)
    payermix_source = conn.execute(
        "SELECT CASE WHEN spay.customer_id IS NOT NULL THEN 'customer'"
        " WHEN spay.roaming_partner_id IS NOT NULL THEN 'roaming'"
        " ELSE 'unattributed' END AS payer, COUNT(*) AS sessions,"
        " COALESCE(SUM(spay.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(spay.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(spay.idle_minutes), 0) AS idle_minutes"
        " FROM sessions spay WHERE spay.status = 'completed'"
        " AND spay.ended_at >= ? AND spay.ended_at < ? GROUP BY payer",
        payermix_bounds).fetchall()
    payermix_found = {str(r["payer"]): r for r in payermix_source}
    payermix_total = sum(int(r["sessions"]) for r in payermix_source)
    payermix_rows: list[Record] = []
    for payermix_label in ("customer", "roaming", "unattributed"):
        payermix_row = payermix_found.get(payermix_label)
        if payermix_row is None:
            payermix_rows.append({
                "payer": payermix_label, "sessions": 0, "energy_mwh": 0,
                "amount_cents": 0, "idle_minutes": 0, "share_permille": 0,
                "average_amount_milli_cents": 0})
        else:
            payermix_entry = typed_row(
                payermix_row, ints=("sessions", "energy_mwh", "amount_cents",
                                 "idle_minutes"), strs=("payer",))
            payermix_sessions = as_int(payermix_entry, "sessions")
            payermix_entry["share_permille"] = permille_of(payermix_sessions, payermix_total)
            payermix_entry["average_amount_milli_cents"] = average_milli(
                as_int(payermix_entry, "amount_cents"), payermix_sessions)
            payermix_rows.append(payermix_entry)
    return {
        "period": period_pair(payer_start, payer_end), "payers": payermix_rows,
        "sessions": payermix_total,
    }


def value_bands(conn: sqlite3.Connection, value_start: date, value_end: date) -> Record:
    """Completed sessions by amount band, free sessions named.

    A zero-amount completed session is either a deliberate free
    tariff or a pricing hole; the band keeps it countable instead
    of letting it dilute the lowest paid band.
    """
    value_bounds = period_bounds(value_start, value_end)
    value_source = conn.execute(
        "SELECT CASE WHEN vs.amount_cents = 0 THEN 'free'"
        " WHEN vs.amount_cents < 500 THEN 'under_500'"
        " WHEN vs.amount_cents < 1000 THEN '500_to_999'"
        " WHEN vs.amount_cents < 2000 THEN '1000_to_1999'"
        " ELSE '2000_plus' END AS value_band, COUNT(*) AS sessions,"
        " COALESCE(SUM(vs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(vs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(vs.tax_cents), 0) AS tax_cents"
        " FROM sessions vs WHERE vs.status = 'completed'"
        " AND vs.ended_at >= ? AND vs.ended_at < ? GROUP BY value_band",
        value_bounds).fetchall()
    value_found = {str(r["value_band"]): r for r in value_source}
    value_total = sum(int(r["sessions"]) for r in value_source)
    value_entries: list[Record] = []
    for value_label in ("free", "under_500", "500_to_999", "1000_to_1999",
                        "2000_plus"):
        value_row = value_found.get(value_label)
        if value_row is None:
            value_entries.append({
                "value_band": value_label, "sessions": 0, "amount_cents": 0, "tax_cents": 0,
                "energy_mwh": 0, "share_permille": 0, "average_amount_milli_cents": 0})
        else:
            value_entry = typed_row(
                value_row, ints=("sessions", "amount_cents", "energy_mwh", "tax_cents"),
                strs=("value_band",))
            value_sessions = as_int(value_entry, "sessions")
            value_entry["share_permille"] = permille_of(value_sessions, value_total)
            value_entry["average_amount_milli_cents"] = average_milli(
                as_int(value_entry, "amount_cents"), value_sessions)
            value_entries.append(value_entry)
    return {
        "period": period_pair(value_start, value_end), "bands": value_entries,
        "sessions": value_total,
        "amount_cents": sum(as_int(r, "amount_cents") for r in value_entries),
    }


def weekday_profile(conn: sqlite3.Connection, sday_start: date,
                    sday_end: date) -> Record:
    """Completed charging by start weekday, weekend share named.

    Weekday commuter charging and weekend leisure charging price
    and staff differently; the profile keeps them apart instead of
    averaging the week into one daily figure.
    """
    sday_bounds = period_bounds(sday_start, sday_end)
    sday_source = conn.execute(
        "SELECT CAST(strftime('%w', sw.started_at) AS INTEGER) AS weekday, COUNT(*) AS sessions,"
        " COALESCE(SUM(sw.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(sw.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(sw.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT sw.customer_id) AS customers,"
        " COUNT(DISTINCT sw.connector_id) AS connectors"
        " FROM sessions sw WHERE sw.status = 'completed'"
        " AND sw.started_at >= ? AND sw.started_at < ? GROUP BY weekday",
        sday_bounds).fetchall()
    sday_found = {int(r["weekday"]): r for r in sday_source}
    sday_total = sum(int(r["sessions"]) for r in sday_source)
    sday_rows: list[Record] = []
    for sday_number, sday_label in ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                                    (4, "thursday"), (5, "friday"),
                                    (6, "saturday"), (0, "sunday")):
        sday_row = sday_found.get(sday_number)
        if sday_row is None:
            sday_rows.append({
                "weekday": sday_label, "sessions": 0, "energy_mwh": 0,
                "amount_cents": 0, "idle_minutes": 0, "customers": 0,
                "connectors": 0, "share_permille": 0,
                "average_energy_milli_mwh": 0})
        else:
            sday_entry = typed_row(
                sday_row, ints=("sessions", "energy_mwh", "amount_cents",
                                "idle_minutes", "customers", "connectors"))
            sday_sessions = as_int(sday_entry, "sessions")
            sday_entry["weekday"] = sday_label
            sday_entry["share_permille"] = permille_of(sday_sessions, sday_total)
            sday_entry["average_energy_milli_mwh"] = average_milli(
                as_int(sday_entry, "energy_mwh"), sday_sessions)
            sday_rows.append(sday_entry)
    sday_busiest = max(sday_rows, key=lambda r: as_int(r, "sessions"))
    return {
        "period": period_pair(sday_start, sday_end), "weekdays": sday_rows,
        "sessions": sday_total, "busiest_weekday": sday_busiest["weekday"],
        "weekend_sessions": as_int(sday_rows[5], "sessions")
        + as_int(sday_rows[6], "sessions"),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in sday_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in sday_rows),
    }


def stop_hour_profile(conn: sqlite3.Connection, stop_start: date,
                      stop_end: date) -> Record:
    """Completed sessions by stop hour, idle dwell beside volume.

    Stop hour is when plugs free up and idle fees accrue; a peak
    stop hour with heavy idle is a turnover problem the start-hour
    profile cannot see.
    """
    stop_bounds = period_bounds(stop_start, stop_end)
    stop_source = conn.execute(
        "SELECT CAST(strftime('%H', se.ended_at) AS INTEGER) AS stop_hour, COUNT(*) AS sessions,"
        " COALESCE(SUM(se.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(se.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(se.idle_minutes), 0) AS idle_minutes,"
        " COALESCE(SUM(se.idle_minutes > 0), 0) AS idle_sessions"
        " FROM sessions se WHERE se.status = 'completed'"
        " AND se.ended_at >= ? AND se.ended_at < ? GROUP BY stop_hour",
        stop_bounds).fetchall()
    stop_found = {int(r["stop_hour"]): r for r in stop_source}
    stop_total = sum(int(r["sessions"]) for r in stop_source)
    stop_rows: list[Record] = []
    for stop_label in range(24):
        stop_row = stop_found.get(stop_label)
        if stop_row is None:
            stop_rows.append({
                "stop_hour": stop_label, "sessions": 0, "energy_mwh": 0,
                "amount_cents": 0, "idle_minutes": 0, "idle_sessions": 0,
                "share_permille": 0, "idle_permille": 0})
        else:
            stop_entry = typed_row(
                stop_row, ints=("stop_hour", "sessions", "energy_mwh",
                                "amount_cents", "idle_minutes", "idle_sessions"))
            stop_sessions = as_int(stop_entry, "sessions")
            stop_entry["share_permille"] = permille_of(stop_sessions, stop_total)
            stop_entry["idle_permille"] = permille_of(
                as_int(stop_entry, "idle_sessions"), stop_sessions)
            stop_rows.append(stop_entry)
    stop_peak = max(stop_rows, key=lambda r: as_int(r, "sessions"))
    return {
        "period": period_pair(stop_start, stop_end), "hours": stop_rows,
        "sessions": stop_total, "peak_hour": stop_peak["stop_hour"],
        "idle_minutes": sum(as_int(r, "idle_minutes") for r in stop_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in stop_rows),
    }
