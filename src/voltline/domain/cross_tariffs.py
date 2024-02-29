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


def tariff_idle_grace_band_sessions(conn: sqlite3.Connection,
                                    graceband_start: date, graceband_end: date) -> Record:
    """Completed sessions by tariff idle grace band in a period.

    Grace minutes decide when idle fees start biting, and drivers
    learn the number fast. Sessions and idle minutes by grace band
    shows whether generous grace buys goodwill or just longer
    occupation.
    """
    graceband_bounds = period_bounds(graceband_start, graceband_end)
    graceband_source = conn.execute(
        "SELECT CASE WHEN gbt.idle_grace_min = 0 THEN 'no_grace' WHEN gbt.idle_grace_min <"
        " 15 THEN '1_to_14' WHEN gbt.idle_grace_min < 30 THEN '15_to_29' ELSE '30_plus' END"
        " AS grace_band,"
        " COUNT(DISTINCT gbt.id) AS tariffs,"
        " COUNT(gbs2.id) AS sessions,"
        " COALESCE(SUM(gbs2.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(gbs2.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(gbs2.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT gbs2.customer_id) AS customers,"
        " COUNT(DISTINCT gbs2.connector_id) AS connectors"
        " FROM tariffs gbt LEFT JOIN sessions gbs2 ON gbs2.tariff_id = gbt.id AND"
        " gbs2.status = 'completed' AND gbs2.ended_at >= ? AND gbs2.ended_at < ?"
        " GROUP BY grace_band ORDER BY tariffs DESC, grace_band", graceband_bounds).fetchall()
    graceband_total = sum(int(r["sessions"]) for r in graceband_source)
    graceband_rows = band_rows(graceband_source, key="grace_band",
                               labels=("no_grace", "1_to_14", "15_to_29", "30_plus"),
                               ints=("tariffs", "sessions", "energy_mwh", "amount_cents",
                                   "idle_minutes", "customers", "connectors"))
    for graceband_entry in graceband_rows:
        graceband_entry["idle_per_session_milli"] = average_milli_or_zero(
            as_int(graceband_entry, "idle_minutes"), as_int(graceband_entry, "sessions"))
        graceband_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(graceband_entry, "amount_cents"), as_int(graceband_entry, "sessions"))
        graceband_entry["session_share_permille"] = permille_of(
            as_int(graceband_entry, "sessions"), graceband_total)
    return {
        "period": period_pair(graceband_start, graceband_end), "bands": graceband_rows,
        **totals_of(graceband_rows, ("tariffs", "sessions", "idle_minutes", "amount_cents")),
    }


def tariff_tax_band_sessions(conn: sqlite3.Connection,
                             taxband_start: date, taxband_end: date) -> Record:
    """Completed sessions by tariff tax rate band in a period.

    Tax is collected per tariff, so a wrong tax rate on one tariff
    misstates every session it prices. Sessions and tax by rate band
    reconciles what was collected against the rate that should have
    produced it.
    """
    taxband_bounds = period_bounds(taxband_start, taxband_end)
    taxband_source = conn.execute(
        "SELECT CASE WHEN txt.tax_bps = 0 THEN 'no_tax' WHEN txt.tax_bps < 1000 THEN"
        " 'under_10pct' WHEN txt.tax_bps < 2500 THEN '10_to_24pct' ELSE '25_plus_pct' END AS"
        " tax_band,"
        " COUNT(DISTINCT txt.id) AS tariffs,"
        " COUNT(txs.id) AS sessions,"
        " COALESCE(SUM(txs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(txs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(txs.tax_cents), 0) AS tax_cents,"
        " COUNT(DISTINCT txs.customer_id) AS customers,"
        " COUNT(DISTINCT txs.connector_id) AS connectors"
        " FROM tariffs txt LEFT JOIN sessions txs ON txs.tariff_id = txt.id AND txs.status ="
        " 'completed' AND txs.ended_at >= ? AND txs.ended_at < ?"
        " GROUP BY tax_band ORDER BY tariffs DESC, tax_band", taxband_bounds).fetchall()
    taxband_total = sum(int(r["sessions"]) for r in taxband_source)
    taxband_rows = band_rows(taxband_source, key="tax_band",
                             labels=("no_tax", "under_10pct", "10_to_24pct", "25_plus_pct"),
                             ints=("tariffs", "sessions", "energy_mwh", "amount_cents",
                                 "tax_cents", "customers", "connectors"))
    for taxband_entry in taxband_rows:
        taxband_entry["tax_share_permille"] = permille_of(
            as_int(taxband_entry, "tax_cents"), as_int(taxband_entry, "amount_cents"))
        taxband_entry["average_tax_milli_cents"] = average_milli_or_zero(
            as_int(taxband_entry, "tax_cents"), as_int(taxband_entry, "sessions"))
        taxband_entry["session_share_permille"] = permille_of(
            as_int(taxband_entry, "sessions"), taxband_total)
    return {
        "period": period_pair(taxband_start, taxband_end), "bands": taxband_rows,
        **totals_of(taxband_rows, ("tariffs", "sessions", "amount_cents", "tax_cents")),
    }


