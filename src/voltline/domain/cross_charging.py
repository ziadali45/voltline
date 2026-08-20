"""Cross-charging reports: tariffs, vehicles and bookings against sessions."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import cast

from voltline.domain.common import (
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    as_int,
    period_bands,
    period_labels,
)
from voltline.specs_network import CONNECTOR_STANDARDS
from voltline.store import Record


def tariff_currency_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff currency in a period.

    Currency mix counts tariffs; this counts what each currency
    actually sold, so a dormant foreign tariff cannot read as
    exposure. Amounts stay in their own currency units and are
    never summed across currencies in the totals.
    """
    return period_labels(
        conn,
        "SELECT tf.currency AS currency, COUNT(DISTINCT tf.id) AS "
        "tariffs, COUNT(cs.id) AS sessions, COALESCE(SUM(cs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(cs.amount_cents), 0) AS amount_cents, COALESCE(SUM(cs.tax_cents), 0) "
        "AS tax_cents FROM tariffs tf LEFT JOIN sessions cs ON cs.tariff_id = tf.id AND "
        "cs.status = 'completed' AND cs.ended_at >= ? AND cs.ended_at < ? GROUP BY currency "
        "ORDER BY sessions DESC, currency",
        start,
        end,
        rows_key="currencies",
        strs=("currency",),
        totals=("energy_mwh", "sessions"),
        ints=("tariffs", "sessions", "energy_mwh", "amount_cents", "tax_cents"),
        derived=(SESSION_SHARE, SESSION_AMOUNT_AVERAGE),
    )


def vehicle_make_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle make in a period.

    Fleet mix counts registered vehicles; this counts which makes
    actually charge. Sessions with no vehicle recorded are their
    own row, because folding them into an unknown make would
    invent a fleet that may not exist.
    """
    return period_labels(
        conn,
        "SELECT CASE WHEN ms.vehicle_id IS NULL THEN 'no_vehicle' ELSE "
        "COALESCE(vh.make, 'unknown_make') END AS make, COUNT(*) AS sessions, "
        "COALESCE(SUM(ms.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(ms.amount_cents), 0) "
        "AS amount_cents, COUNT(DISTINCT ms.customer_id) AS customers, COUNT(DISTINCT "
        "ms.vehicle_id) AS vehicles FROM sessions ms LEFT JOIN vehicles vh ON vh.id = "
        "ms.vehicle_id WHERE ms.status = 'completed' AND ms.ended_at >= ? AND ms.ended_at < "
        "? GROUP BY make ORDER BY sessions DESC, make",
        start,
        end,
        rows_key="makes",
        strs=("make",),
        totals=("energy_mwh", "sessions"),
        ints=("sessions", "energy_mwh", "amount_cents", "customers", "vehicles"),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE),
    )


def connector_standard_meter_power(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter reading power by connector standard in a period.

    Nameplate bands say what a plug could deliver; meter samples
    say what it did deliver. Readings without power are counted
    apart from the average so missing telemetry cannot drag a
    standard's delivered power toward zero.
    """
    report = period_bands(
        conn,
        "SELECT cn.standard AS standard, COUNT(mr.id) AS readings, "
        "COUNT(DISTINCT mr.session_id) AS sessions, COALESCE(SUM(mr.power_kw_milli IS NOT "
        "NULL), 0) AS power_known, COALESCE(SUM(mr.power_kw_milli), 0) AS "
        "power_total_milli_kw, COALESCE(MAX(mr.power_kw_milli), 0) AS peak_power_milli_kw "
        "FROM connectors cn JOIN sessions mt ON mt.connector_id = cn.id LEFT JOIN "
        "meter_readings mr ON mr.session_id = mt.id AND mr.recorded_at >= ? AND "
        "mr.recorded_at < ? GROUP BY standard",
        start,
        end,
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        totals=("readings",),
        drop=("power_total_milli_kw",),
        ints=("readings", "sessions", "power_known", "power_total_milli_kw", "peak_power_milli_kw"),
        derived=(
            ("average_power_milli_kw", "avg", "power_total_milli_kw", "power_known"),
            ("power_known_permille", "permille", "power_known", "readings"),
        ),
    )
    standards = cast(list[Record], report["standards"])
    report["peak_power_milli_kw"] = max(
        (as_int(row, "peak_power_milli_kw") for row in standards), default=0
    )
    return report


