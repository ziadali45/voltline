"""Cross-tariff reports: price shape against charging."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    TAX_BANDS,
    band_report,
    label_report,
    period_bands,
)
from voltline.specs_pricing import TARIFF_STATUSES
from voltline.store import Record


def tariff_session_fee_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff session fee band in a period.

    A session fee punishes short top-ups and rewards long dwells, so
    its size shapes behaviour. Sessions by fee band shows how much
    charging happens under each shape of that incentive.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN fbt.session_fee_cents = 0 THEN 'no_fee' WHEN "
        "fbt.session_fee_cents < 50 THEN 'under_50' WHEN fbt.session_fee_cents < 100 THEN "
        "'50_to_99' ELSE '100_plus' END AS fee_band, COUNT(DISTINCT fbt.id) AS tariffs, "
        "COUNT(fbs.id) AS sessions, COALESCE(SUM(fbs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(fbs.amount_cents), 0) AS amount_cents, COALESCE(SUM(fbs.tax_cents), "
        "0) AS tax_cents, COALESCE(SUM(fbs.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT fbs.customer_id) AS customers, COUNT(DISTINCT fbs.connector_id) AS "
        "connectors FROM tariffs fbt LEFT JOIN sessions fbs ON fbs.tariff_id = fbt.id AND "
        "fbs.status = 'completed' AND fbs.ended_at >= ? AND fbs.ended_at < ? GROUP BY "
        "fee_band ORDER BY tariffs DESC, fee_band",
        start,
        end,
        rows_key="bands",
        key="fee_band",
        labels=("no_fee", "under_50", "50_to_99", "100_plus"),
        totals=("tariffs", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "customers",
            "connectors",
        ),
        derived=(SESSION_SHARE, SESSION_AMOUNT_AVERAGE, SESSION_ENERGY_AVERAGE),
    )


def tariff_min_charge_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff minimum charge band in a period.

    A minimum charge quietly reprices every short session on the
    tariff. Sessions by minimum-charge band shows how much volume sits
    under that floor and whether the floor or the rate is doing the
    pricing.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN mbt.min_charge_cents = 0 THEN 'no_minimum' "
        "WHEN mbt.min_charge_cents < 500 THEN 'under_500' WHEN mbt.min_charge_cents < 1000 "
        "THEN '500_to_999' ELSE '1000_plus' END AS min_charge_band, COUNT(DISTINCT mbt.id) "
        "AS tariffs, COUNT(mbs.id) AS sessions, COALESCE(SUM(mbs.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(mbs.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(mbs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "mbs.customer_id) AS customers, COUNT(DISTINCT mbs.connector_id) AS connectors FROM "
        "tariffs mbt LEFT JOIN sessions mbs ON mbs.tariff_id = mbt.id AND mbs.status = "
        "'completed' AND mbs.ended_at >= ? AND mbs.ended_at < ? GROUP BY min_charge_band "
        "ORDER BY tariffs DESC, min_charge_band",
        start,
        end,
        rows_key="bands",
        key="min_charge_band",
        labels=("no_minimum", "under_500", "500_to_999", "1000_plus"),
        totals=("tariffs", "sessions", "amount_cents"),
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
            "connectors",
        ),
        derived=(
            SESSION_SHARE,
            SESSION_AMOUNT_AVERAGE,
            ("sessions_per_tariff_milli", "avg_milli", "sessions", "tariffs"),
        ),
    )


def tariff_idle_grace_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff idle grace band in a period.

    Grace minutes decide when idle fees start biting, and drivers
    learn the number fast. Sessions and idle minutes by grace band
    shows whether generous grace buys goodwill or just longer
    occupation.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN gbt.idle_grace_min = 0 THEN 'no_grace' WHEN "
        "gbt.idle_grace_min < 15 THEN '1_to_14' WHEN gbt.idle_grace_min < 30 THEN "
        "'15_to_29' ELSE '30_plus' END AS grace_band, COUNT(DISTINCT gbt.id) AS tariffs, "
        "COUNT(gbs2.id) AS sessions, COALESCE(SUM(gbs2.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(gbs2.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(gbs2.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "gbs2.customer_id) AS customers, COUNT(DISTINCT gbs2.connector_id) AS connectors "
        "FROM tariffs gbt LEFT JOIN sessions gbs2 ON gbs2.tariff_id = gbt.id AND "
        "gbs2.status = 'completed' AND gbs2.ended_at >= ? AND gbs2.ended_at < ? GROUP BY "
        "grace_band ORDER BY tariffs DESC, grace_band",
        start,
        end,
        rows_key="bands",
        key="grace_band",
        labels=("no_grace", "1_to_14", "15_to_29", "30_plus"),
        totals=("tariffs", "sessions", "idle_minutes", "amount_cents"),
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
            "connectors",
        ),
        derived=(
            ("idle_per_session_milli", "avg_milli", "idle_minutes", "sessions"),
            SESSION_AMOUNT_AVERAGE,
            SESSION_SHARE,
        ),
    )


def tariff_tax_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff tax rate band in a period.

    Tax is collected per tariff, so a wrong tax rate on one tariff
    misstates every session it prices. Sessions and tax by rate band
    reconciles what was collected against the rate that should have
    produced it.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN txt.tax_bps = 0 THEN 'no_tax' WHEN "
        "txt.tax_bps < 1000 THEN 'under_10pct' WHEN txt.tax_bps < 2500 THEN '10_to_24pct' "
        "ELSE '25_plus_pct' END AS tax_band, COUNT(DISTINCT txt.id) AS tariffs, "
        "COUNT(txs.id) AS sessions, COALESCE(SUM(txs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(txs.amount_cents), 0) AS amount_cents, COALESCE(SUM(txs.tax_cents), "
        "0) AS tax_cents, COUNT(DISTINCT txs.customer_id) AS customers, COUNT(DISTINCT "
        "txs.connector_id) AS connectors FROM tariffs txt LEFT JOIN sessions txs ON "
        "txs.tariff_id = txt.id AND txs.status = 'completed' AND txs.ended_at >= ? AND "
        "txs.ended_at < ? GROUP BY tax_band ORDER BY tariffs DESC, tax_band",
        start,
        end,
        rows_key="bands",
        key="tax_band",
        labels=TAX_BANDS,
        totals=("tariffs", "sessions", "amount_cents", "tax_cents"),
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "customers",
            "connectors",
        ),
        derived=(
            ("tax_share_permille", "permille", "tax_cents", "amount_cents"),
            ("average_tax_milli_cents", "avg_milli", "tax_cents", "sessions"),
            SESSION_SHARE,
        ),
    )


def tariff_band_count_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions by how many time bands the tariff carries in a period.

    Time-of-use bands only earn if sessions actually land on banded
    tariffs. Sessions by band-count band shows whether the pricing
    complexity is used or merely maintained.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN (SELECT COUNT(*) FROM tariff_bands bcb WHERE "
        "bcb.tariff_id = bct.id) = 0 THEN 'no_bands' WHEN (SELECT COUNT(*) FROM "
        "tariff_bands bcb WHERE bcb.tariff_id = bct.id) = 1 THEN 'one_band' ELSE "
        "'multi_band' END AS band_count_band, COUNT(DISTINCT bct.id) AS tariffs, "
        "COUNT(bcs.id) AS sessions, COALESCE(SUM(bcs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(bcs.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(bcs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "bcs.customer_id) AS customers, COUNT(DISTINCT bcs.connector_id) AS connectors FROM "
        "tariffs bct LEFT JOIN sessions bcs ON bcs.tariff_id = bct.id AND bcs.status = "
        "'completed' AND bcs.ended_at >= ? AND bcs.ended_at < ? GROUP BY band_count_band "
        "ORDER BY tariffs DESC, band_count_band",
        start,
        end,
        rows_key="bands",
        key="band_count_band",
        labels=("no_bands", "one_band", "multi_band"),
        totals=("tariffs", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
            "connectors",
        ),
        derived=(
            SESSION_SHARE,
            ("sessions_per_tariff_milli", "avg_milli", "sessions", "tariffs"),
            SESSION_AMOUNT_AVERAGE,
        ),
    )


def tariff_status_bands(conn: sqlite3.Connection) -> Record:
    """Time bands by tariff status.

    Bands on a retired tariff are dead configuration that still looks
    like pricing. Bands and their rates by tariff status shows how
    much of the price book is live, draft, or leftover.
    """
    return band_report(
        conn,
        "SELECT tbt.status AS tariff_status, COUNT(DISTINCT tbt.id) AS "
        "tariffs, COUNT(tbb.id) AS bands, COUNT(DISTINCT CASE WHEN tbb.id IS NOT NULL THEN "
        "tbt.id END) AS tariffs_with_bands, COALESCE(MIN(tbb.rate_cents_per_kwh), 0) AS "
        "min_rate_cents, COALESCE(MAX(tbb.rate_cents_per_kwh), 0) AS max_rate_cents, "
        "COALESCE(SUM(tbb.rate_cents_per_kwh), 0) AS rate_cents_total, "
        "COALESCE(SUM(tbb.days_mask = 127), 0) AS every_day_bands, "
        "COALESCE(SUM(tbb.days_mask & 31 = 31), 0) AS weekday_bands FROM tariffs tbt LEFT "
        "JOIN tariff_bands tbb ON tbb.tariff_id = tbt.id GROUP BY tariff_status ORDER BY "
        "tariffs DESC, tariff_status",
        rows_key="statuses",
        key="tariff_status",
        labels=TARIFF_STATUSES,
        totals=("tariffs", "bands", "tariffs_with_bands"),
        ints=(
            "tariffs",
            "bands",
            "tariffs_with_bands",
            "min_rate_cents",
            "max_rate_cents",
            "rate_cents_total",
            "every_day_bands",
            "weekday_bands",
        ),
        derived=(
            ("bands_per_tariff_milli", "avg_milli", "bands", "tariffs"),
            ("average_rate_milli_cents", "avg_milli", "rate_cents_total", "bands"),
            ("banded_tariff_permille", "permille", "tariffs_with_bands", "tariffs"),
        ),
    )


def tariff_idle_posture_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by combined idle fee and grace posture.

    Fee size and grace length only bite together: a steep fee after
    a long grace is a different promise from the same fee at minute
    one. Grouping the pair shows where idle time actually runs past
    the grace drivers were given.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN ipt.idle_fee_cents_per_min = 0 THEN "
        "'free_parking' WHEN ipt.idle_grace_min > 0 THEN 'fee_after_grace' ELSE "
        "'fee_immediate' END AS idle_posture, COUNT(DISTINCT ipt.id) AS tariffs, "
        "COUNT(ips.id) AS sessions, COALESCE(SUM(ips.idle_minutes), 0) AS idle_minutes, "
        "COALESCE(SUM(MAX(ips.idle_minutes - ipt.idle_grace_min, 0)), 0) AS "
        "idle_beyond_grace_minutes, COALESCE(SUM(ips.amount_cents), 0) AS amount_cents, "
        "COUNT(DISTINCT ips.customer_id) AS customers FROM tariffs ipt LEFT JOIN sessions "
        "ips ON ips.tariff_id = ipt.id AND ips.status = 'completed' AND ips.ended_at >= ? "
        "AND ips.ended_at < ? GROUP BY idle_posture ORDER BY tariffs DESC, idle_posture",
        start,
        end,
        rows_key="postures",
        key="idle_posture",
        labels=("free_parking", "fee_after_grace", "fee_immediate"),
        totals=("tariffs", "sessions", "idle_minutes", "idle_beyond_grace_minutes", "amount_cents"),
        ints=(
            "tariffs",
            "sessions",
            "idle_minutes",
            "idle_beyond_grace_minutes",
            "amount_cents",
            "customers",
        ),
        derived=(
            SESSION_SHARE,
            ("idle_beyond_grace_permille", "permille", "idle_beyond_grace_minutes", "idle_minutes"),
            ("idle_per_session_milli", "avg_milli", "idle_minutes", "sessions"),
        ),
    )


def tariff_component_stack_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by how many price components a tariff stacks.

    Beyond the energy rate a tariff may add a session fee, idle fee,
    minimum charge and tax; each extra is another line a driver can
    dispute. Sessions by stack depth shows whether volume rides on
    simple pricing or on the full apparatus.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cst.extra_components = 0 THEN 'energy_only' "
        "WHEN cst.extra_components = 1 THEN 'one_extra' WHEN cst.extra_components = 2 THEN "
        "'two_extras' ELSE 'full_stack' END AS component_stack, COUNT(DISTINCT cst.id) AS "
        "tariffs, COUNT(css.id) AS sessions, COALESCE(SUM(css.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(css.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(css.tax_cents), 0) AS tax_cents, MAX(cst.extra_components) AS "
        "max_extra_components, COUNT(DISTINCT css.customer_id) AS customers FROM (SELECT "
        "cst0.*, (cst0.session_fee_cents > 0) + (cst0.idle_fee_cents_per_min > 0) + "
        "(cst0.min_charge_cents > 0) + (cst0.tax_bps > 0) AS extra_components FROM tariffs "
        "cst0) cst LEFT JOIN sessions css ON css.tariff_id = cst.id AND css.status = "
        "'completed' AND css.ended_at >= ? AND css.ended_at < ? GROUP BY component_stack "
        "ORDER BY tariffs DESC, component_stack",
        start,
        end,
        rows_key="stacks",
        key="component_stack",
        labels=("energy_only", "one_extra", "two_extras", "full_stack"),
        totals=("tariffs", "sessions", "amount_cents", "tax_cents"),
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "max_extra_components",
            "customers",
        ),
        derived=(
            SESSION_SHARE,
            SESSION_AMOUNT_AVERAGE,
            ("sessions_per_tariff_milli", "avg_milli", "sessions", "tariffs"),
        ),
    )


def tariff_minimum_binding_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by whether the minimum charge actually bound.

    A floor on the price book is not a floor in the till: only
    sessions whose pre-tax subtotal reached no higher than the
    minimum were repriced by it. Splitting bound from merely
    floored sessions shows if the minimum earns its complaints.
    A tariff can appear in both floored rows, so tariffs are not
    totalled across outcomes.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN flt.min_charge_cents = 0 THEN 'no_minimum' "
        "WHEN fls.amount_cents - fls.tax_cents <= flt.min_charge_cents THEN 'floor_bound' "
        "ELSE 'above_floor' END AS minimum_outcome, COUNT(DISTINCT flt.id) AS tariffs, "
        "COUNT(fls.id) AS sessions, COALESCE(SUM(fls.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(fls.amount_cents), 0) AS amount_cents, COALESCE(SUM(fls.tax_cents), "
        "0) AS tax_cents, COALESCE(SUM(flt.min_charge_cents), 0) AS "
        "min_charge_cents_total, COUNT(DISTINCT fls.customer_id) AS customers FROM sessions "
        "fls JOIN tariffs flt ON flt.id = fls.tariff_id WHERE fls.status = 'completed' AND "
        "fls.ended_at >= ? AND fls.ended_at < ? GROUP BY minimum_outcome ORDER BY sessions "
        "DESC, minimum_outcome",
        start,
        end,
        rows_key="outcomes",
        key="minimum_outcome",
        labels=("no_minimum", "floor_bound", "above_floor"),
        totals=("sessions", "energy_mwh", "amount_cents"),
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "min_charge_cents_total",
            "customers",
        ),
        derived=(
            SESSION_SHARE,
            SESSION_AMOUNT_AVERAGE,
            ("floor_share_permille", "permille", "min_charge_cents_total", "amount_cents"),
        ),
    )


def tariff_band_premium_bands(conn: sqlite3.Connection) -> Record:
    """Time bands by their rate against the tariff's base energy rate.

    A band priced at the base rate changes nothing, and one at
    double the base is a deterrent whether or not it was meant as
    one. Bands by premium class shows how much of the time-of-use
    book discounts, nudges, or punishes.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN pbb.rate_cents_per_kwh = "
        "pbt.energy_rate_cents_per_kwh THEN 'at_base' WHEN pbb.rate_cents_per_kwh < "
        "pbt.energy_rate_cents_per_kwh THEN 'discount' WHEN pbt.energy_rate_cents_per_kwh "
        "> 0 AND pbb.rate_cents_per_kwh < 2 * pbt.energy_rate_cents_per_kwh THEN 'premium' "
        "ELSE 'double_plus' END AS premium_class, COUNT(*) AS bands, COUNT(DISTINCT pbt.id) "
        "AS tariffs, COALESCE(SUM(pbb.rate_cents_per_kwh), 0) AS rate_cents_total, "
        "COALESCE(SUM(pbt.energy_rate_cents_per_kwh), 0) AS base_rate_cents_total, "
        "COALESCE(MIN(pbb.rate_cents_per_kwh), 0) AS min_rate_cents, "
        "COALESCE(MAX(pbb.rate_cents_per_kwh), 0) AS max_rate_cents, "
        "COALESCE(SUM(pbb.start_minute > pbb.end_minute), 0) AS overnight_bands, "
        "COALESCE(SUM(pbb.days_mask & 96 = 96), 0) AS weekend_covering_bands FROM "
        "tariff_bands pbb JOIN tariffs pbt ON pbt.id = pbb.tariff_id GROUP BY premium_class "
        "ORDER BY bands DESC, premium_class",
        rows_key="classes",
        key="premium_class",
        labels=("discount", "at_base", "premium", "double_plus"),
        totals=("bands", "rate_cents_total", "base_rate_cents_total"),
        ints=(
            "bands",
            "tariffs",
            "rate_cents_total",
            "base_rate_cents_total",
            "min_rate_cents",
            "max_rate_cents",
            "overnight_bands",
            "weekend_covering_bands",
        ),
        derived=(
            ("band_share_permille", "share", "bands", "bands"),
            ("average_rate_milli_cents", "avg_milli", "rate_cents_total", "bands"),
            ("rate_minus_base_cents", "diff", "rate_cents_total", "base_rate_cents_total"),
        ),
    )


