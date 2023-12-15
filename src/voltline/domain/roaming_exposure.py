"""Roaming exposure: partner concentration and settlement exposure."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, totals_of, typed_row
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
        **totals_of(exposure_rows,
            ("open_settlements", "open_net_cents", "overdue_net_cents", "disputed_net_cents")),
        "draft_settlements": int(drafts["draft_settlements"]),
        "draft_net_cents": int(drafts["draft_net_cents"]),
    }


def partner_status_mix(conn: sqlite3.Connection, pstatus_start: date,
                       pstatus_end: date) -> Record:
    """Roaming partners by lifecycle status with period trading.

    Commission is computed per partner before grouping, because
    partners carry different rates; applying an average rate to a
    status total would invent money. Suspended partners with
    period sessions are the row that needs explaining.
    """
    pstatus_bounds = period_bounds(pstatus_start, pstatus_end)
    pstatus_source = conn.execute(
        "WITH partner_trade AS ("
        " SELECT rp.id AS partner_id, rp.status AS status,"
        " rp.commission_bps AS commission_bps, COUNT(rs.id) AS sessions,"
        " COALESCE(SUM(rs.amount_cents), 0) AS gross_cents,"
        " COALESCE(SUM(rs.energy_mwh), 0) AS energy_mwh"
        " FROM roaming_partners rp LEFT JOIN sessions rs"
        " ON rs.roaming_partner_id = rp.id AND rs.status = 'completed'"
        " AND rs.ended_at >= ? AND rs.ended_at < ? GROUP BY rp.id)"
        " SELECT status, COUNT(*) AS partners, SUM(sessions) AS sessions,"
        " SUM(gross_cents) AS gross_cents, SUM(energy_mwh) AS energy_mwh,"
        " SUM(gross_cents * commission_bps / 10000) AS commission_cents"
        " FROM partner_trade GROUP BY status", pstatus_bounds).fetchall()
    pstatus_found = {str(r["status"]): r for r in pstatus_source}
    pstatus_total = sum(int(r["partners"]) for r in pstatus_source)
    pstatus_rows: list[Record] = []
    for pstatus_label in ("active", "suspended", "terminated"):
        pstatus_row = pstatus_found.get(pstatus_label)
        if pstatus_row is None:
            pstatus_rows.append({
                "status": pstatus_label, "partners": 0, "sessions": 0,
                "gross_cents": 0, "energy_mwh": 0, "commission_cents": 0,
                "net_cents": 0, "share_permille": 0})
        else:
            pstatus_entry = typed_row(
                pstatus_row, ints=("partners", "sessions", "gross_cents",
                                   "energy_mwh", "commission_cents"), strs=("status",))
            pstatus_entry["net_cents"] = (as_int(pstatus_entry, "gross_cents")
                                          - as_int(pstatus_entry, "commission_cents"))
            pstatus_entry["share_permille"] = permille_of(
                as_int(pstatus_entry, "partners"), pstatus_total)
            pstatus_rows.append(pstatus_entry)
    return {
        "period": period_pair(pstatus_start, pstatus_end),
        "statuses": pstatus_rows, "partners": pstatus_total,
        **totals_of(pstatus_rows, ("sessions", "gross_cents", "commission_cents", "net_cents")),
    }


def settlement_due_weekday(conn: sqlite3.Connection, due_start: date,
                           due_end: date) -> Record:
    """Settlements by due weekday, open money beside paid.

    Due dates landing on weekends settle late in practice; the
    weekday shape shows whether terms are generating that friction
    or whether the calendar is clean.
    """
    due_bounds = period_bounds(due_start, due_end)
    due_source = conn.execute(
        "SELECT CAST(strftime('%w', sd.due_on) AS INTEGER) AS weekday,"
        " COUNT(*) AS settlements,"
        " COALESCE(SUM(sd.status = 'paid'), 0) AS paid,"
        " COALESCE(SUM(sd.status IN ('draft', 'issued', 'disputed')), 0) AS open,"
        " COALESCE(SUM(sd.net_cents), 0) AS net_cents,"
        " COALESCE(SUM(CASE WHEN sd.status IN ('draft', 'issued', 'disputed')"
        " THEN sd.net_cents END), 0) AS open_net_cents,"
        " COALESCE(SUM(sd.session_count), 0) AS session_count"
        " FROM settlements sd WHERE sd.due_on IS NOT NULL"
        " AND sd.due_on >= substr(?, 1, 10) AND sd.due_on < substr(?, 1, 10)"
        " GROUP BY weekday", due_bounds).fetchall()
    due_found = {int(r["weekday"]): r for r in due_source}
    due_total = sum(int(r["settlements"]) for r in due_source)
    due_rows: list[Record] = []
    for due_number, due_label in ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                                  (4, "thursday"), (5, "friday"), (6, "saturday"),
                                  (0, "sunday")):
        due_row = due_found.get(due_number)
        if due_row is None:
            due_rows.append({
                "weekday": due_label, "settlements": 0, "paid": 0, "open": 0,
                "net_cents": 0, "open_net_cents": 0, "share_permille": 0,
                "session_count": 0})
        else:
            due_entry = typed_row(
                due_row, ints=("settlements", "paid", "open", "net_cents",
                               "open_net_cents", "session_count"))
            due_entry["weekday"] = due_label
            due_entry["share_permille"] = permille_of(
                as_int(due_entry, "settlements"), due_total)
            due_rows.append(due_entry)
    return {
        "period": period_pair(due_start, due_end), "weekdays": due_rows,
        "settlements": due_total,
        "weekend_settlements": as_int(due_rows[5], "settlements")
        + as_int(due_rows[6], "settlements"),
        **totals_of(due_rows, ("net_cents", "open_net_cents", "paid", "open")),
    }