def tariff_band_count_band_sessions(conn: sqlite3.Connection,
                                    bandcnt_start: date, bandcnt_end: date) -> Record:
    """Sessions by how many time bands the tariff carries in a period.

    Time-of-use bands only earn if sessions actually land on banded
    tariffs. Sessions by band-count band shows whether the pricing
    complexity is used or merely maintained.
    """
    bandcnt_bounds = period_bounds(bandcnt_start, bandcnt_end)
    bandcnt_source = conn.execute(
        "SELECT CASE WHEN (SELECT COUNT(*) FROM tariff_bands bcb WHERE bcb.tariff_id ="
        " bct.id) = 0 THEN 'no_bands' WHEN (SELECT COUNT(*) FROM tariff_bands bcb WHERE"
        " bcb.tariff_id = bct.id) = 1 THEN 'one_band' ELSE 'multi_band' END AS"
        " band_count_band,"
        " COUNT(DISTINCT bct.id) AS tariffs,"
        " COUNT(bcs.id) AS sessions,"
        " COALESCE(SUM(bcs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(bcs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(bcs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT bcs.customer_id) AS customers,"
        " COUNT(DISTINCT bcs.connector_id) AS connectors"
        " FROM tariffs bct LEFT JOIN sessions bcs ON bcs.tariff_id = bct.id AND bcs.status ="
        " 'completed' AND bcs.ended_at >= ? AND bcs.ended_at < ?"
        " GROUP BY band_count_band ORDER BY tariffs DESC, band_count_band",
        bandcnt_bounds).fetchall()
    bandcnt_total = sum(int(r["sessions"]) for r in bandcnt_source)
    bandcnt_rows = band_rows(bandcnt_source, key="band_count_band",
                             labels=("no_bands", "one_band", "multi_band"),
                             ints=("tariffs", "sessions", "energy_mwh", "amount_cents",
                                 "idle_minutes", "customers", "connectors"))
    for bandcnt_entry in bandcnt_rows:
        bandcnt_entry["session_share_permille"] = permille_of(
            as_int(bandcnt_entry, "sessions"), bandcnt_total)
        bandcnt_entry["sessions_per_tariff_milli"] = average_milli_or_zero(
            as_int(bandcnt_entry, "sessions"), as_int(bandcnt_entry, "tariffs"))
        bandcnt_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(bandcnt_entry, "amount_cents"), as_int(bandcnt_entry, "sessions"))
    return {
        "period": period_pair(bandcnt_start, bandcnt_end), "bands": bandcnt_rows,
        **totals_of(bandcnt_rows, ("tariffs", "sessions", "energy_mwh", "amount_cents")),
    }


def tariff_status_bands(conn: sqlite3.Connection) -> Record:
    """Time bands by tariff status.

    Bands on a retired tariff are dead configuration that still looks
    like pricing. Bands and their rates by tariff status shows how
    much of the price book is live, draft, or leftover.
    """
    tarband_source = conn.execute(
        "SELECT tbt.status AS tariff_status,"
        " COUNT(DISTINCT tbt.id) AS tariffs,"
        " COUNT(tbb.id) AS bands,"
        " COUNT(DISTINCT CASE WHEN tbb.id IS NOT NULL THEN tbt.id END) AS tariffs_with_bands,"
        " COALESCE(MIN(tbb.rate_cents_per_kwh), 0) AS min_rate_cents,"
        " COALESCE(MAX(tbb.rate_cents_per_kwh), 0) AS max_rate_cents,"
        " COALESCE(SUM(tbb.rate_cents_per_kwh), 0) AS rate_cents_total,"
        " COALESCE(SUM(tbb.days_mask = 127), 0) AS every_day_bands,"
        " COALESCE(SUM(tbb.days_mask & 31 = 31), 0) AS weekday_bands"
        " FROM tariffs tbt LEFT JOIN tariff_bands tbb ON tbb.tariff_id = tbt.id"
        " GROUP BY tariff_status ORDER BY tariffs DESC, tariff_status").fetchall()
    tarband_rows = band_rows(tarband_source, key="tariff_status",
                             labels=("draft", "active", "retired"),
                             ints=("tariffs", "bands", "tariffs_with_bands", "min_rate_cents",
                                 "max_rate_cents", "rate_cents_total", "every_day_bands",
                                 "weekday_bands"))
    for tarband_entry in tarband_rows:
        tarband_entry["bands_per_tariff_milli"] = average_milli_or_zero(
            as_int(tarband_entry, "bands"), as_int(tarband_entry, "tariffs"))
        tarband_entry["average_rate_milli_cents"] = average_milli_or_zero(
            as_int(tarband_entry, "rate_cents_total"), as_int(tarband_entry, "bands"))
        tarband_entry["banded_tariff_permille"] = permille_of(
            as_int(tarband_entry, "tariffs_with_bands"), as_int(tarband_entry, "tariffs"))
    return {
        "statuses": tarband_rows,
        **totals_of(tarband_rows, ("tariffs", "bands", "tariffs_with_bands")),
    }
