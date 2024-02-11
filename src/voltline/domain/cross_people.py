"""Cross-people reports: customer and vehicle attributes against activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, label_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def vehicle_model_sessions(conn: sqlite3.Connection, modss_start: date, modss_end: date) -> Record:
    """Completed sessions by vehicle model in a period.

    Make-level charging hides one model that charges slowly or idles
    long. Sessions by model, with no-vehicle sessions apart, shows
    which cars actually use the network and how much energy each takes
    per visit.
    """
    modss_bounds = period_bounds(modss_start, modss_end)
    modss_source = conn.execute(
        "SELECT CASE WHEN vms.vehicle_id IS NULL THEN 'no_vehicle' ELSE COALESCE(vmv.model,"
        " 'unknown_model') END AS model,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(vms.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(vms.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(vms.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(vms.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT vms.customer_id) AS customers,"
        " COUNT(DISTINCT vms.vehicle_id) AS vehicles"
        " FROM sessions vms LEFT JOIN vehicles vmv ON vmv.id = vms.vehicle_id"
        " WHERE vms.status = 'completed' AND vms.ended_at >= ? AND vms.ended_at < ?"
        " GROUP BY model ORDER BY sessions DESC, model", modss_bounds).fetchall()
    modss_total = sum(int(r["sessions"]) for r in modss_source)
    modss_rows = label_rows(modss_source,
                            ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                "idle_minutes", "customers", "vehicles"), strs=("model",))
    for modss_entry in modss_rows:
        modss_entry["session_share_permille"] = permille_of(
            as_int(modss_entry, "sessions"), modss_total)
        modss_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(modss_entry, "energy_mwh"), as_int(modss_entry, "sessions"))
        modss_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(modss_entry, "amount_cents"), as_int(modss_entry, "sessions"))
    return {
        "period": period_pair(modss_start, modss_end), "models": modss_rows,
        "sessions": sum(as_int(r, "sessions") for r in modss_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in modss_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in modss_rows),
    }


def customer_email_domain_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer email domain.

    A mail provider quietly filtering one domain looks like a template
    problem until delivery is split by recipient domain. This groups
    notifications by the customer's email domain; addresses themselves
    never leave the row.
    """
    edom_source = conn.execute(
        "SELECT CASE WHEN instr(edc.email, '@') > 0 THEN substr(edc.email, instr(edc.email,"
        " '@') + 1) ELSE 'no_domain' END AS email_domain,"
        " COUNT(*) AS notifications,"
        " COALESCE(SUM(edn.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(edn.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(edn.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT edn.customer_id) AS customers,"
        " COUNT(DISTINCT edn.channel) AS channels,"
        " COUNT(DISTINCT edn.template) AS templates"
        " FROM notifications edn JOIN customers edc ON edc.id = edn.customer_id"
        " GROUP BY email_domain ORDER BY notifications DESC, email_domain").fetchall()
    edom_rows = label_rows(edom_source,
                           ints=("notifications", "sent", "failed", "queued", "customers",
                               "channels", "templates"), strs=("email_domain",))
    for edom_entry in edom_rows:
        edom_entry["sent_permille"] = permille_of(
            as_int(edom_entry, "sent"), as_int(edom_entry, "notifications"))
        edom_entry["failure_permille"] = permille_of(
            as_int(edom_entry, "failed"), as_int(edom_entry, "notifications"))
        edom_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(edom_entry, "notifications"), as_int(edom_entry, "customers"))
    return {
        "domains": edom_rows,
        "notifications": sum(as_int(r, "notifications") for r in edom_rows),
        "sent": sum(as_int(r, "sent") for r in edom_rows),
        "failed": sum(as_int(r, "failed") for r in edom_rows),
        "queued": sum(as_int(r, "queued") for r in edom_rows),
    }