def reservation_hold_fee_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Linked session outcomes by reservation hold fee band.

    Hold fees exist to make bookings real; this checks whether
    paid holds convert into completed charging more often than
    free ones. Only reservations that produced a session count,
    so the comparison is conversion quality, not booking volume.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN rb.hold_fee_cents = 0 THEN 'free' WHEN "
        "rb.hold_fee_cents < 500 THEN 'under_500' ELSE '500_plus' END AS hold_band, "
        "COUNT(DISTINCT rb.id) AS reservations, COUNT(hs.id) AS sessions, "
        "COALESCE(SUM(hs.status = 'completed'), 0) AS completed, COALESCE(SUM(hs.status = "
        "'active'), 0) AS active, COALESCE(SUM(hs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(hs.amount_cents), 0) AS amount_cents FROM reservations rb JOIN "
        "sessions hs ON hs.reservation_id = rb.id WHERE rb.starts_at >= ? AND rb.starts_at "
        "< ? GROUP BY hold_band",
        start,
        end,
        rows_key="bands",
        key="hold_band",
        labels=("free", "under_500", "500_plus"),
        totals=("completed", "sessions"),
        ints=("reservations", "sessions", "completed", "active", "energy_mwh", "amount_cents"),
        derived=(
            ("completion_permille", "permille", "completed", "sessions"),
            ("average_amount_milli_cents", "avg_milli", "amount_cents", "completed"),
        ),
    )


def tariff_idle_fee_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Idle dwell by tariff idle fee band in a period.

    Idle fees only work if drivers move; banding dwell by the fee
    that was supposed to prevent it shows whether higher fees buy
    shorter blocking or merely charge for the same behaviour.
    Free-idle tariffs are their own band, not a zero average.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN tf.idle_fee_cents_per_min = 0 THEN 'free' "
        "WHEN tf.idle_fee_cents_per_min < 5 THEN 'under_5' WHEN tf.idle_fee_cents_per_min < "
        "15 THEN '5_to_14' ELSE '15_plus' END AS idle_band, COUNT(DISTINCT tf.id) AS "
        "tariffs, COUNT(idl.id) AS sessions, COALESCE(SUM(idl.idle_minutes), 0) AS "
        "idle_minutes, COALESCE(SUM(idl.idle_minutes > 0), 0) AS idle_sessions, "
        "COALESCE(SUM(idl.amount_cents), 0) AS amount_cents FROM tariffs tf LEFT JOIN "
        "sessions idl ON idl.tariff_id = tf.id AND idl.status = 'completed' AND "
        "idl.ended_at >= ? AND idl.ended_at < ? GROUP BY idle_band",
        start,
        end,
        rows_key="bands",
        key="idle_band",
        labels=("free", "under_5", "5_to_14", "15_plus"),
        totals=("idle_minutes", "sessions"),
        ints=("tariffs", "sessions", "idle_minutes", "idle_sessions", "amount_cents"),
        derived=(
            ("idle_permille", "permille", "idle_sessions", "sessions"),
            ("average_idle_milli_minutes", "avg_milli", "idle_minutes", "sessions"),
        ),
    )


