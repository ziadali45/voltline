"""Cross-customer reports: account attributes against money and activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CREDIT_BANDS,
    as_int,
    band_report,
    band_rows,
    permille_of,
)
from voltline.money import average_milli_or_zero
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.specs_platform import NOTIFICATION_CHANNELS
from voltline.store import Record
from voltline.timeutil import period_bounds


def customer_status_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by customer account status in a period.

    Money arriving from suspended or closed accounts is a
    collections signal, not ordinary revenue; banding payment
    outcomes by account status keeps it visible. Net is completed
    minus refunded, stated per band rather than netted globally.
    """
    return band_report(conn, "SELECT cp.status AS customer_status, COUNT(DISTINCT cp.id) AS "
        "customers, COUNT(pm.id) AS payments, COALESCE(SUM(pm.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(pm.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(pm.status = 'failed'), 0) AS failed, COALESCE(SUM(CASE WHEN pm.status "
        "= 'completed' THEN pm.amount_cents END), 0) AS completed_cents, COALESCE(SUM(CASE "
        "WHEN pm.status = 'refunded' THEN pm.amount_cents END), 0) AS refunded_cents FROM "
        "customers cp LEFT JOIN payments pm ON pm.customer_id = cp.id AND pm.received_at >= "
        "? AND pm.received_at < ? GROUP BY customer_status",
        period_bounds(start, end), rows_key="statuses", key="customer_status",
        labels=CUSTOMER_STATUSES, totals=("net_cents", "payments"), period=(start, end),
        ints=("customers", "payments", "completed", "refunded", "failed", "completed_cents",
        "refunded_cents"), derived=(("net_cents", "diff", "completed_cents", "refunded_cents"),
        ("failure_permille", "permille", "failed", "payments")))