def api_key_expiry_band_customers(conn: sqlite3.Connection, today: date) -> Record:
    """Api keys by expiry band as of a date as of a date.

    Keys expiring inside a quarter break integrations on a schedule
    nobody chose. Banding keys by time to expiry from a stated date,
    with suspended owners counted, turns that into a renewal list
    instead of an outage.
    """
    keyexp_source = conn.execute(
        "SELECT CASE WHEN kea.expires_at IS NULL THEN 'no_expiry' WHEN"
        " substr(kea.expires_at, 1, 10) < ? THEN 'expired_by_date' WHEN"
        " substr(kea.expires_at, 1, 10) < date(?, '+90 days') THEN 'within_90_days' ELSE"
        " 'later' END AS expiry_band,"
        " COUNT(*) AS keys,"
        " COALESCE(SUM(kea.status = 'active'), 0) AS active,"
        " COALESCE(SUM(kea.status = 'revoked'), 0) AS revoked,"
        " COALESCE(SUM(kea.status = 'expired'), 0) AS expired_status,"
        " COUNT(DISTINCT kea.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN kec.status = 'suspended' THEN kec.id END) AS"
        " suspended_customers,"
        " COALESCE(SUM(kea.scopes LIKE '%admin%'), 0) AS admin_keys,"
        " COALESCE(SUM(kea.last_used_at IS NULL), 0) AS never_used"
        " FROM api_keys kea LEFT JOIN customers kec ON kec.id = kea.customer_id"
        " GROUP BY expiry_band ORDER BY keys DESC, expiry_band",
        (today.isoformat(), today.isoformat())).fetchall()
    keyexp_rows = band_rows(keyexp_source, key="expiry_band",
                            labels=("expired_by_date", "within_90_days", "later", "no_expiry"),
                            ints=("keys", "active", "revoked", "expired_status", "customers",
                                "suspended_customers", "admin_keys", "never_used"))
    for keyexp_entry in keyexp_rows:
        keyexp_entry["active_permille"] = permille_of(
            as_int(keyexp_entry, "active"), as_int(keyexp_entry, "keys"))
        keyexp_entry["never_used_permille"] = permille_of(
            as_int(keyexp_entry, "never_used"), as_int(keyexp_entry, "keys"))
        keyexp_entry["keys_per_customer_milli"] = average_milli_or_zero(
            as_int(keyexp_entry, "keys"), as_int(keyexp_entry, "customers"))
    return {
        "today": today.isoformat(), "bands": keyexp_rows,
        "keys": sum(as_int(r, "keys") for r in keyexp_rows),
        "active": sum(as_int(r, "active") for r in keyexp_rows),
        "revoked": sum(as_int(r, "revoked") for r in keyexp_rows),
        "admin_keys": sum(as_int(r, "admin_keys") for r in keyexp_rows),
    }


def vehicle_charge_band_sessions(conn: sqlite3.Connection,
                                 vehchg_start: date, vehchg_end: date) -> Record:
    """Completed sessions by vehicle charge rate band in a period.

    A slow-charging car on a rapid plug earns like a rapid car only
    until the bay time is counted. Sessions by the vehicle's own
    charge-rate band shows how much rapid capacity is spent on cars
    that cannot use it.
    """
    vehchg_bounds = period_bounds(vehchg_start, vehchg_end)
    vehchg_source = conn.execute(
        "SELECT CASE WHEN vcs.vehicle_id IS NULL THEN 'no_vehicle' WHEN vcv.max_charge_kw <"
        " 50 THEN 'under_50kw' WHEN vcv.max_charge_kw < 150 THEN '50_to_149kw' ELSE"
        " '150_plus_kw' END AS charge_band,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(vcs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(vcs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(vcs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(vcs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT vcs.vehicle_id) AS vehicles,"
        " COUNT(DISTINCT vcs.customer_id) AS customers"
        " FROM sessions vcs LEFT JOIN vehicles vcv ON vcv.id = vcs.vehicle_id"
        " WHERE vcs.status = 'completed' AND vcs.ended_at >= ? AND vcs.ended_at < ?"
        " GROUP BY charge_band ORDER BY sessions DESC, charge_band", vehchg_bounds).fetchall()
    vehchg_total = sum(int(r["sessions"]) for r in vehchg_source)
    vehchg_rows = band_rows(vehchg_source, key="charge_band",
                            labels=("no_vehicle", "under_50kw", "50_to_149kw", "150_plus_kw"),
                            ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                "idle_minutes", "vehicles", "customers"))
    for vehchg_entry in vehchg_rows:
        vehchg_entry["session_share_permille"] = permille_of(
            as_int(vehchg_entry, "sessions"), vehchg_total)
        vehchg_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(vehchg_entry, "energy_mwh"), as_int(vehchg_entry, "sessions"))
        vehchg_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(vehchg_entry, "amount_cents"), as_int(vehchg_entry, "sessions"))
    return {
        "period": period_pair(vehchg_start, vehchg_end), "bands": vehchg_rows,
        "sessions": sum(as_int(r, "sessions") for r in vehchg_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in vehchg_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in vehchg_rows),
    }