def vehicle_battery_session_energy(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed session energy by vehicle battery band.

    Capacity bands count registered vehicles; this measures how
    much energy each band actually takes per session, which is
    what dwell and pricing assumptions depend on. Sessions with
    no vehicle recorded stay apart from unknown capacity.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN bs.vehicle_id IS NULL THEN 'no_vehicle' WHEN "
        "vh.battery_capacity_kwh IS NULL THEN 'unknown' WHEN vh.battery_capacity_kwh < 40 "
        "THEN 'under_40' WHEN vh.battery_capacity_kwh < 70 THEN '40_to_69' WHEN "
        "vh.battery_capacity_kwh < 100 THEN '70_to_99' ELSE '100_plus' END AS battery_band, "
        "COUNT(*) AS sessions, COALESCE(SUM(bs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(bs.amount_cents), 0) AS amount_cents, COUNT(DISTINCT bs.vehicle_id) "
        "AS vehicles FROM sessions bs LEFT JOIN vehicles vh ON vh.id = bs.vehicle_id WHERE "
        "bs.status = 'completed' AND bs.ended_at >= ? AND bs.ended_at < ? GROUP BY "
        "battery_band",
        start,
        end,
        rows_key="bands",
        key="battery_band",
        labels=("no_vehicle", "unknown", "under_40", "40_to_69", "70_to_99", "100_plus"),
        totals=("energy_mwh", "sessions"),
        ints=("sessions", "energy_mwh", "amount_cents", "vehicles"),
        derived=(
            SESSION_ENERGY_AVERAGE,
            ("energy_share_permille", "share", "energy_mwh", "energy_mwh"),
        ),
    )


def tariff_energy_rate_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff energy-rate band in a period.

    Fee bands show the fixed part of pricing; the per-kWh rate is
    what drivers compare, so this bands sold energy by that rate.
    A free-rate tariff still appears, because its sessions earn
    only fees and would otherwise hide inside a cheap average.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN ert.energy_rate_cents_per_kwh = 0 THEN "
        "'free_rate' WHEN ert.energy_rate_cents_per_kwh < 30 THEN 'under_30' WHEN "
        "ert.energy_rate_cents_per_kwh < 50 THEN '30_to_49' ELSE '50_plus' END AS rate_band, "
        "COUNT(DISTINCT ert.id) AS tariffs, COUNT(ers.id) AS sessions, "
        "COALESCE(SUM(ers.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(ers.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(ers.tax_cents), 0) AS tax_cents, "
        "COUNT(DISTINCT ers.customer_id) AS customers, COALESCE(MAX(ers.energy_mwh), 0) AS "
        "peak_session_energy_mwh, COALESCE(SUM(ers.idle_minutes), 0) AS idle_minutes FROM "
        "tariffs ert LEFT JOIN sessions ers ON ers.tariff_id = ert.id AND "
        "ers.status = 'completed' AND ers.ended_at >= ? AND ers.ended_at < ? "
        "GROUP BY rate_band",
        start,
        end,
        rows_key="bands",
        key="rate_band",
        labels=("free_rate", "under_30", "30_to_49", "50_plus"),
        totals=("sessions", "energy_mwh", "amount_cents"),
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "customers",
            "peak_session_energy_mwh",
            "idle_minutes",
        ),
        derived=(SESSION_SHARE, SESSION_AMOUNT_AVERAGE),
    )


def vehicle_connector_match_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle-to-plug standard match.

    Starting a session refuses a known plug mismatch, so a
    mismatched row can only be imported or legacy history — which
    is exactly why it is counted apart instead of assumed away.
    Vehicles with no recorded standard are their own row: they
    charged, but nobody verified what they fit.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN vms.vehicle_id IS NULL THEN 'no_vehicle' "
        "WHEN vmv.connector_standard IS NULL THEN 'standard_unknown' WHEN "
        "vmv.connector_standard = vmc.standard THEN 'matched' ELSE 'mismatched' END AS "
        "match_band, COUNT(*) AS sessions, COALESCE(SUM(vms.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(vms.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(vms.idle_minutes), 0) AS idle_minutes, "
        "COALESCE(SUM(vms.idle_minutes > 0), 0) AS idle_sessions, "
        "COUNT(DISTINCT vms.vehicle_id) AS vehicles, COUNT(DISTINCT vms.connector_id) AS "
        "connectors FROM sessions vms LEFT JOIN vehicles vmv ON vmv.id = vms.vehicle_id "
        "JOIN connectors vmc ON vmc.id = vms.connector_id WHERE vms.status = 'completed' "
        "AND vms.ended_at >= ? AND vms.ended_at < ? GROUP BY match_band",
        start,
        end,
        rows_key="bands",
        key="match_band",
        labels=("no_vehicle", "standard_unknown", "matched", "mismatched"),
        totals=("sessions", "energy_mwh", "idle_minutes"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "idle_sessions",
            "vehicles",
            "connectors",
        ),
        derived=(
            SESSION_ENERGY_AVERAGE,
            ("idle_permille", "permille", "idle_sessions", "sessions"),
        ),
    )


