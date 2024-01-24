"""Cross-customer reports: account attributes against money and activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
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


def customer_joined_cohort_sessions(conn: sqlite3.Connection,
                                    cohort_start: date, cohort_end: date) -> Record:
    """Period charging by customer joined-year cohort.

          Cohort counts say who signed up; this says which cohorts
          still charge. Active share per cohort separates a growing
          base from a growing graveyard. Customers with no joined date
          recorded are named unknown, never assigned a year.
    """
    cohort_bounds = period_bounds(cohort_start, cohort_end)
    cohort_source = conn.execute(
        "SELECT CASE WHEN cu.joined_on IS NULL THEN 'unknown'"
        " WHEN substr(cu.joined_on, 1, 4) < '2024' THEN 'pre_2024'"
        " WHEN substr(cu.joined_on, 1, 4) = '2024' THEN '2024'"
        " WHEN substr(cu.joined_on, 1, 4) = '2025' THEN '2025'"
        " ELSE '2026_plus' END AS cohort,"
        " COUNT(DISTINCT cu.id) AS customers, COUNT(ss.id) AS sessions,"
        " COUNT(DISTINCT ss.customer_id) AS active_customers,"
        " COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ss.amount_cents), 0) AS amount_cents"
        " FROM customers cu LEFT JOIN sessions ss"
        " ON ss.customer_id = cu.id AND ss.status = 'completed'"
        " AND ss.ended_at >= ? AND ss.ended_at < ? GROUP BY cohort", cohort_bounds).fetchall()
    cohort_total = sum(int(r["sessions"]) for r in cohort_source)
    cohort_rows = band_rows(cohort_source, key="cohort",
                            labels=("unknown", "pre_2024", "2024", "2025", "2026_plus"),
                            ints=("customers", "sessions", "active_customers", "energy_mwh",
                                "amount_cents"))
    for cohort_entry in cohort_rows:
        cohort_entry["active_permille"] = permille_of(
            as_int(cohort_entry, "active_customers"), as_int(cohort_entry, "customers"))
        cohort_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(cohort_entry, "sessions"), as_int(cohort_entry, "customers"))
    return {
        "period": period_pair(cohort_start, cohort_end), "cohorts": cohort_rows,
        "sessions": cohort_total,
        "customers": sum(as_int(r, "customers") for r in cohort_rows),
    }