def customer_joined_weekday_sessions(conn: sqlite3.Connection,
                                     joinwd_start: date, joinwd_end: date) -> Record:
    """Sessions by weekday the customer joined in a period.

    Join weekday is a cheap cohort marker: weekend joiners are often
    leisure drivers, weekday joiners fleet onboarding. Sessions per
    customer by join weekday, unknown join dates apart, tests that
    guess with data already held.
    """
    joinwd_bounds = period_bounds(joinwd_start, joinwd_end)
    joinwd_source = conn.execute(
        "SELECT CASE WHEN jwc.joined_on IS NULL THEN 'unknown' ELSE CASE strftime('%w',"
        " jwc.joined_on) WHEN '1' THEN 'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN"
        " 'wednesday' WHEN '4' THEN 'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN"
        " 'saturday' ELSE 'sunday' END END AS joined_weekday,"
        " COUNT(DISTINCT jwc.id) AS customers,"
        " COUNT(jws.id) AS sessions,"
        " COALESCE(SUM(jws.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(jws.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(jws.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT jws.connector_id) AS connectors,"
        " COUNT(DISTINCT jws.tariff_id) AS tariffs"
        " FROM customers jwc LEFT JOIN sessions jws ON jws.customer_id = jwc.id AND"
        " jws.status = 'completed' AND jws.ended_at >= ? AND jws.ended_at < ?"
        " GROUP BY joined_weekday ORDER BY customers DESC, joined_weekday",
        joinwd_bounds).fetchall()
    joinwd_rows = band_rows(joinwd_source, key="joined_weekday",
                            labels=("unknown", "monday", "tuesday", "wednesday", "thursday",
                                "friday", "saturday", "sunday"),
                            ints=("customers", "sessions", "energy_mwh", "amount_cents",
                                "idle_minutes", "connectors", "tariffs"))
    for joinwd_entry in joinwd_rows:
        joinwd_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(joinwd_entry, "sessions"), as_int(joinwd_entry, "customers"))
        joinwd_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(joinwd_entry, "amount_cents"), as_int(joinwd_entry, "sessions"))
        joinwd_entry["energy_per_customer_milli_mwh"] = average_milli_or_zero(
            as_int(joinwd_entry, "energy_mwh"), as_int(joinwd_entry, "customers"))
    return {
        "period": period_pair(joinwd_start, joinwd_end), "weekdays": joinwd_rows,
        "customers": sum(as_int(r, "customers") for r in joinwd_rows),
        "sessions": sum(as_int(r, "sessions") for r in joinwd_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in joinwd_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in joinwd_rows),
    }


def customer_credit_band_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer credit limit band.

    Dunning effort should follow exposure, and credit limit is the
    exposure already agreed. Notifications by credit band shows
    whether high-limit accounts hear from billing before their balance
    becomes the problem.
    """
    crednot_source = conn.execute(
        "SELECT CASE WHEN cnc.credit_limit_cents <= 0 THEN 'zero' WHEN"
        " cnc.credit_limit_cents < 5000 THEN 'under_50' WHEN cnc.credit_limit_cents < 20000"
        " THEN '50_to_199' ELSE '200_plus' END AS credit_band,"
        " COUNT(DISTINCT cnc.id) AS customers,"
        " COUNT(cnn.id) AS notifications,"
        " COALESCE(SUM(cnn.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(cnn.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(cnn.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT cnn.channel) AS channels,"
        " COUNT(DISTINCT cnn.template) AS templates"
        " FROM customers cnc LEFT JOIN notifications cnn ON cnn.customer_id = cnc.id"
        " GROUP BY credit_band ORDER BY customers DESC, credit_band").fetchall()
    crednot_rows = band_rows(crednot_source, key="credit_band",
                             labels=("zero", "under_50", "50_to_199", "200_plus"),
                             ints=("customers", "notifications", "sent", "failed", "queued",
                                 "channels", "templates"))
    for crednot_entry in crednot_rows:
        crednot_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(crednot_entry, "notifications"), as_int(crednot_entry, "customers"))
        crednot_entry["sent_permille"] = permille_of(
            as_int(crednot_entry, "sent"), as_int(crednot_entry, "notifications"))
        crednot_entry["failure_permille"] = permille_of(
            as_int(crednot_entry, "failed"), as_int(crednot_entry, "notifications"))
    return {
        "bands": crednot_rows,
        "customers": sum(as_int(r, "customers") for r in crednot_rows),
        "notifications": sum(as_int(r, "notifications") for r in crednot_rows),
        "sent": sum(as_int(r, "sent") for r in crednot_rows),
        "failed": sum(as_int(r, "failed") for r in crednot_rows),
    }
