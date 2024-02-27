"""Cross-tariff reports: price shape against charging."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def tariff_session_fee_band_sessions(conn: sqlite3.Connection,
                                     feeband_start: date, feeband_end: date) -> Record:
    """Completed sessions by tariff session fee band in a period.

    A session fee punishes short top-ups and rewards long dwells, so
    its size shapes behaviour. Sessions by fee band shows how much
    charging happens under each shape of that incentive.
    """
    feeband_bounds = period_bounds(feeband_start, feeband_end)
    feeband_source = conn.execute(
        "SELECT CASE WHEN fbt.session_fee_cents = 0 THEN 'no_fee' WHEN fbt.session_fee_cents"
        " < 50 THEN 'under_50' WHEN fbt.session_fee_cents < 100 THEN '50_to_99' ELSE"
        " '100_plus' END AS fee_band,"
        " COUNT(DISTINCT fbt.id) AS tariffs,"
        " COUNT(fbs.id) AS sessions,"
        " COALESCE(SUM(fbs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(fbs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(fbs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(fbs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT fbs.customer_id) AS customers,"
        " COUNT(DISTINCT fbs.connector_id) AS connectors"
        " FROM tariffs fbt LEFT JOIN sessions fbs ON fbs.tariff_id = fbt.id AND fbs.status ="
        " 'completed' AND fbs.ended_at >= ? AND fbs.ended_at < ?"
        " GROUP BY fee_band ORDER BY tariffs DESC, fee_band", feeband_bounds).fetchall()
    feeband_total = sum(int(r["sessions"]) for r in feeband_source)
    feeband_rows = band_rows(feeband_source, key="fee_band",
                             labels=("no_fee", "under_50", "50_to_99", "100_plus"),
                             ints=("tariffs", "sessions", "energy_mwh", "amount_cents",
                                 "tax_cents", "idle_minutes", "customers", "connectors"))
    for feeband_entry in feeband_rows:
        feeband_entry["session_share_permille"] = permille_of(
            as_int(feeband_entry, "sessions"), feeband_total)
        feeband_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(feeband_entry, "amount_cents"), as_int(feeband_entry, "sessions"))
        feeband_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(feeband_entry, "energy_mwh"), as_int(feeband_entry, "sessions"))
    return {
        "period": period_pair(feeband_start, feeband_end), "bands": feeband_rows,
        **totals_of(feeband_rows, ("tariffs", "sessions", "energy_mwh", "amount_cents")),
    }


def tariff_min_charge_band_sessions(conn: sqlite3.Connection,
                                    minband_start: date, minband_end: date) -> Record:
    """Completed sessions by tariff minimum charge band in a period.

    A minimum charge quietly reprices every short session on the
    tariff. Sessions by minimum-charge band shows how much volume sits
    under that floor and whether the floor or the rate is doing the
    pricing.
    """
    minband_bounds = period_bounds(minband_start, minband_end)
    minband_source = conn.execute(
        "SELECT CASE WHEN mbt.min_charge_cents = 0 THEN 'no_minimum' WHEN"
        " mbt.min_charge_cents < 500 THEN 'under_500' WHEN mbt.min_charge_cents < 1000 THEN"
        " '500_to_999' ELSE '1000_plus' END AS min_charge_band,"
        " COUNT(DISTINCT mbt.id) AS tariffs,"
        " COUNT(mbs.id) AS sessions,"
        " COALESCE(SUM(mbs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(mbs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(mbs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT mbs.customer_id) AS customers,"
        " COUNT(DISTINCT mbs.connector_id) AS connectors"
        " FROM tariffs mbt LEFT JOIN sessions mbs ON mbs.tariff_id = mbt.id AND mbs.status ="
        " 'completed' AND mbs.ended_at >= ? AND mbs.ended_at < ?"
        " GROUP BY min_charge_band ORDER BY tariffs DESC, min_charge_band",
        minband_bounds).fetchall()
    minband_total = sum(int(r["sessions"]) for r in minband_source)
    minband_rows = band_rows(minband_source, key="min_charge_band",
                             labels=("no_minimum", "under_500", "500_to_999", "1000_plus"),
                             ints=("tariffs", "sessions", "energy_mwh", "amount_cents",
                                 "idle_minutes", "customers", "connectors"))
    for minband_entry in minband_rows:
        minband_entry["session_share_permille"] = permille_of(
            as_int(minband_entry, "sessions"), minband_total)
        minband_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(minband_entry, "amount_cents"), as_int(minband_entry, "sessions"))
        minband_entry["sessions_per_tariff_milli"] = average_milli_or_zero(
            as_int(minband_entry, "sessions"), as_int(minband_entry, "tariffs"))
    return {
        "period": period_pair(minband_start, minband_end), "bands": minband_rows,
        **totals_of(minband_rows, ("tariffs", "sessions", "amount_cents")),
    }
