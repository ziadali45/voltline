"""Cross-check reports: exposure joined across queues."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def campaign_target_charge_point_status(conn: sqlite3.Connection) -> Record:
    """Campaign targets by charge point status.

    Updating a faulted charger is wasted effort and updating an
    offline one is impossible. Targets by current charge point status
    shows how much of a rollout can actually land.
    """
    tgtcp_source = conn.execute(
        "SELECT tcp.status AS charge_point_status,"
        " COUNT(DISTINCT tcp.id) AS charge_points,"
        " COUNT(DISTINCT tcp.site_id) AS sites,"
        " COUNT(tct.id) AS targets,"
        " COALESCE(SUM(tct.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(tct.status = 'updating'), 0) AS updating,"
        " COALESCE(SUM(tct.status = 'updated'), 0) AS updated,"
        " COALESCE(SUM(tct.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(tct.status = 'rolled_back'), 0) AS rolled_back,"
        " COUNT(DISTINCT tct.campaign_id) AS campaigns,"
        " COUNT(DISTINCT tcc.target_version) AS versions"
        " FROM charge_points tcp LEFT JOIN campaign_targets tct ON tct.charge_point_id ="
        " tcp.id LEFT JOIN firmware_campaigns tcc ON tcc.id = tct.campaign_id"
        " GROUP BY charge_point_status ORDER BY charge_points DESC, charge_point_status").fetchall()
    tgtcp_rows = band_rows(tgtcp_source, key="charge_point_status",
                           labels=("online", "offline", "faulted", "maintenance",
                               "decommissioned"),
                           ints=("charge_points", "sites", "targets", "pending", "updating",
                               "updated", "failed", "rolled_back", "campaigns", "versions"))
    for tgtcp_entry in tgtcp_rows:
        tgtcp_entry["targets_per_point_milli"] = average_milli_or_zero(
            as_int(tgtcp_entry, "targets"), as_int(tgtcp_entry, "charge_points"))
        tgtcp_entry["updated_permille"] = permille_of(
            as_int(tgtcp_entry, "updated"), as_int(tgtcp_entry, "targets"))
        tgtcp_entry["failure_permille"] = permille_of(
            as_int(tgtcp_entry, "failed"), as_int(tgtcp_entry, "targets"))
    return {
        "statuses": tgtcp_rows,
        **totals_of(tgtcp_rows, ("charge_points", "targets", "updated", "failed")),
    }


def load_event_reason_site_country(conn: sqlite3.Connection,
                                   loadctry_start: date, loadctry_end: date) -> Record:
    """Load events by reason across site countries in a period.

    Grid signals are national, emergencies are local, and pooling them
    hides both. Reason rows carry country spread and capped duration
    beside cap size.
    """
    loadctry_bounds = period_bounds(loadctry_start, loadctry_end)
    loadctry_source = conn.execute(
        "SELECT lcr.reason AS reason,"
        " COUNT(*) AS events,"
        " COALESCE(SUM(lcr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(lcr.status = 'active'), 0) AS active_events,"
        " COALESCE(SUM(lcr.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(lcr.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(SUM(CAST(ROUND((julianday(lcr.ends_at) - julianday(lcr.starts_at)) *"
        " 1440) AS INTEGER)), 0) AS duration_minutes,"
        " COUNT(DISTINCT lcr.site_id) AS sites,"
        " COUNT(DISTINCT lcs.country_code) AS countries,"
        " COALESCE(SUM(lcs.status = 'active'), 0) AS active_site_events"
        " FROM load_events lcr JOIN sites lcs ON lcs.id = lcr.site_id"
        " WHERE lcr.starts_at >= ? AND lcr.starts_at < ?"
        " GROUP BY reason ORDER BY events DESC, reason", loadctry_bounds).fetchall()
    loadctry_rows = band_rows(loadctry_source, key="reason",
                              labels=("grid_signal", "peak_shaving", "maintenance", "emergency"),
                              ints=("events", "completed", "active_events", "scheduled",
                                  "cap_kw_total", "duration_minutes", "sites", "countries",
                                  "active_site_events"))
    for loadctry_entry in loadctry_rows:
        loadctry_entry["average_duration_milli_minutes"] = average_milli_or_zero(
            as_int(loadctry_entry, "duration_minutes"), as_int(loadctry_entry, "events"))
        loadctry_entry["average_cap_milli_kw"] = average_milli_or_zero(
            as_int(loadctry_entry, "cap_kw_total"), as_int(loadctry_entry, "events"))
        loadctry_entry["completion_permille"] = permille_of(
            as_int(loadctry_entry, "completed"), as_int(loadctry_entry, "events"))
    return {
        "period": period_pair(loadctry_start, loadctry_end), "reasons": loadctry_rows,
        **totals_of(loadctry_rows, ("events", "cap_kw_total", "duration_minutes")),
    }


def notification_customer_credit_band(conn: sqlite3.Connection) -> Record:
    """Notifications by customer credit limit band.

    Billing messages should follow agreed exposure, not just arrears.
    Notifications by credit band, customers with none included, shows
    whether high-limit accounts hear early or only when overdue.
    """
    notcred_source = conn.execute(
        "SELECT CASE WHEN ncc.credit_limit_cents <= 0 THEN 'zero' WHEN"
        " ncc.credit_limit_cents < 5000 THEN 'under_50' WHEN ncc.credit_limit_cents < 20000"
        " THEN '50_to_199' ELSE '200_plus' END AS credit_band,"
        " COUNT(DISTINCT ncc.id) AS customers,"
        " COUNT(ncn.id) AS notifications,"
        " COALESCE(SUM(ncn.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(ncn.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(ncn.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT ncn.channel) AS channels,"
        " COUNT(DISTINCT ncn.template) AS templates"
        " FROM customers ncc LEFT JOIN notifications ncn ON ncn.customer_id = ncc.id"
        " GROUP BY credit_band ORDER BY customers DESC, credit_band").fetchall()
    notcred_rows = band_rows(notcred_source, key="credit_band",
                             labels=("zero", "under_50", "50_to_199", "200_plus"),
                             ints=("customers", "notifications", "sent", "failed", "queued",
                                 "channels", "templates"))
    for notcred_entry in notcred_rows:
        notcred_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(notcred_entry, "notifications"), as_int(notcred_entry, "customers"))
        notcred_entry["sent_permille"] = permille_of(
            as_int(notcred_entry, "sent"), as_int(notcred_entry, "notifications"))
        notcred_entry["failure_permille"] = permille_of(
            as_int(notcred_entry, "failed"), as_int(notcred_entry, "notifications"))
    return {
        "bands": notcred_rows,
        **totals_of(notcred_rows, ("customers", "notifications", "sent", "failed")),
    }


def api_key_customer_balance_band(conn: sqlite3.Connection) -> Record:
    """Api keys by owner balance band.

    An admin key held by a customer deep in arrears is access tied to
    a failing account. Keys by owner balance band, settled apart, puts
    that exposure in one row.
    """
    keybal_source = conn.execute(
        "SELECT CASE WHEN kbc.balance_cents <= 0 THEN 'settled' WHEN kbc.balance_cents <"
        " 1000 THEN 'under_10' WHEN kbc.balance_cents < 10000 THEN '10_to_99' ELSE"
        " '100_plus' END AS balance_band,"
        " COUNT(DISTINCT kbc.id) AS customers,"
        " COUNT(kba.id) AS keys,"
        " COALESCE(SUM(kba.status = 'active'), 0) AS active_keys,"
        " COALESCE(SUM(kba.status = 'revoked'), 0) AS revoked_keys,"
        " COALESCE(SUM(kba.scopes LIKE '%admin%'), 0) AS admin_keys,"
        " COALESCE(SUM(kba.scopes LIKE '%write%'), 0) AS write_keys,"
        " COALESCE(SUM(kba.expires_at IS NOT NULL), 0) AS expiring_keys,"
        " COALESCE(SUM(kba.last_used_at IS NULL), 0) AS never_used"
        " FROM customers kbc LEFT JOIN api_keys kba ON kba.customer_id = kbc.id"
        " GROUP BY balance_band ORDER BY customers DESC, balance_band").fetchall()
    keybal_rows = band_rows(keybal_source, key="balance_band",
                            labels=("settled", "under_10", "10_to_99", "100_plus"),
                            ints=("customers", "keys", "active_keys", "revoked_keys",
                                "admin_keys", "write_keys", "expiring_keys", "never_used"))
    for keybal_entry in keybal_rows:
        keybal_entry["keys_per_customer_milli"] = average_milli_or_zero(
            as_int(keybal_entry, "keys"), as_int(keybal_entry, "customers"))
        keybal_entry["admin_permille"] = permille_of(
            as_int(keybal_entry, "admin_keys"), as_int(keybal_entry, "keys"))
        keybal_entry["never_used_permille"] = permille_of(
            as_int(keybal_entry, "never_used"), as_int(keybal_entry, "keys"))
    return {
        "bands": keybal_rows,
        **totals_of(keybal_rows, ("customers", "keys", "admin_keys", "never_used")),
    }


def vehicle_customer_credit_band(conn: sqlite3.Connection) -> Record:
    """Vehicles by owner credit limit band.

    Fleet size and credit limit should grow together; vehicles held
    against zero credit are unsecured exposure. Vehicles by owner
    credit band, customers with none included, shows the mismatch.
    """
    vehcred_source = conn.execute(
        "SELECT CASE WHEN vcc2.credit_limit_cents <= 0 THEN 'zero' WHEN"
        " vcc2.credit_limit_cents < 5000 THEN 'under_50' WHEN vcc2.credit_limit_cents <"
        " 20000 THEN '50_to_199' ELSE '200_plus' END AS credit_band,"
        " COUNT(DISTINCT vcc2.id) AS customers,"
        " COUNT(vcv2.id) AS vehicles,"
        " COUNT(DISTINCT CASE WHEN vcv2.id IS NOT NULL THEN vcc2.id END) AS"
        " customers_with_vehicles,"
        " COALESCE(SUM(vcv2.battery_capacity_kwh), 0) AS battery_kwh_total,"
        " COALESCE(SUM(vcv2.max_charge_kw), 0) AS max_charge_kw_total,"
        " COUNT(DISTINCT vcv2.make) AS makes,"
        " COUNT(DISTINCT vcv2.connector_standard) AS standards"
        " FROM customers vcc2 LEFT JOIN vehicles vcv2 ON vcv2.customer_id = vcc2.id"
        " GROUP BY credit_band ORDER BY customers DESC, credit_band").fetchall()
    vehcred_rows = band_rows(vehcred_source, key="credit_band",
                             labels=("zero", "under_50", "50_to_199", "200_plus"),
                             ints=("customers", "vehicles", "customers_with_vehicles",
                                 "battery_kwh_total", "max_charge_kw_total", "makes",
                                 "standards"))
    for vehcred_entry in vehcred_rows:
        vehcred_entry["vehicles_per_customer_milli"] = average_milli_or_zero(
            as_int(vehcred_entry, "vehicles"), as_int(vehcred_entry, "customers"))
        vehcred_entry["average_battery_milli_kwh"] = average_milli_or_zero(
            as_int(vehcred_entry, "battery_kwh_total"), as_int(vehcred_entry, "vehicles"))
        vehcred_entry["owner_permille"] = permille_of(
            as_int(vehcred_entry, "customers_with_vehicles"), as_int(vehcred_entry, "customers"))
    return {
        "bands": vehcred_rows,
        **totals_of(vehcred_rows, ("customers", "vehicles", "battery_kwh_total")),
    }
