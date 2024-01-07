"""Payment patterns: daily and weekday cash shape."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.errors import ValidationError
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def daily_profile(conn: sqlite3.Connection, daily_start: date,
                  daily_end: date) -> Record:
    """Net cash by received day, quiet days kept at zero.

    The window is capped at 92 days and refused loudly beyond it
    rather than truncated: a daily series that silently drops its
    tail would misstate the cumulative line it exists to show.
    """
    daily_span = (daily_end - daily_start).days
    if daily_span < 0 or daily_span > 91:
        raise ValidationError(
            "daily profile window must be 1 to 92 days", code="bad_window")
    daily_bounds = period_bounds(daily_start, daily_end)
    daily_source = conn.execute(
        "SELECT substr(pd.received_at, 1, 10) AS received_day,"
        " COALESCE(SUM(pd.status = 'completed'), 0) AS completed_payments,"
        " COALESCE(SUM(CASE WHEN pd.status = 'completed'"
        " THEN pd.amount_cents END), 0) AS completed_cents,"
        " COALESCE(SUM(pd.status = 'refunded'), 0) AS refunded_payments,"
        " COALESCE(SUM(CASE WHEN pd.status = 'refunded'"
        " THEN pd.amount_cents END), 0) AS refunded_cents"
        " FROM payments pd WHERE pd.received_at >= ? AND pd.received_at < ?"
        " GROUP BY received_day", daily_bounds).fetchall()
    daily_found = {str(r["received_day"]): r for r in daily_source}
    daily_rows: list[Record] = []
    cumulative_net = 0
    for daily_offset in range(daily_span + 1):
        daily_label = (daily_start + timedelta(days=daily_offset)).isoformat()
        daily_row = daily_found.get(daily_label)
        if daily_row is None:
            daily_entry: Record = {
                "received_day": daily_label, "completed_payments": 0, "net_cents": 0,
                "completed_cents": 0, "refunded_payments": 0, "refunded_cents": 0}
        else:
            daily_entry = typed_row(
                daily_row, ints=("completed_payments", "completed_cents",
                                 "refunded_payments", "refunded_cents"),
                strs=("received_day",))
            daily_entry["net_cents"] = (as_int(daily_entry, "completed_cents")
                                        - as_int(daily_entry, "refunded_cents"))
        cumulative_net += as_int(daily_entry, "net_cents")
        daily_entry["cumulative_net_cents"] = cumulative_net
        daily_rows.append(daily_entry)
    peak_day = max(daily_rows, key=lambda r: as_int(r, "completed_cents"))
    return {
        "period": period_pair(daily_start, daily_end), "days": daily_rows,
        "active_days": sum(1 for r in daily_rows if as_int(r, "completed_payments")
                           or as_int(r, "refunded_payments")),
        "peak_day": peak_day["received_day"],
        "peak_completed_cents": as_int(peak_day, "completed_cents"),
        **common.totals_of(daily_rows, ("completed_cents", "refunded_cents", "net_cents")),
    }


def weekday_profile(conn: sqlite3.Connection, pday_start: date,
                    pday_end: date) -> Record:
    """Net cash received by weekday, refunded money kept apart.

    Weekend receipts that mostly refund are a different signal
    from weekday receipts that stick; completed and refunded ride
    side by side with the net they produce.
    """
    pday_bounds = period_bounds(pday_start, pday_end)
    pday_source = conn.execute(
        "SELECT CAST(strftime('%w', pw.received_at) AS INTEGER) AS weekday, COUNT(*) AS payments,"
        " COALESCE(SUM(pw.status = 'completed'), 0) AS completed_payments,"
        " COALESCE(SUM(CASE WHEN pw.status = 'completed'"
        " THEN pw.amount_cents END), 0) AS completed_cents,"
        " COALESCE(SUM(CASE WHEN pw.status = 'refunded'"
        " THEN pw.amount_cents END), 0) AS refunded_cents,"
        " COUNT(DISTINCT pw.customer_id) AS customers,"
        " COUNT(DISTINCT pw.method) AS methods"
        " FROM payments pw WHERE pw.received_at >= ? AND pw.received_at < ?"
        " GROUP BY weekday", pday_bounds).fetchall()
    pday_found = {int(r["weekday"]): r for r in pday_source}
    pday_total = sum(int(r["payments"]) for r in pday_source)
    pday_rows: list[Record] = []
    for pday_number, pday_label in common.WEEKDAY_ORDER:
        pday_row = pday_found.get(pday_number)
        if pday_row is None:
            pday_rows.append({
                "weekday": pday_label, "payments": 0, "completed_payments": 0,
                "completed_cents": 0, "refunded_cents": 0, "net_cents": 0,
                "customers": 0, "methods": 0, "share_permille": 0})
        else:
            pday_entry = typed_row(
                pday_row, ints=("payments", "completed_payments",
                                "completed_cents", "refunded_cents",
                                "customers", "methods"))
            pday_entry["weekday"] = pday_label
            pday_entry["net_cents"] = (as_int(pday_entry, "completed_cents")
                                       - as_int(pday_entry, "refunded_cents"))
            pday_entry["share_permille"] = permille_of(
                as_int(pday_entry, "payments"), pday_total)
            pday_rows.append(pday_entry)
    pday_busiest = max(pday_rows, key=lambda r: as_int(r, "payments"))
    return {
        "period": period_pair(pday_start, pday_end), "weekdays": pday_rows,
        "payments": pday_total, "busiest_weekday": pday_busiest["weekday"],
        **common.totals_of(pday_rows, ("completed_cents", "refunded_cents", "net_cents")),
    }


def allocation_lag_bands(conn: sqlite3.Connection, plag_start: date,
                         plag_end: date) -> Record:
    """Allocated payments by days against invoice due date.

    Money arriving before due, on time and late are different
    collection behaviours; unallocated cash is counted apart
    because it has no due date to be late against. References
    are never read.
    """
    plag_bounds = period_bounds(plag_start, plag_end)
    plag_source = conn.execute(
        "SELECT CASE WHEN plag_days <= -8 THEN 'early'"
        " WHEN plag_days <= 0 THEN 'on_time'"
        " WHEN plag_days <= 14 THEN 'late'"
        " ELSE 'very_late' END AS band, COUNT(*) AS payments,"
        " COALESCE(SUM(plag_amount), 0) AS amount_cents,"
        " COALESCE(SUM(plag_days), 0) AS total_lag_days,"
        " COUNT(DISTINCT plag_customer) AS customers,"
        " COUNT(DISTINCT plag_invoice) AS invoices FROM ("
        " SELECT CAST(julianday(date(pm.received_at))"
        " - julianday(iv.due_on) AS INTEGER) AS plag_days,"
        " pm.amount_cents AS plag_amount, pm.customer_id AS plag_customer,"
        " pm.invoice_id AS plag_invoice"
        " FROM payments pm JOIN invoices iv ON iv.id = pm.invoice_id"
        " WHERE pm.status = 'completed' AND iv.due_on IS NOT NULL"
        " AND pm.received_at >= ? AND pm.received_at < ?)"
        " GROUP BY band", plag_bounds).fetchall()
    plag_found = {str(r["band"]): r for r in plag_source}
    plag_total = sum(int(r["payments"]) for r in plag_source)
    plag_rows: list[Record] = []
    for plag_label in ("early", "on_time", "late", "very_late"):
        plag_row = plag_found.get(plag_label)
        if plag_row is None:
            plag_rows.append({
                "band": plag_label, "payments": 0, "amount_cents": 0,
                "invoices": 0, "customers": 0,
                "average_lag_milli_days": 0, "share_permille": 0})
        else:
            plag_entry = typed_row(
                plag_row, ints=("payments", "amount_cents", "total_lag_days",
                                "customers", "invoices"), strs=("band",))
            plag_count = as_int(plag_entry, "payments")
            plag_lag = as_int(plag_entry, "total_lag_days")
            plag_entry["share_permille"] = permille_of(plag_count, plag_total)
            plag_entry["average_lag_milli_days"] = (
                average_milli(plag_lag, plag_count) if plag_lag >= 0
                else -average_milli(-plag_lag, plag_count))
            del plag_entry["total_lag_days"]
            plag_rows.append(plag_entry)
    plag_unallocated = conn.execute(
        "SELECT COUNT(*) AS payments,"
        " COALESCE(SUM(pu.amount_cents), 0) AS amount_cents"
        " FROM payments pu WHERE pu.status = 'completed'"
        " AND pu.invoice_id IS NULL"
        " AND pu.received_at >= ? AND pu.received_at < ?",
        plag_bounds).fetchone()
    return {
        "period": period_pair(plag_start, plag_end), "bands": plag_rows,
        "allocated_payments": plag_total,
        "allocated_cents": sum(as_int(r, "amount_cents") for r in plag_rows),
        "unallocated_payments": int(plag_unallocated["payments"]),
        "unallocated_cents": int(plag_unallocated["amount_cents"]),
    }