def connector_vehicle_power_headroom(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by plug power against vehicle charge limit.

    A plug far above the car's limit wastes rapid capacity; a plug
    below it makes the bay, not the car, the bottleneck. Banding
    the ratio with dwell minutes shows which side of that trade
    each session sat on, instead of averaging the two away.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN phs.vehicle_id IS NULL THEN 'no_vehicle' "
        "WHEN phv.max_charge_kw IS NULL THEN 'vehicle_power_unknown' WHEN "
        "phc.max_power_kw * 2 < phv.max_charge_kw THEN 'plug_under_half' WHEN "
        "phc.max_power_kw < phv.max_charge_kw THEN 'plug_below_vehicle' WHEN "
        "phc.max_power_kw < phv.max_charge_kw * 2 THEN 'plug_within_double' ELSE "
        "'plug_double_plus' END AS headroom_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(phs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(phs.amount_cents), 0) AS amount_cents, COALESCE(SUM(CAST(ROUND("
        "(julianday(phs.ended_at) - julianday(phs.started_at)) * 1440) AS INTEGER)), 0) AS "
        "duration_minutes, COUNT(DISTINCT phs.vehicle_id) AS vehicles, "
        "COUNT(DISTINCT phs.connector_id) AS connectors FROM sessions phs LEFT JOIN "
        "vehicles phv ON phv.id = phs.vehicle_id JOIN connectors phc ON "
        "phc.id = phs.connector_id WHERE phs.status = 'completed' AND phs.ended_at >= ? "
        "AND phs.ended_at < ? GROUP BY headroom_band",
        start,
        end,
        rows_key="bands",
        key="headroom_band",
        labels=(
            "no_vehicle",
            "vehicle_power_unknown",
            "plug_under_half",
            "plug_below_vehicle",
            "plug_within_double",
            "plug_double_plus",
        ),
        totals=("sessions", "energy_mwh", "duration_minutes"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "duration_minutes",
            "vehicles",
            "connectors",
        ),
        derived=(
            SESSION_SHARE,
            ("average_duration_milli_minutes", "avg_milli", "duration_minutes", "sessions"),
        ),
    )


def reservation_window_band_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by booked window length in a period.

    Long windows block a plug whether or not the driver arrives,
    so conversion is banded by the window that was held, not by
    the fee paid for it. No-shows are counted per reservation, so
    a booking with several linked sessions cannot inflate them.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN (julianday(rww.ends_at) - "
        "julianday(rww.starts_at)) * 1440 < 60 THEN 'under_60' WHEN "
        "(julianday(rww.ends_at) - julianday(rww.starts_at)) * 1440 < 120 THEN '60_to_119' "
        "WHEN (julianday(rww.ends_at) - julianday(rww.starts_at)) * 1440 < 240 THEN "
        "'120_to_239' ELSE '240_plus' END AS window_band, COUNT(DISTINCT rww.id) AS "
        "reservations, COUNT(rws.id) AS linked_sessions, "
        "COALESCE(SUM(rws.status = 'completed'), 0) AS completed, COUNT(DISTINCT CASE WHEN "
        "rww.status = 'no_show' THEN rww.id END) AS no_shows, "
        "COALESCE(SUM(rws.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(rws.amount_cents), 0) AS amount_cents, "
        "COUNT(DISTINCT rww.connector_id) AS connectors FROM reservations rww LEFT JOIN "
        "sessions rws ON rws.reservation_id = rww.id WHERE rww.starts_at >= ? AND "
        "rww.starts_at < ? GROUP BY window_band",
        start,
        end,
        rows_key="bands",
        key="window_band",
        labels=("under_60", "60_to_119", "120_to_239", "240_plus"),
        totals=("reservations", "linked_sessions", "completed"),
        ints=(
            "reservations",
            "linked_sessions",
            "completed",
            "no_shows",
            "energy_mwh",
            "amount_cents",
            "connectors",
        ),
        derived=(
            RESERVATION_COMPLETION,
            ("linked_permille", "permille", "linked_sessions", "reservations"),
        ),
    )


