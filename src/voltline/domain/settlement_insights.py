"""Settlement read models: reconcile, aging, dispute evidence.

Split from roaming_insights: partner scorecards describe the
relationship, while these reports audit individual settlements
against the sessions they claim to cover."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, load, validate_limit
from voltline.domain.roaming import settlement_preview
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import parse_date, period_bounds

_AGING_BUCKETS = ("current", "1_30", "31_60", "61_90", "over_90", "no_due_date")


def settlement_reconcile(conn: sqlite3.Connection, settlement_id: int) -> Record:
    """Recompute a settlement from its sessions and diff every amount.

    A mismatch means sessions landed in the period after generation,
    or the partner commission changed; either way the stored row is
    left untouched and the difference is the answer.
    """
    audited = load(conn, "settlement", settlement_id)
    partner_id = as_int(audited, "roaming_partner_id")
    preview = settlement_preview(
        conn, partner_id, parse_date(str(audited["period_start"])),
        parse_date(str(audited["period_end"])))
    stored = {"gross_cents": as_int(audited, "gross_cents"),
              "commission_cents": as_int(audited, "commission_cents"),
              "net_cents": as_int(audited, "net_cents"),
              "session_count": as_int(audited, "session_count")}
    recomputed = {"gross_cents": as_int(preview, "gross_cents"),
                  "commission_cents": as_int(preview, "commission_cents"),
                  "net_cents": as_int(preview, "net_cents"),
                  "session_count": as_int(preview, "session_count")}
    differences = {key: recomputed[key] - stored[key] for key in stored}
    return {
        "settlement_id": settlement_id, "roaming_partner_id": partner_id,
        "status": audited["status"],
        "period": [audited["period_start"], audited["period_end"]],
        "stored_arithmetic_ok": (
            stored["gross_cents"] - stored["commission_cents"]
            == stored["net_cents"]),
        "stored": stored, "recomputed": recomputed,
        "differences": differences, "matches": not any(differences.values()),
        "energy_mwh": as_int(preview, "energy_mwh"),
        "commission_bps": as_int(preview, "commission_bps"),
    }


def _aging_bucket(days_overdue: int | None) -> str:
    if days_overdue is None:
        return "no_due_date"
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "1_30"
    if days_overdue <= 60:
        return "31_60"
    if days_overdue <= 90:
        return "61_90"
    return "over_90"


def settlement_aging(conn: sqlite3.Connection, today: date) -> Record:
    """Issued/disputed settlements bucketed by days past their due date.

    Drafts are not yet owed; every open settlement id is listed in its
    bucket, so the report never truncates silently.
    """
    rows = conn.execute(
        "SELECT id, roaming_partner_id, status, due_on, gross_cents,"
        " commission_cents, net_cents FROM settlements"
        " WHERE status IN ('issued', 'disputed') ORDER BY due_on, id").fetchall()
    counts = dict.fromkeys(_AGING_BUCKETS, 0)
    gross_by = dict.fromkeys(_AGING_BUCKETS, 0)
    net_by = dict.fromkeys(_AGING_BUCKETS, 0)
    ids_by: dict[str, list[int]] = {label: [] for label in _AGING_BUCKETS}
    overdue_count = overdue_net = 0
    oldest_due: str | None = None
    for row in rows:
        due = parse_date(str(row["due_on"])) if row["due_on"] else None
        days = (today - due).days if due else None
        label = _aging_bucket(days)
        counts[label] += 1
        gross_by[label] += int(row["gross_cents"])
        net_by[label] += int(row["net_cents"])
        ids_by[label].append(int(row["id"]))
        if days is not None and days > 0:
            overdue_count += 1
            overdue_net += int(row["net_cents"])
            oldest_due = str(row["due_on"]) if oldest_due is None else min(
                oldest_due, str(row["due_on"]))
    return {
        "as_of": today.isoformat(), "open_settlements": len(rows),
        "overdue_settlements": overdue_count,
        "overdue_net_cents": overdue_net, "oldest_due_on": oldest_due,
        "buckets": [{"bucket": label, "settlements": counts[label],
                     "gross_cents": gross_by[label],
                     "net_cents": net_by[label],
                     "settlement_ids": ids_by[label]}
                    for label in _AGING_BUCKETS],
    }


def settlement_dispute_pack(conn: sqlite3.Connection, settlement_id: int,
                            limit: int = 100) -> Record:
    """The evidence behind a settlement: totals plus its sessions.

    The list is capped by ``limit`` but the true total and truncation
    are always stated, never silently shortened.
    """
    validate_limit(limit, 1000)
    disputed = load(conn, "settlement", settlement_id)
    owner_id = as_int(disputed, "roaming_partner_id")
    owner = load(conn, "roaming_partner", owner_id)
    bounds = period_bounds(parse_date(str(disputed["period_start"])),
                           parse_date(str(disputed["period_end"])))
    totals = conn.execute(
        "SELECT COUNT(*) AS sessions, COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS gross_cents,"
        " COALESCE(SUM(tax_cents), 0) AS tax_cents FROM sessions"
        " WHERE roaming_partner_id = ? AND status = 'completed' AND ended_at >= ?"
        " AND ended_at < ?", (owner_id, *bounds)).fetchone()
    sessions = [dict(row) for row in conn.execute(
        "SELECT id, external_id, connector_id, tariff_id, started_at, ended_at,"
        " energy_mwh, amount_cents, tax_cents, idle_minutes FROM sessions"
        " WHERE roaming_partner_id = ? AND status = 'completed'"
        " AND ended_at >= ? AND ended_at < ? ORDER BY ended_at, id LIMIT ?",
        (owner_id, *bounds, limit)).fetchall()]
    session_total = int(totals["sessions"])
    return {
        "settlement": {
            "id": settlement_id, "status": disputed["status"],
            "period": [disputed["period_start"], disputed["period_end"]],
            "due_on": disputed["due_on"],
            "gross_cents": as_int(disputed, "gross_cents"),
            "commission_cents": as_int(disputed, "commission_cents"),
            "net_cents": as_int(disputed, "net_cents"),
            "session_count": as_int(disputed, "session_count"),
        },
        "partner": {
            "id": owner_id, "code": owner["code"], "name": owner["name"],
            "status": owner["status"],
            "commission_bps": as_int(owner, "commission_bps"),
            "settlement_currency": owner["settlement_currency"],
        },
        "session_totals": {
            "sessions": session_total, "energy_mwh": int(totals["energy_mwh"]),
            "gross_cents": int(totals["gross_cents"]),
            "tax_cents": int(totals["tax_cents"]),
        },
        "gross_difference_cents": (
            int(totals["gross_cents"]) - as_int(disputed, "gross_cents")),
        "count_difference": session_total - as_int(disputed, "session_count"),
        "sessions": sessions, "sessions_returned": len(sessions),
        "sessions_total": session_total,
        "truncated": session_total > len(sessions), "limit": limit,
    }


def period_length_bands(conn: sqlite3.Connection, slen_start: date,
                        slen_end: date) -> Record:
    """Settlements by period length, net payable per band.

    Monthly settlement is the contract rhythm; weekly runs cost
    reconciliation effort and extended runs usually mean a missed
    cycle, so each band carries its own net and session weight.
    """
    slen_bounds = period_bounds(slen_start, slen_end)
    slen_source = conn.execute(
        "SELECT CASE WHEN slen_days <= 7 THEN 'weekly'"
        " WHEN slen_days <= 14 THEN 'fortnightly'"
        " WHEN slen_days <= 31 THEN 'monthly' ELSE 'extended' END AS band,"
        " COUNT(*) AS settlements, COUNT(DISTINCT slen_partner) AS partners,"
        " COALESCE(SUM(slen_gross), 0) AS gross_cents,"
        " COALESCE(SUM(slen_commission), 0) AS commission_cents,"
        " COALESCE(SUM(slen_net), 0) AS net_cents,"
        " COALESCE(SUM(slen_sessions), 0) AS sessions,"
        " COALESCE(SUM(slen_open), 0) AS open_settlements,"
        " COALESCE(SUM(slen_days), 0) AS period_days FROM ("
        " SELECT CAST(julianday(st.period_end) - julianday(st.period_start)"
        " AS INTEGER) + 1 AS slen_days, st.roaming_partner_id AS slen_partner,"
        " st.gross_cents AS slen_gross, st.commission_cents AS slen_commission,"
        " st.net_cents AS slen_net, st.session_count AS slen_sessions,"
        " st.status IN ('draft', 'issued', 'disputed') AS slen_open"
        " FROM settlements st WHERE st.period_start >= substr(?, 1, 10)"
        " AND st.period_start < substr(?, 1, 10) AND st.status != 'cancelled')"
        " GROUP BY band", slen_bounds).fetchall()
    slen_found = {str(r["band"]): r for r in slen_source}
    slen_total = sum(int(r["settlements"]) for r in slen_source)
    slen_rows: list[Record] = []
    for slen_label in ("weekly", "fortnightly", "monthly", "extended"):
        slen_row = slen_found.get(slen_label)
        if slen_row is None:
            slen_rows.append({
                "band": slen_label, "settlements": 0, "partners": 0,
                "gross_cents": 0, "commission_cents": 0, "net_cents": 0,
                "sessions": 0, "open_settlements": 0, "share_permille": 0,
                "average_days_milli": 0})
        else:
            slen_entry = common.typed_row(
                slen_row, ints=("settlements", "partners", "gross_cents",
                                "commission_cents", "net_cents", "sessions",
                                "open_settlements", "period_days"), strs=("band",))
            slen_count = as_int(slen_entry, "settlements")
            slen_entry["share_permille"] = common.permille_of(slen_count, slen_total)
            slen_entry["average_days_milli"] = average_milli(
                as_int(slen_entry, "period_days"), slen_count)
            del slen_entry["period_days"]
            slen_rows.append(slen_entry)
    slen_dominant = max(slen_rows, key=lambda r: as_int(r, "settlements"))
    return {
        "period": common.period_pair(slen_start, slen_end), "bands": slen_rows,
        "settlements": slen_total, "dominant_band": slen_dominant["band"],
        **common.totals_of(slen_rows, ("gross_cents", "commission_cents",
                                       "net_cents", "sessions",
                                       "open_settlements")),
    }
