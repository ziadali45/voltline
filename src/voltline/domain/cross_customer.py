"""Cross-customer reports: account attributes against money and activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of
from voltline.store import Record
from voltline.timeutil import period_bounds


def customer_status_payments(conn: sqlite3.Connection,
                             custpay_start: date, custpay_end: date) -> Record:
    """Payments by customer account status in a period.

          Money arriving from suspended or closed accounts is a
          collections signal, not ordinary revenue; banding payment
          outcomes by account status keeps it visible. Net is completed
          minus refunded, stated per band rather than netted globally.
    """
    custpay_bounds = period_bounds(custpay_start, custpay_end)
    custpay_source = conn.execute(
        "SELECT cu.status AS customer_status,"
        " COUNT(DISTINCT cu.id) AS customers, COUNT(pm.id) AS payments,"
        " COALESCE(SUM(pm.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(pm.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(pm.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(CASE WHEN pm.status = 'completed'"
        " THEN pm.amount_cents END), 0) AS completed_cents,"
        " COALESCE(SUM(CASE WHEN pm.status = 'refunded'"
        " THEN pm.amount_cents END), 0) AS refunded_cents"
        " FROM customers cu LEFT JOIN payments pm"
        " ON pm.customer_id = cu.id AND pm.received_at >= ?"
        " AND pm.received_at < ? GROUP BY customer_status", custpay_bounds).fetchall()
    custpay_total = sum(int(r["payments"]) for r in custpay_source)
    custpay_rows = band_rows(custpay_source, key="customer_status",
                             labels=("active", "suspended", "closed"),
                             ints=("customers", "payments", "completed", "refunded", "failed",
                                 "completed_cents", "refunded_cents"))
    for custpay_entry in custpay_rows:
        custpay_entry["net_cents"] = (as_int(custpay_entry, "completed_cents")
            - as_int(custpay_entry, "refunded_cents"))
        custpay_entry["failure_permille"] = permille_of(
            as_int(custpay_entry, "failed"), as_int(custpay_entry, "payments"))
    return {
        "period": period_pair(custpay_start, custpay_end), "statuses": custpay_rows,
        "payments": custpay_total,
        "net_cents": sum(as_int(r, "net_cents") for r in custpay_rows),
    }