def session_charge_depth_bands(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by energy taken against battery capacity.

    Absolute energy bands mix a top-up for a large battery with a
    near-full charge for a small one. Depth against capacity is
    what dwell expectations and state-of-charge pricing depend on;
    taking more than the nameplate capacity is flagged apart, as
    it points at a wrong capacity record or a meter problem.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cds.vehicle_id IS NULL THEN 'no_vehicle' "
        "WHEN cdv.battery_capacity_kwh IS NULL THEN 'capacity_unknown' WHEN "
        "cds.energy_mwh * 4 < cdv.battery_capacity_kwh * 1000000 THEN 'under_quarter' WHEN "
        "cds.energy_mwh * 2 < cdv.battery_capacity_kwh * 1000000 THEN 'quarter_to_half' "
        "WHEN cds.energy_mwh <= cdv.battery_capacity_kwh * 1000000 THEN 'half_to_full' "
        "ELSE 'over_full' END AS depth_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(cds.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(cds.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(cds.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT cds.vehicle_id) AS vehicles, COUNT(DISTINCT cds.customer_id) AS "
        "customers FROM sessions cds LEFT JOIN vehicles cdv ON cdv.id = cds.vehicle_id "
        "WHERE cds.status = 'completed' AND cds.ended_at >= ? AND cds.ended_at < ? "
        "GROUP BY depth_band",
        start,
        end,
        rows_key="bands",
        key="depth_band",
        labels=(
            "no_vehicle",
            "capacity_unknown",
            "under_quarter",
            "quarter_to_half",
            "half_to_full",
            "over_full",
        ),
        totals=("sessions", "energy_mwh", "amount_cents"),
        ints=("sessions", "energy_mwh", "amount_cents", "idle_minutes", "vehicles", "customers"),
        derived=(SESSION_SHARE, ("amount_share_permille", "share", "amount_cents", "amount_cents")),
    )


def session_amount_invoice_linkage(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice linkage of completed sessions by amount band.

    Uninvoiced sessions are revenue nobody has billed; banding by
    amount shows whether the leakage is small sessions nobody
    chased or large ones that should have blocked a close.
    Zero-amount sessions stay apart, since they need no invoice
    but still consumed a plug.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN ils.amount_cents = 0 THEN 'zero_amount' "
        "WHEN ils.amount_cents < 500 THEN 'under_500' WHEN ils.amount_cents < 1000 THEN "
        "'500_to_999' ELSE '1000_plus' END AS amount_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(ils.invoice_id IS NOT NULL), 0) AS invoiced, "
        "COUNT(DISTINCT ils.invoice_id) AS invoices, "
        "COALESCE(SUM(ils.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "ils.invoice_id IS NOT NULL THEN ils.amount_cents ELSE 0 END), 0) AS "
        "invoiced_amount_cents, COALESCE(SUM(CASE WHEN ils.invoice_id IS NULL THEN "
        "ils.amount_cents ELSE 0 END), 0) AS uninvoiced_amount_cents, "
        "COUNT(DISTINCT ils.customer_id) AS customers FROM sessions ils WHERE "
        "ils.status = 'completed' AND ils.ended_at >= ? AND ils.ended_at < ? "
        "GROUP BY amount_band",
        start,
        end,
        rows_key="bands",
        key="amount_band",
        labels=("zero_amount", "under_500", "500_to_999", "1000_plus"),
        totals=("sessions", "amount_cents", "invoiced", "uninvoiced_amount_cents"),
        ints=(
            "sessions",
            "invoiced",
            "invoices",
            "amount_cents",
            "invoiced_amount_cents",
            "uninvoiced_amount_cents",
            "customers",
        ),
        derived=(
            ("invoiced_permille", "permille", "invoiced", "sessions"),
            ("uninvoiced_sessions", "diff", "sessions", "invoiced"),
        ),
    )
