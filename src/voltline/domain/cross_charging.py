"""Cross-charging reports: tariffs, vehicles and bookings against sessions."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, label_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero, average_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def tariff_currency_sessions(conn: sqlite3.Connection,
                             currency_start: date, currency_end: date) -> Record:
    """Completed sessions by tariff currency in a period.

          Currency mix counts tariffs; this counts what each currency
          actually sold, so a dormant foreign tariff cannot read as
          exposure. Amounts stay in their own currency units and are
          never summed across currencies in the totals.
    """
    currency_bounds = period_bounds(currency_start, currency_end)
    currency_source = conn.execute(
        "SELECT tf.currency AS currency, COUNT(DISTINCT tf.id) AS tariffs,"
        " COUNT(cs.id) AS sessions,"
        " COALESCE(SUM(cs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(cs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(cs.tax_cents), 0) AS tax_cents"
        " FROM tariffs tf LEFT JOIN sessions cs ON cs.tariff_id = tf.id"
        " AND cs.status = 'completed' AND cs.ended_at >= ?"
        " AND cs.ended_at < ? GROUP BY currency"
        " ORDER BY sessions DESC, currency", currency_bounds).fetchall()
    currency_total = sum(int(r["sessions"]) for r in currency_source)
    currency_rows = label_rows(currency_source,
                               ints=("tariffs", "sessions", "energy_mwh", "amount_cents",
                                   "tax_cents"), strs=("currency",))
    for currency_entry in currency_rows:
        currency_entry["session_share_permille"] = permille_of(
            as_int(currency_entry, "sessions"), currency_total)
        currency_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(currency_entry, "amount_cents"), as_int(currency_entry, "sessions"))
    return {
        "period": period_pair(currency_start, currency_end), "currencies": currency_rows,
        "sessions": currency_total,
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in currency_rows),
    }


def vehicle_make_sessions(conn: sqlite3.Connection, make_start: date, make_end: date) -> Record:
    """Completed sessions by vehicle make in a period.

          Fleet mix counts registered vehicles; this counts which makes
          actually charge. Sessions with no vehicle recorded are their
          own row, because folding them into an unknown make would
          invent a fleet that may not exist.
    """
    make_bounds = period_bounds(make_start, make_end)
    make_source = conn.execute(
        "SELECT CASE WHEN ms.vehicle_id IS NULL THEN 'no_vehicle'"
        " ELSE COALESCE(vh.make, 'unknown_make') END AS make,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(ms.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ms.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT ms.customer_id) AS customers,"
        " COUNT(DISTINCT ms.vehicle_id) AS vehicles"
        " FROM sessions ms LEFT JOIN vehicles vh ON vh.id = ms.vehicle_id"
        " WHERE ms.status = 'completed' AND ms.ended_at >= ?"
        " AND ms.ended_at < ? GROUP BY make ORDER BY sessions DESC, make",
        make_bounds).fetchall()
    make_total = sum(int(r["sessions"]) for r in make_source)
    make_rows = label_rows(make_source,
                           ints=("sessions", "energy_mwh", "amount_cents", "customers",
                               "vehicles"), strs=("make",))
    for make_entry in make_rows:
        make_entry["session_share_permille"] = permille_of(
            as_int(make_entry, "sessions"), make_total)
        make_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(make_entry, "energy_mwh"), as_int(make_entry, "sessions"))
    return {
        "period": period_pair(make_start, make_end), "makes": make_rows,
        "sessions": make_total,
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in make_rows),
    }


def connector_standard_meter_power(conn: sqlite3.Connection,
                                   stdmeter_start: date, stdmeter_end: date) -> Record:
    """Meter reading power by connector standard in a period.

          Nameplate bands say what a plug could deliver; meter samples
          say what it did deliver. Readings without power are counted
          apart from the average so missing telemetry cannot drag a
          standard's delivered power toward zero.
    """
    stdmeter_bounds = period_bounds(stdmeter_start, stdmeter_end)
    stdmeter_source = conn.execute(
        "SELECT cn.standard AS standard, COUNT(mr.id) AS readings,"
        " COUNT(DISTINCT mr.session_id) AS sessions,"
        " COALESCE(SUM(mr.power_kw_milli IS NOT NULL), 0) AS power_known,"
        " COALESCE(SUM(mr.power_kw_milli), 0) AS power_total_milli_kw,"
        " COALESCE(MAX(mr.power_kw_milli), 0) AS peak_power_milli_kw"
        " FROM connectors cn JOIN sessions mt ON mt.connector_id = cn.id"
        " LEFT JOIN meter_readings mr ON mr.session_id = mt.id"
        " AND mr.recorded_at >= ? AND mr.recorded_at < ?"
        " GROUP BY standard", stdmeter_bounds).fetchall()
    stdmeter_total = sum(int(r["readings"]) for r in stdmeter_source)
    stdmeter_rows = band_rows(stdmeter_source, key="standard",
                              labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                              ints=("readings", "sessions", "power_known",
                                  "power_total_milli_kw", "peak_power_milli_kw"))
    for stdmeter_entry in stdmeter_rows:
        stdmeter_entry["average_power_milli_kw"] = average_or_zero(
            as_int(stdmeter_entry, "power_total_milli_kw"),
            as_int(stdmeter_entry, "power_known"))
        stdmeter_entry["power_known_permille"] = permille_of(
            as_int(stdmeter_entry, "power_known"), as_int(stdmeter_entry, "readings"))
        del stdmeter_entry["power_total_milli_kw"]
    return {
        "period": period_pair(stdmeter_start, stdmeter_end), "standards": stdmeter_rows,
        "readings": stdmeter_total,
        "peak_power_milli_kw": max(
            (as_int(r, "peak_power_milli_kw") for r in stdmeter_rows), default=0),
    }


def reservation_hold_fee_sessions(conn: sqlite3.Connection,
                                  holdsession_start: date, holdsession_end: date) -> Record:
    """Linked session outcomes by reservation hold fee band.

          Hold fees exist to make bookings real; this checks whether
          paid holds convert into completed charging more often than
          free ones. Only reservations that produced a session count,
          so the comparison is conversion quality, not booking volume.
    """
    holdsession_bounds = period_bounds(holdsession_start, holdsession_end)
    holdsession_source = conn.execute(
        "SELECT CASE WHEN rb.hold_fee_cents = 0 THEN 'free'"
        " WHEN rb.hold_fee_cents < 500 THEN 'under_500'"
        " ELSE '500_plus' END AS hold_band,"
        " COUNT(DISTINCT rb.id) AS reservations, COUNT(hs.id) AS sessions,"
        " COALESCE(SUM(hs.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(hs.status = 'active'), 0) AS active,"
        " COALESCE(SUM(hs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(hs.amount_cents), 0) AS amount_cents"
        " FROM reservations rb JOIN sessions hs ON hs.reservation_id = rb.id"
        " WHERE rb.starts_at >= ? AND rb.starts_at < ? GROUP BY hold_band",
        holdsession_bounds).fetchall()
    holdsession_total = sum(int(r["sessions"]) for r in holdsession_source)
    holdsession_rows = band_rows(holdsession_source, key="hold_band",
                                 labels=("free", "under_500", "500_plus"),
                                 ints=("reservations", "sessions", "completed", "active",
                                     "energy_mwh", "amount_cents"))
    for holdsession_entry in holdsession_rows:
        holdsession_entry["completion_permille"] = permille_of(
            as_int(holdsession_entry, "completed"), as_int(holdsession_entry, "sessions"))
        holdsession_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(holdsession_entry, "amount_cents"), as_int(holdsession_entry, "completed"))
    return {
        "period": period_pair(holdsession_start, holdsession_end), "bands": holdsession_rows,
        "sessions": holdsession_total,
        "completed": sum(as_int(r, "completed") for r in holdsession_rows),
    }


def tariff_idle_fee_sessions(conn: sqlite3.Connection,
                             idlefee_start: date, idlefee_end: date) -> Record:
    """Idle dwell by tariff idle fee band in a period.

          Idle fees only work if drivers move; banding dwell by the fee
          that was supposed to prevent it shows whether higher fees buy
          shorter blocking or merely charge for the same behaviour.
          Free-idle tariffs are their own band, not a zero average.
    """
    idlefee_bounds = period_bounds(idlefee_start, idlefee_end)
    idlefee_source = conn.execute(
        "SELECT CASE WHEN tf.idle_fee_cents_per_min = 0 THEN 'free'"
        " WHEN tf.idle_fee_cents_per_min < 5 THEN 'under_5'"
        " WHEN tf.idle_fee_cents_per_min < 15 THEN '5_to_14'"
        " ELSE '15_plus' END AS idle_band,"
        " COUNT(DISTINCT tf.id) AS tariffs, COUNT(idl.id) AS sessions,"
        " COALESCE(SUM(idl.idle_minutes), 0) AS idle_minutes,"
        " COALESCE(SUM(idl.idle_minutes > 0), 0) AS idle_sessions,"
        " COALESCE(SUM(idl.amount_cents), 0) AS amount_cents"
        " FROM tariffs tf LEFT JOIN sessions idl ON idl.tariff_id = tf.id"
        " AND idl.status = 'completed' AND idl.ended_at >= ?"
        " AND idl.ended_at < ? GROUP BY idle_band", idlefee_bounds).fetchall()
    idlefee_total = sum(int(r["sessions"]) for r in idlefee_source)
    idlefee_rows = band_rows(idlefee_source, key="idle_band",
                             labels=("free", "under_5", "5_to_14", "15_plus"),
                             ints=("tariffs", "sessions", "idle_minutes", "idle_sessions",
                                 "amount_cents"))
    for idlefee_entry in idlefee_rows:
        idlefee_entry["idle_permille"] = permille_of(
            as_int(idlefee_entry, "idle_sessions"), as_int(idlefee_entry, "sessions"))
        idlefee_entry["average_idle_milli_minutes"] = average_milli_or_zero(
            as_int(idlefee_entry, "idle_minutes"), as_int(idlefee_entry, "sessions"))
    return {
        "period": period_pair(idlefee_start, idlefee_end), "bands": idlefee_rows,
        "sessions": idlefee_total,
        "idle_minutes": sum(as_int(r, "idle_minutes") for r in idlefee_rows),
    }


def vehicle_battery_session_energy(conn: sqlite3.Connection,
                                   battery_start: date, battery_end: date) -> Record:
    """Completed session energy by vehicle battery band.

          Capacity bands count registered vehicles; this measures how
          much energy each band actually takes per session, which is
          what dwell and pricing assumptions depend on. Sessions with
          no vehicle recorded stay apart from unknown capacity.
    """
    battery_bounds = period_bounds(battery_start, battery_end)
    battery_source = conn.execute(
        "SELECT CASE WHEN bs.vehicle_id IS NULL THEN 'no_vehicle'"
        " WHEN vh.battery_capacity_kwh IS NULL THEN 'unknown'"
        " WHEN vh.battery_capacity_kwh < 40 THEN 'under_40'"
        " WHEN vh.battery_capacity_kwh < 70 THEN '40_to_69'"
        " WHEN vh.battery_capacity_kwh < 100 THEN '70_to_99'"
        " ELSE '100_plus' END AS battery_band,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(bs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(bs.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT bs.vehicle_id) AS vehicles"
        " FROM sessions bs LEFT JOIN vehicles vh ON vh.id = bs.vehicle_id"
        " WHERE bs.status = 'completed' AND bs.ended_at >= ?"
        " AND bs.ended_at < ? GROUP BY battery_band", battery_bounds).fetchall()
    battery_energy_total = sum(
        int(r["energy_mwh"]) for r in battery_source)
    battery_total = sum(int(r["sessions"]) for r in battery_source)
    battery_rows = band_rows(battery_source, key="battery_band",
                             labels=("no_vehicle", "unknown", "under_40", "40_to_69",
                                 "70_to_99", "100_plus"),
                             ints=("sessions", "energy_mwh", "amount_cents", "vehicles"))
    for battery_entry in battery_rows:
        battery_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(battery_entry, "energy_mwh"), as_int(battery_entry, "sessions"))
        battery_entry["energy_share_permille"] = permille_of(
            as_int(battery_entry, "energy_mwh"), battery_energy_total)
    return {
        "period": period_pair(battery_start, battery_end), "bands": battery_rows,
        "sessions": battery_total,
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in battery_rows),
    }
