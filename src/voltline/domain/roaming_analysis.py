"""Roaming analysis: commission yield, settlement cycle, quality.

Partner-level read models over roaming sessions and settlements.
Commission is recomputed with exact basis-point arithmetic from the
partner rate, never estimated from stored settlement totals, so a
rate change shows up here before the next settlement run.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli, bps_of
from voltline.store import Record
from voltline.timeutil import period_bounds


def commission_yield(
    conn: sqlite3.Connection, yield_start: date, yield_end: date, *, limit: int = 20
) -> Record:
    """Gross, commission and net per partner at current rates.

    Partners with no completed roaming in the period still appear
    with zero yield; suspended and terminated partners are included
    because their historical gross still settles.
    """
    common.validate_limit(limit, maximum=227)
    yield_window = period_bounds(yield_start, yield_end)
    yield_source = conn.execute(
        "SELECT rp.id AS partner_id, rp.code AS partner_code,"
        " rp.status AS partner_status, rp.commission_bps AS commission_bps,"
        " rp.settlement_currency AS settlement_currency,"
        " COUNT(rs.id) AS sessions,"
        " COALESCE(SUM(rs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(rs.amount_cents), 0) AS gross_cents"
        " FROM roaming_partners rp"
        " LEFT JOIN sessions rs ON rs.roaming_partner_id = rp.id"
        " AND rs.status = 'completed' AND rs.started_at >= ?"
        " AND rs.started_at < ?"
        " GROUP BY rp.id, rp.code, rp.status, rp.commission_bps,"
        " rp.settlement_currency ORDER BY gross_cents DESC, rp.id",
        yield_window,
    ).fetchall()
    total_gross = sum(int(r["gross_cents"]) for r in yield_source)
    commission_rows: list[Record] = []
    for row in yield_source[:limit]:
        entry = typed_row(
            row,
            ints=("partner_id", "commission_bps", "sessions", "energy_mwh", "gross_cents"),
            strs=("partner_code", "partner_status", "settlement_currency"),
        )
        commission = bps_of(as_int(entry, "gross_cents"), as_int(entry, "commission_bps"))
        entry["commission_cents"] = commission
        entry["net_cents"] = as_int(entry, "gross_cents") - commission
        entry["gross_share_permille"] = permille_of(as_int(entry, "gross_cents"), total_gross)
        yield_sessions = as_int(entry, "sessions")
        entry["net_per_session_milli_cents"] = (
            average_milli(as_int(entry, "net_cents"), yield_sessions) if yield_sessions else 0
        )
        commission_rows.append(entry)
    return {
        "period": period_pair(yield_start, yield_end),
        "partners": commission_rows,
        "partner_total": len(yield_source),
        "truncated": len(yield_source) > limit,
        "gross_cents": total_gross,
        "shown_partners": len(commission_rows),
        **common.totals_of(commission_rows, ("commission_cents", "net_cents")),
    }


def settlement_cycle(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Settlement counts and money by status, with payment terms.

    Terms are whole days from period end to due date; a settlement
    with no due date counts separately instead of skewing the
    average with an invented zero.
    """
    common.validate_limit(limit, maximum=229)
    cycle_source = conn.execute(
        "SELECT st.status AS status, COUNT(*) AS settlements,"
        " COALESCE(SUM(st.gross_cents), 0) AS gross_cents,"
        " COALESCE(SUM(st.commission_cents), 0) AS commission_cents,"
        " COALESCE(SUM(st.net_cents), 0) AS net_cents,"
        " COALESCE(SUM(st.session_count), 0) AS session_count,"
        " COALESCE(SUM(st.due_on IS NULL), 0) AS without_due_date,"
        " COALESCE(SUM(CAST(julianday(st.due_on)"
        " - julianday(st.period_end) AS INTEGER)), 0) AS terms_days_total,"
        " COUNT(DISTINCT st.roaming_partner_id) AS partners"
        " FROM settlements st GROUP BY st.status"
        " ORDER BY net_cents DESC, st.status"
    ).fetchall()
    cycle_rows: list[Record] = []
    for row in cycle_source[:limit]:
        entry = typed_row(
            row,
            ints=(
                "settlements",
                "gross_cents",
                "commission_cents",
                "net_cents",
                "session_count",
                "without_due_date",
                "terms_days_total",
                "partners",
            ),
            strs=("status",),
        )
        dated = as_int(entry, "settlements") - as_int(entry, "without_due_date")
        entry["average_terms_milli_days"] = (
            average_milli(as_int(entry, "terms_days_total"), dated) if dated else 0
        )
        entry["average_net_milli_cents"] = average_milli(
            as_int(entry, "net_cents"), as_int(entry, "settlements")
        )
        cycle_rows.append(entry)
    total_net = sum(as_int(r, "net_cents") for r in cycle_rows)
    for entry in cycle_rows:
        entry["net_share_permille"] = permille_of(as_int(entry, "net_cents"), total_net)
    return {
        "statuses": cycle_rows,
        "status_total": len(cycle_source),
        **common.totals_of(cycle_rows, ("settlements", "gross_cents")),
        "net_cents": total_net,
        "limit": limit,
        "without_due_date": sum(as_int(r, "without_due_date") for r in cycle_rows),
    }