def customer_joined_cohort_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Period charging by customer joined-year cohort.

    Cohort counts say who signed up; this says which cohorts
    still charge. Active share per cohort separates a growing
    base from a growing graveyard. Customers with no joined date
    recorded are named unknown, never assigned a year.
    """
    return band_report(conn, "SELECT CASE WHEN ch.joined_on IS NULL THEN 'unknown' WHEN "
        "substr(ch.joined_on, 1, 4) < '2024' THEN 'pre_2024' WHEN substr(ch.joined_on, 1, "
        "4) = '2024' THEN '2024' WHEN substr(ch.joined_on, 1, 4) = '2025' THEN '2025' ELSE "
        "'2026_plus' END AS cohort, COUNT(DISTINCT ch.id) AS customers, COUNT(ss.id) AS "
        "sessions, COUNT(DISTINCT ss.customer_id) AS active_customers, "
        "COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(ss.amount_cents), 0) "
        "AS amount_cents FROM customers ch LEFT JOIN sessions ss ON ss.customer_id = ch.id "
        "AND ss.status = 'completed' AND ss.ended_at >= ? AND ss.ended_at < ? GROUP BY "
        "cohort",
        period_bounds(start, end), rows_key="cohorts", key="cohort", labels=("unknown",
        "pre_2024", "2024", "2025", "2026_plus"), totals=("customers", "sessions"),
        period=(start, end), ints=("customers", "sessions", "active_customers", "energy_mwh",
        "amount_cents"),
        derived=(("active_permille", "permille", "active_customers", "customers"),
        ("sessions_per_customer_milli", "avg_milli", "sessions", "customers")))


def vehicle_standard_customer_status(conn: sqlite3.Connection) -> Record:
    """Vehicles by connector standard with owner account status.

          A standard whose owners are disproportionately suspended is a
          collections or fraud pattern, not a fleet pattern. Battery
          average uses only vehicles with capacity recorded, so missing
          data cannot read as small batteries.
    """
    vehstd_source = conn.execute(
        "SELECT vh.connector_standard AS standard,"
        " COUNT(*) AS vehicles, COUNT(DISTINCT vh.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN cu.status = 'suspended'"
        " THEN cu.id END) AS suspended_customers,"
        " COALESCE(SUM(vh.battery_capacity_kwh IS NOT NULL), 0)"
        " AS battery_known,"
        " COALESCE(SUM(vh.battery_capacity_kwh), 0) AS battery_kwh_total"
        " FROM vehicles vh JOIN customers cu ON cu.id = vh.customer_id"
        " WHERE vh.connector_standard IS NOT NULL GROUP BY standard").fetchall()
    vehstd_total = sum(int(r["vehicles"]) for r in vehstd_source)
    vehstd_rows = band_rows(vehstd_source, key="standard",
                            labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                            ints=("vehicles", "customers", "suspended_customers",
                                "battery_known", "battery_kwh_total"))
    for vehstd_entry in vehstd_rows:
        vehstd_entry["suspended_permille"] = permille_of(
            as_int(vehstd_entry, "suspended_customers"),
            as_int(vehstd_entry, "customers"))
        vehstd_entry["average_battery_milli_kwh"] = average_milli_or_zero(
            as_int(vehstd_entry, "battery_kwh_total"),
            as_int(vehstd_entry, "battery_known"))
        del vehstd_entry["battery_kwh_total"]
    return {
        "standards": vehstd_rows, "vehicles": vehstd_total,
        "suspended_customers": sum(
            as_int(r, "suspended_customers") for r in vehstd_rows),
    }


def customer_status_api_keys(conn: sqlite3.Connection) -> Record:
    """API keys by customer account status.

    Active keys belonging to suspended or closed accounts should
    not exist; counting them by account status turns that policy
    into a number. Only counts and scope tallies are reported:
    hashes and prefixes never leave the store.
    """
    return band_report(conn, "SELECT ka.status AS customer_status, COUNT(DISTINCT ka.id) AS "
        "customers, COUNT(ak.id) AS api_keys, COALESCE(SUM(ak.status = 'active'), 0) AS "
        "active_keys, COALESCE(SUM(ak.status = 'revoked'), 0) AS revoked_keys, "
        "COALESCE(SUM(ak.status = 'expired'), 0) AS expired_keys, COALESCE(SUM(ak.scopes "
        "LIKE '%admin%'), 0) AS admin_keys, COALESCE(SUM(ak.last_used_at IS NULL), 0) AS "
        "never_used FROM customers ka LEFT JOIN api_keys ak ON ak.customer_id = ka.id GROUP "
        "BY customer_status",
        rows_key="statuses", key="customer_status", labels=CUSTOMER_STATUSES,
        totals=("active_keys", "admin_keys", "api_keys"), ints=("customers", "api_keys",
        "active_keys", "revoked_keys", "expired_keys", "admin_keys", "never_used"),
        derived=(("keys_per_customer_milli", "avg_milli", "api_keys", "customers"),
        ("active_permille", "permille", "active_keys", "api_keys")))


def notification_channel_customer_status(conn: sqlite3.Connection) -> Record:
    """Notifications by channel with recipient account status.

    Channel mix counts messages; this asks who they went to.
    Messages queued for suspended accounts are wasted sends and
    sometimes a compliance problem, so suspended recipients are
    counted per channel beside delivery outcomes. Payloads are
    never shown, only whether a summary was recorded.
    """
    return band_report(conn, "SELECT nt.channel AS channel, COUNT(*) AS notifications, "
        "COUNT(DISTINCT nt.customer_id) AS customers, COUNT(DISTINCT CASE WHEN nc.status = "
        "'suspended' THEN nc.id END) AS suspended_customers, COALESCE(SUM(nt.status = "
        "'queued'), 0) AS queued, COALESCE(SUM(nt.status = 'sent'), 0) AS sent, "
        "COALESCE(SUM(nt.status = 'failed'), 0) AS failed, COALESCE(SUM(nt.payload_summary "
        "IS NOT NULL), 0) AS payload_known FROM notifications nt JOIN customers nc ON nc.id "
        "= nt.customer_id GROUP BY channel",
        rows_key="channels", key="channel", labels=NOTIFICATION_CHANNELS, totals=("queued",
        "failed", "notifications"), ints=("notifications", "customers", "suspended_customers",
        "queued", "sent", "failed", "payload_known"),
        derived=(("failure_permille", "permille", "failed", "notifications"),
        ("sent_permille", "permille", "sent", "notifications")))


def customer_credit_band_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by customer credit limit band.

    Credit limits gate charging, not booking; this checks whether
    low-limit accounts book and abandon plugs at higher rates.
    Bands are in major units from the cent limit, with a zero
    limit named apart from a small one.
    """
    return band_report(conn, "SELECT CASE WHEN cr.credit_limit_cents = 0 THEN 'zero' WHEN "
        "cr.credit_limit_cents < 5000 THEN 'under_50' WHEN cr.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT cr.id) AS "
        "customers, COUNT(rb.id) AS reservations, COALESCE(SUM(rb.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(rb.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(rb.hold_fee_cents), 0) AS hold_fees_cents FROM customers cr LEFT JOIN "
        "reservations rb ON rb.customer_id = cr.id AND rb.starts_at >= ? AND rb.starts_at < "
        "? GROUP BY credit_band",
        period_bounds(start, end), rows_key="bands", key="credit_band", labels=CREDIT_BANDS,
        totals=("no_show", "reservations"), period=(start, end), ints=("customers",
        "reservations", "completed", "no_show", "cancelled", "hold_fees_cents"),
        derived=(("no_show_permille", "permille", "no_show", "reservations"),
        ("bookings_per_customer_milli", "avg_milli", "reservations", "customers")))