def tariff_band_window_bands(conn: sqlite3.Connection) -> Record:
    """Time bands by the shape of the window they cover.

    Whole-day and overnight-wrapping bands behave nothing like a
    two-hour peak window, yet they sit in the same table. Bands and
    covered minutes by window shape shows where the clock is
    actually carved up and where one rate simply runs all day.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN wbb.start_minute = wbb.end_minute THEN "
        "'whole_day' WHEN wbb.start_minute > wbb.end_minute THEN 'overnight_wrap' WHEN "
        "wbb.end_minute - wbb.start_minute < 120 THEN 'short_window' ELSE 'part_day' END AS "
        "window_shape, COUNT(*) AS bands, COUNT(DISTINCT wbb.tariff_id) AS tariffs, "
        "COALESCE(SUM(CASE WHEN wbb.start_minute = wbb.end_minute THEN 1440 WHEN "
        "wbb.start_minute > wbb.end_minute THEN 1440 - wbb.start_minute + wbb.end_minute "
        "ELSE wbb.end_minute - wbb.start_minute END), 0) AS covered_minutes, "
        "COALESCE(SUM(wbb.rate_cents_per_kwh), 0) AS rate_cents_total, "
        "COALESCE(MIN(wbb.rate_cents_per_kwh), 0) AS min_rate_cents, "
        "COALESCE(MAX(wbb.rate_cents_per_kwh), 0) AS max_rate_cents, "
        "COALESCE(SUM(wbb.days_mask = 127), 0) AS every_day_bands FROM tariff_bands wbb "
        "GROUP BY window_shape ORDER BY bands DESC, window_shape",
        rows_key="shapes",
        key="window_shape",
        labels=("whole_day", "overnight_wrap", "short_window", "part_day"),
        totals=("bands", "covered_minutes"),
        ints=(
            "bands",
            "tariffs",
            "covered_minutes",
            "rate_cents_total",
            "min_rate_cents",
            "max_rate_cents",
            "every_day_bands",
        ),
        derived=(
            ("band_share_permille", "share", "bands", "bands"),
            ("average_window_milli_minutes", "avg_milli", "covered_minutes", "bands"),
            ("average_rate_milli_cents", "avg_milli", "rate_cents_total", "bands"),
        ),
    )


def tariff_currency_bands(conn: sqlite3.Connection) -> Record:
    """Time bands by tariff currency.

    Session money by currency shows what sold; this shows what is
    configured. A currency whose tariffs carry no bands is priced
    flat around the clock, whatever its session volume claims.
    Rates stay in their own currency and are never totalled across.
    """
    return label_report(
        conn,
        "SELECT cut.currency AS currency, COUNT(DISTINCT cut.id) AS "
        "tariffs, COUNT(cub.id) AS bands, COUNT(DISTINCT CASE WHEN cub.id IS NOT NULL THEN "
        "cut.id END) AS tariffs_with_bands, COALESCE(MIN(cub.rate_cents_per_kwh), 0) AS "
        "min_rate_cents, COALESCE(MAX(cub.rate_cents_per_kwh), 0) AS max_rate_cents, "
        "COALESCE(SUM(cub.rate_cents_per_kwh), 0) AS rate_cents_total, "
        "COALESCE(SUM(cub.days_mask & 96 = 96), 0) AS weekend_covering_bands FROM tariffs "
        "cut LEFT JOIN tariff_bands cub ON cub.tariff_id = cut.id GROUP BY currency ORDER "
        "BY bands DESC, currency",
        rows_key="currencies",
        strs=("currency",),
        totals=("tariffs", "bands"),
        ints=(
            "tariffs",
            "bands",
            "tariffs_with_bands",
            "min_rate_cents",
            "max_rate_cents",
            "rate_cents_total",
            "weekend_covering_bands",
        ),
        derived=(
            ("bands_per_tariff_milli", "avg_milli", "bands", "tariffs"),
            ("banded_tariff_permille", "permille", "tariffs_with_bands", "tariffs"),
            ("average_rate_milli_cents", "avg_milli", "rate_cents_total", "bands"),
        ),
    )