def partner_session_quality(
    conn: sqlite3.Connection, quality_start: date, quality_end: date, *, limit: int = 20
) -> Record:
    """Roaming session outcomes per partner, faults included.

    Completion share divides by every started roaming session, so a
    partner whose drivers keep faulting cannot look clean by only
    counting the sessions that finished. Missing external ids are
    counted because settlement evidence needs them.
    """
    common.validate_limit(limit, maximum=233)
    quality_window = period_bounds(quality_start, quality_end)
    quality_source = conn.execute(
        "SELECT qp.id AS partner_id, qp.code AS partner_code,"
        " COUNT(qs.id) AS started,"
        " COALESCE(SUM(qs.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(qs.status = 'faulted'), 0) AS faulted,"
        " COALESCE(SUM(qs.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(qs.status = 'active'), 0) AS active,"
        " COALESCE(SUM(qs.external_id IS NULL"
        " OR qs.external_id = ''), 0) AS missing_external_id,"
        " COALESCE(SUM(qs.energy_mwh * (qs.status = 'completed')), 0) AS energy_mwh,"
        " COALESCE(SUM(qs.idle_minutes), 0) AS idle_minutes"
        " FROM roaming_partners qp"
        " LEFT JOIN sessions qs ON qs.roaming_partner_id = qp.id"
        " AND qs.started_at >= ? AND qs.started_at < ?"
        " GROUP BY qp.id, qp.code ORDER BY started DESC, qp.id",
        quality_window,
    ).fetchall()
    quality_rows: list[Record] = []
    for row in quality_source[:limit]:
        entry = typed_row(
            row,
            ints=(
                "partner_id",
                "started",
                "completed",
                "faulted",
                "cancelled",
                "active",
                "missing_external_id",
                "energy_mwh",
                "idle_minutes",
            ),
            strs=("partner_code",),
        )
        entry["completion_permille"] = permille_of(
            as_int(entry, "completed"), as_int(entry, "started")
        )
        entry["faulted_permille"] = permille_of(as_int(entry, "faulted"), as_int(entry, "started"))
        entry["average_energy_milli_mwh"] = (
            average_milli(as_int(entry, "energy_mwh"), as_int(entry, "completed"))
            if entry["completed"]
            else 0
        )
        quality_rows.append(entry)
    return {
        "period": period_pair(quality_start, quality_end),
        "partners": quality_rows,
        "partner_total": len(quality_source),
        "shown_partners": len(quality_rows),
        **common.totals_of(quality_rows, ("started", "completed")),
        "missing_external_id": sum(as_int(r, "missing_external_id") for r in quality_rows),
    }
