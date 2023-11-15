"""Roaming exposure: partner concentration and settlement exposure."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.store import Record
from voltline.timeutil import period_bounds


def partner_concentration(conn: sqlite3.Connection, conc_start: date,
                          conc_end: date) -> Record:
    """How much roaming gross depends on the largest partners.

    Shares are permille of completed roaming gross; the index sums
    squared shares back to permille like the customer report, and
    the top-one/top-three shares name the dependency directly.
    """
    conc_window = period_bounds(conc_start, conc_end)
    rows = conn.execute(
        "SELECT cp.id AS partner_id, cp.code AS partner_code,"
        " COUNT(cs.id) AS sessions,"
        " COALESCE(SUM(cs.amount_cents), 0) AS gross_cents,"
        " COALESCE(SUM(cs.energy_mwh), 0) AS energy_mwh"
        " FROM roaming_partners cp"
        " JOIN sessions cs ON cs.roaming_partner_id = cp.id"
        " AND cs.status = 'completed' AND cs.started_at >= ?"
        " AND cs.started_at < ?"
        " GROUP BY cp.id, cp.code ORDER BY gross_cents DESC, cp.id",
        conc_window).fetchall()
    total_gross = sum(int(r["gross_cents"]) for r in rows)
    conc_rows: list[Record] = []
    conc_index = 0
    for row in rows:
        entry = typed_row(row, strs=("partner_code",),
                          ints=("partner_id", "sessions", "gross_cents", "energy_mwh"))
        share = permille_of(as_int(entry, "gross_cents"), total_gross)
        conc_index += share * share // 1000
        entry["gross_share_permille"] = share
        conc_rows.append(entry)
    shares = [as_int(r, "gross_share_permille") for r in conc_rows]
    return {
        "period": period_pair(conc_start, conc_end), "partners": conc_rows,
        "partner_total": len(conc_rows), "gross_cents": total_gross,
        "concentration_index_permille": conc_index,
        "top_partner_share_permille": shares[0] if shares else 0,
        "top_three_share_permille": sum(shares[:3]),
        "sessions": sum(as_int(r, "sessions") for r in conc_rows),
    }


def settlement_exposure(conn: sqlite3.Connection, today: date) -> Record:
    """Open settlement exposure: issued money not yet paid, by age.

    Draft settlements are pipeline, not exposure, and are reported
    apart; disputed money stays in exposure because it is still
    owed until the dispute resolves. Age is days past due date.
    """
    rows = conn.execute(
        "SELECT ep.id AS partner_id, ep.code AS partner_code,"
        " COUNT(es.id) AS open_settlements,"
        " COALESCE(SUM(es.net_cents), 0) AS open_net_cents,"
        " COALESCE(SUM(es.status = 'disputed'), 0) AS disputed,"
        " COALESCE(SUM(es.status = 'disputed') * 0"
        " + SUM(es.net_cents * (es.status = 'disputed')), 0)"
        " AS disputed_net_cents,"
        " COALESCE(SUM(es.due_on IS NOT NULL AND es.due_on < ?), 0)"
        " AS overdue,"
        " COALESCE(SUM(es.net_cents * (es.due_on IS NOT NULL"
        " AND es.due_on < ?)), 0) AS overdue_net_cents,"
        " MIN(es.due_on) AS oldest_due_on"
        " FROM roaming_partners ep"
        " JOIN settlements es ON es.roaming_partner_id = ep.id"
        " AND es.status IN ('issued', 'disputed')"
        " GROUP BY ep.id, ep.code ORDER BY open_net_cents DESC, ep.id",
        (today.isoformat(), today.isoformat())).fetchall()
    drafts = conn.execute(
        "SELECT COUNT(*) AS draft_settlements,"
        " COALESCE(SUM(net_cents), 0) AS draft_net_cents"
        " FROM settlements WHERE status = 'draft'").fetchone()
    exposure_rows: list[Record] = []
    for row in rows:
        entry = typed_row(
            row, ints=("partner_id", "open_settlements", "open_net_cents",
                       "disputed", "disputed_net_cents", "overdue",
                       "overdue_net_cents"), strs=("partner_code",))
        entry["oldest_due_on"] = row["oldest_due_on"]
        entry["overdue_share_permille"] = permille_of(
            as_int(entry, "overdue_net_cents"),
            as_int(entry, "open_net_cents"))
        exposure_rows.append(entry)
    return {
        "today": today.isoformat(), "partners": exposure_rows,
        "open_settlements": sum(as_int(r, "open_settlements") for r in exposure_rows),
        "open_net_cents": sum(as_int(r, "open_net_cents") for r in exposure_rows),
        "overdue_net_cents": sum(as_int(r, "overdue_net_cents") for r in exposure_rows),
        "disputed_net_cents": sum(as_int(r, "disputed_net_cents") for r in exposure_rows),
        "draft_settlements": int(drafts["draft_settlements"]),
        "draft_net_cents": int(drafts["draft_net_cents"]),
    }
