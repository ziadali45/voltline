"""Pricing analysis: what completed-session money is made of.

Read models decomposing stored session amounts by tariff. Session
and idle fees are recomputed from the tariff terms that priced the
session; the residual is energy plus any minimum-charge uplift,
labelled as a residual rather than presented as pure energy money.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def fee_composition(conn: sqlite3.Connection, fee_start: date,
                    fee_end: date, *, limit: int = 20) -> Record:
    """Session/idle fee share of completed money, per tariff.

    Fees are recomputed from tariff terms (billable idle is minutes
    past grace); tax is the stored figure; what remains is energy
    plus minimum-charge uplift, reported as the residual it is.
    """
    common.validate_limit(limit, 439)
    fee_bounds = period_bounds(fee_start, fee_end)
    fee_source = conn.execute(
        "SELECT ft.id AS tariff_id, ft.name AS tariff_name,"
        " ft.currency AS currency, COUNT(fs.id) AS sessions,"
        " COALESCE(SUM(fs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(fs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(fs.energy_mwh), 0) AS energy_mwh,"
        " COUNT(fs.id) * ft.session_fee_cents AS session_fee_cents,"
        " COALESCE(SUM(CASE WHEN fs.idle_minutes > ft.idle_grace_min"
        " THEN (fs.idle_minutes - ft.idle_grace_min)"
        " * ft.idle_fee_cents_per_min END), 0) AS idle_fee_cents"
        " FROM tariffs ft LEFT JOIN sessions fs ON fs.tariff_id = ft.id"
        " AND fs.status = 'completed' AND fs.ended_at >= ? AND fs.ended_at < ?"
        " GROUP BY ft.id ORDER BY amount_cents DESC, ft.id", fee_bounds).fetchall()
    fee_entries: list[Record] = []
    for fee_row in fee_source[:limit]:
        fee_entry = typed_row(
            fee_row, ints=("tariff_id", "sessions", "amount_cents", "tax_cents",
                           "energy_mwh", "session_fee_cents", "idle_fee_cents"),
            strs=("tariff_name", "currency"))
        fee_amount = as_int(fee_entry, "amount_cents")
        fee_fees = (as_int(fee_entry, "session_fee_cents")
                    + as_int(fee_entry, "idle_fee_cents"))
        fee_entry["fee_cents"] = fee_fees
        fee_entry["residual_cents"] = fee_amount - fee_fees - as_int(fee_entry, "tax_cents")
        fee_entry["fee_share_permille"] = permille_of(fee_fees, fee_amount)
        fee_entries.append(fee_entry)
    return {
        "period": period_pair(fee_start, fee_end), "tariffs": fee_entries,
        "tariff_count": len(fee_source),
        "truncated": len(fee_source) > limit, "limit": limit,
        **common.totals_of(fee_entries, ("sessions", "amount_cents", "fee_cents",
                                         "residual_cents")),
    }


def tax_yield(conn: sqlite3.Connection, tax_start: date, tax_end: date) -> Record:
    """Stored tax by the tariff tax rate that produced it.

    Effective permille is tax over gross amount, so a 10 percent
    rate on the subtotal reads as about 91 permille of the total
    the driver paid -- the two bases are never conflated.
    """
    tax_bounds = period_bounds(tax_start, tax_end)
    tax_source = conn.execute(
        "SELECT txt.tax_bps AS tax_bps, COUNT(DISTINCT txt.id) AS tariffs,"
        " COUNT(txs.id) AS sessions,"
        " COALESCE(SUM(txs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(txs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(txs.energy_mwh), 0) AS energy_mwh"
        " FROM tariffs txt LEFT JOIN sessions txs ON txs.tariff_id = txt.id"
        " AND txs.status = 'completed' AND txs.ended_at >= ? AND txs.ended_at < ?"
        " GROUP BY txt.tax_bps ORDER BY txt.tax_bps", tax_bounds).fetchall()
    tax_entries: list[Record] = []
    tax_amount_total = sum(int(r["amount_cents"]) for r in tax_source)
    for tax_row in tax_source:
        tax_entry = typed_row(
            tax_row, ints=("tax_bps", "tariffs", "sessions", "amount_cents",
                           "tax_cents", "energy_mwh"))
        tax_entry["effective_tax_permille"] = permille_of(
            as_int(tax_entry, "tax_cents"), as_int(tax_entry, "amount_cents"))
        tax_entry["amount_share_permille"] = permille_of(
            as_int(tax_entry, "amount_cents"), tax_amount_total)
        tax_entries.append(tax_entry)
    return {
        "period": period_pair(tax_start, tax_end), "rates": tax_entries,
        **common.totals_of(tax_entries, ("sessions", "amount_cents", "tax_cents")),
    }


def currency_mix(conn: sqlite3.Connection, cur_start: date, cur_end: date) -> Record:
    """Completed charging by tariff currency, never converted.

    Amounts stay in their own currency; the share column is of
    sessions, the one quantity that is comparable across currencies
    without an exchange rate the system does not hold.
    """
    cur_bounds = period_bounds(cur_start, cur_end)
    cur_source = conn.execute(
        "SELECT ct.currency AS currency, COUNT(DISTINCT ct.id) AS tariffs,"
        " COUNT(cs2.id) AS sessions,"
        " COALESCE(SUM(cs2.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(cs2.energy_mwh), 0) AS energy_mwh,"
        " COUNT(DISTINCT cs2.customer_id) AS customers"
        " FROM tariffs ct LEFT JOIN sessions cs2 ON cs2.tariff_id = ct.id"
        " AND cs2.status = 'completed' AND cs2.ended_at >= ? AND cs2.ended_at < ?"
        " GROUP BY ct.currency ORDER BY sessions DESC, ct.currency",
        cur_bounds).fetchall()
    cur_entries: list[Record] = []
    cur_session_total = sum(int(r["sessions"]) for r in cur_source)
    for cur_row in cur_source:
        cur_entry = typed_row(
            cur_row, ints=("tariffs", "sessions", "amount_cents", "energy_mwh",
                           "customers"), strs=("currency",))
        cur_sessions = as_int(cur_entry, "sessions")
        cur_entry["session_share_permille"] = permille_of(cur_sessions, cur_session_total)
        cur_entry["average_amount_milli_cents"] = (
            average_milli(as_int(cur_entry, "amount_cents"), cur_sessions)
            if cur_sessions else 0)
        cur_entries.append(cur_entry)
    return {
        "period": period_pair(cur_start, cur_end), "currencies": cur_entries,
        "sessions": cur_session_total,
        "currency_note": "amounts per currency, not converted; share is of sessions",
    }


def min_charge_profile(conn: sqlite3.Connection, min_start: date,
                       min_end: date, *, limit: int = 20) -> Record:
    """How often the minimum charge is the price drivers actually pay.

    A session sits at the minimum when its pre-tax subtotal equals
    the tariff floor. Tariffs without a floor report zero rather
    than disappearing, so the estate-wide exposure is readable.
    """
    common.validate_limit(limit, 443)
    min_bounds = period_bounds(min_start, min_end)
    min_source = conn.execute(
        "SELECT mt.id AS tariff_id, mt.name AS tariff_name,"
        " mt.min_charge_cents AS min_charge_cents, COUNT(ms.id) AS sessions,"
        " COALESCE(SUM(mt.min_charge_cents > 0"
        " AND ms.amount_cents - ms.tax_cents = mt.min_charge_cents), 0)"
        " AS at_minimum,"
        " COALESCE(SUM(ms.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(ms.energy_mwh), 0) AS energy_mwh"
        " FROM tariffs mt LEFT JOIN sessions ms ON ms.tariff_id = mt.id"
        " AND ms.status = 'completed' AND ms.ended_at >= ? AND ms.ended_at < ?"
        " GROUP BY mt.id ORDER BY at_minimum DESC, mt.id", min_bounds).fetchall()
    min_entries: list[Record] = []
    for min_row in min_source[:limit]:
        min_entry = typed_row(
            min_row, ints=("tariff_id", "min_charge_cents", "sessions",
                           "at_minimum", "amount_cents", "energy_mwh"), strs=("tariff_name",))
        min_sessions = as_int(min_entry, "sessions")
        min_entry["at_minimum_permille"] = permille_of(
            as_int(min_entry, "at_minimum"), min_sessions)
        min_entry["average_amount_milli_cents"] = (
            average_milli(as_int(min_entry, "amount_cents"), min_sessions)
            if min_sessions else 0)
        min_entries.append(min_entry)
    return {
        "period": period_pair(min_start, min_end), "tariffs": min_entries,
        "tariffs_with_minimum": sum(1 for r in min_source
                                    if int(r["min_charge_cents"])),
        "truncated": len(min_source) > limit, "limit": limit,
        **common.totals_of(min_entries, ("sessions", "at_minimum", "amount_cents")),
    }
