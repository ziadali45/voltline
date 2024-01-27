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
        "SELECT cp.status AS customer_status,"
        " COUNT(DISTINCT cp.id) AS customers, COUNT(pm.id) AS payments,"
        " COALESCE(SUM(pm.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(pm.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(pm.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(CASE WHEN pm.status = 'completed'"
        " THEN pm.amount_cents END), 0) AS completed_cents,"
        " COALESCE(SUM(CASE WHEN pm.status = 'refunded'"
        " THEN pm.amount_cents END), 0) AS refunded_cents"
        " FROM customers cp LEFT JOIN payments pm"
        " ON pm.customer_id = cp.id AND pm.received_at >= ?"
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
        "SELECT CASE WHEN ch.joined_on IS NULL THEN 'unknown'"
        " WHEN substr(ch.joined_on, 1, 4) < '2024' THEN 'pre_2024'"
        " WHEN substr(ch.joined_on, 1, 4) = '2024' THEN '2024'"
        " WHEN substr(ch.joined_on, 1, 4) = '2025' THEN '2025'"
        " ELSE '2026_plus' END AS cohort,"
        " COUNT(DISTINCT ch.id) AS customers, COUNT(ss.id) AS sessions,"
        " COUNT(DISTINCT ss.customer_id) AS active_customers,"
        " COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ss.amount_cents), 0) AS amount_cents"
        " FROM customers ch LEFT JOIN sessions ss"
        " ON ss.customer_id = ch.id AND ss.status = 'completed'"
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
    keystatus_source = conn.execute(
        "SELECT ka.status AS customer_status,"
        " COUNT(DISTINCT ka.id) AS customers, COUNT(ak.id) AS api_keys,"
        " COALESCE(SUM(ak.status = 'active'), 0) AS active_keys,"
        " COALESCE(SUM(ak.status = 'revoked'), 0) AS revoked_keys,"
        " COALESCE(SUM(ak.status = 'expired'), 0) AS expired_keys,"
        " COALESCE(SUM(ak.scopes LIKE '%admin%'), 0) AS admin_keys,"
        " COALESCE(SUM(ak.last_used_at IS NULL), 0) AS never_used"
        " FROM customers ka LEFT JOIN api_keys ak"
        " ON ak.customer_id = ka.id GROUP BY customer_status").fetchall()
    keystatus_total = sum(int(r["api_keys"]) for r in keystatus_source)
    keystatus_rows = band_rows(keystatus_source, key="customer_status",
                               labels=("active", "suspended", "closed"),
                               ints=("customers", "api_keys", "active_keys", "revoked_keys",
                                   "expired_keys", "admin_keys", "never_used"))
    for keystatus_entry in keystatus_rows:
        keystatus_entry["keys_per_customer_milli"] = average_milli_or_zero(
            as_int(keystatus_entry, "api_keys"), as_int(keystatus_entry, "customers"))
        keystatus_entry["active_permille"] = permille_of(
            as_int(keystatus_entry, "active_keys"), as_int(keystatus_entry, "api_keys"))
    return {
        "statuses": keystatus_rows, "api_keys": keystatus_total,
        "active_keys": sum(as_int(r, "active_keys") for r in keystatus_rows),
        "admin_keys": sum(as_int(r, "admin_keys") for r in keystatus_rows),
    }


def notification_channel_customer_status(conn: sqlite3.Connection) -> Record:
    """Notifications by channel with recipient account status.

          Channel mix counts messages; this asks who they went to.
          Messages queued for suspended accounts are wasted sends and
          sometimes a compliance problem, so suspended recipients are
          counted per channel beside delivery outcomes. Payloads are
          never shown, only whether a summary was recorded.
    """
    notifstatus_source = conn.execute(
        "SELECT nt.channel AS channel, COUNT(*) AS notifications,"
        " COUNT(DISTINCT nt.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN nc.status = 'suspended'"
        " THEN nc.id END) AS suspended_customers,"
        " COALESCE(SUM(nt.status = 'queued'), 0) AS queued,"
        " COALESCE(SUM(nt.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(nt.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(nt.payload_summary IS NOT NULL), 0) AS payload_known"
        " FROM notifications nt JOIN customers nc"
        " ON nc.id = nt.customer_id GROUP BY channel").fetchall()
    notifstatus_total = sum(int(r["notifications"]) for r in notifstatus_source)
    notifstatus_rows = band_rows(notifstatus_source, key="channel",
                                 labels=("email", "sms", "push"),
                                 ints=("notifications", "customers", "suspended_customers",
                                     "queued", "sent", "failed", "payload_known"))
    for notifstatus_entry in notifstatus_rows:
        notifstatus_entry["failure_permille"] = permille_of(
            as_int(notifstatus_entry, "failed"), as_int(notifstatus_entry, "notifications"))
        notifstatus_entry["sent_permille"] = permille_of(
            as_int(notifstatus_entry, "sent"), as_int(notifstatus_entry, "notifications"))
    return {
        "channels": notifstatus_rows, "notifications": notifstatus_total,
        "queued": sum(as_int(r, "queued") for r in notifstatus_rows),
        "failed": sum(as_int(r, "failed") for r in notifstatus_rows),
    }


def customer_credit_band_reservations(conn: sqlite3.Connection,
                                      creditres_start: date, creditres_end: date) -> Record:
    """Reservation outcomes by customer credit limit band.

          Credit limits gate charging, not booking; this checks whether
          low-limit accounts book and abandon plugs at higher rates.
          Bands are in major units from the cent limit, with a zero
          limit named apart from a small one.
    """
    creditres_bounds = period_bounds(creditres_start, creditres_end)
    creditres_source = conn.execute(
        "SELECT CASE WHEN cr.credit_limit_cents = 0 THEN 'zero'"
        " WHEN cr.credit_limit_cents < 5000 THEN 'under_50'"
        " WHEN cr.credit_limit_cents < 20000 THEN '50_to_199'"
        " ELSE '200_plus' END AS credit_band,"
        " COUNT(DISTINCT cr.id) AS customers, COUNT(rb.id) AS reservations,"
        " COALESCE(SUM(rb.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(rb.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rb.hold_fee_cents), 0) AS hold_fees_cents"
        " FROM customers cr LEFT JOIN reservations rb"
        " ON rb.customer_id = cr.id AND rb.starts_at >= ?"
        " AND rb.starts_at < ? GROUP BY credit_band", creditres_bounds).fetchall()
    creditres_total = sum(int(r["reservations"]) for r in creditres_source)
    creditres_rows = band_rows(creditres_source, key="credit_band",
                               labels=("zero", "under_50", "50_to_199", "200_plus"),
                               ints=("customers", "reservations", "completed", "no_show",
                                   "cancelled", "hold_fees_cents"))
    for creditres_entry in creditres_rows:
        creditres_entry["no_show_permille"] = permille_of(
            as_int(creditres_entry, "no_show"), as_int(creditres_entry, "reservations"))
        creditres_entry["bookings_per_customer_milli"] = average_milli_or_zero(
            as_int(creditres_entry, "reservations"), as_int(creditres_entry, "customers"))
    return {
        "period": period_pair(creditres_start, creditres_end), "bands": creditres_rows,
        "reservations": creditres_total,
        "no_show": sum(as_int(r, "no_show") for r in creditres_rows),
    }
