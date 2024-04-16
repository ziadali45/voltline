"""Cross-people reports: customer and vehicle attributes against activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CREDIT_BANDS,
    band_report,
    label_report,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def vehicle_model_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle model in a period.

    Make-level charging hides one model that charges slowly or idles
    long. Sessions by model, with no-vehicle sessions apart, shows
    which cars actually use the network and how much energy each takes
    per visit.
    """
    return label_report(conn, "SELECT CASE WHEN vms.vehicle_id IS NULL THEN 'no_vehicle' ELSE "
        "COALESCE(vmv.model, 'unknown_model') END AS model, COUNT(*) AS sessions, "
        "COALESCE(SUM(vms.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(vms.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(vms.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(vms.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "vms.customer_id) AS customers, COUNT(DISTINCT vms.vehicle_id) AS vehicles FROM "
        "sessions vms LEFT JOIN vehicles vmv ON vmv.id = vms.vehicle_id WHERE vms.status = "
        "'completed' AND vms.ended_at >= ? AND vms.ended_at < ? GROUP BY model ORDER BY "
        "sessions DESC, model",
        period_bounds(start, end), rows_key="models", strs=("model", ), totals=("sessions",
        "energy_mwh", "amount_cents"), period=(start, end), ints=("sessions", "energy_mwh",
        "amount_cents", "tax_cents", "idle_minutes", "customers", "vehicles"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")))


def customer_email_domain_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer email domain.

    A mail provider quietly filtering one domain looks like a template
    problem until delivery is split by recipient domain. This groups
    notifications by the customer's email domain; addresses themselves
    never leave the row.
    """
    return label_report(conn, "SELECT CASE WHEN instr(edc.email, '@') > 0 THEN "
        "substr(edc.email, instr(edc.email, '@') + 1) ELSE 'no_domain' END AS email_domain, "
        "COUNT(*) AS notifications, COALESCE(SUM(edn.status = 'sent'), 0) AS sent, "
        "COALESCE(SUM(edn.status = 'failed'), 0) AS failed, COALESCE(SUM(edn.status = "
        "'queued'), 0) AS queued, COUNT(DISTINCT edn.customer_id) AS customers, "
        "COUNT(DISTINCT edn.channel) AS channels, COUNT(DISTINCT edn.template) AS templates "
        "FROM notifications edn JOIN customers edc ON edc.id = edn.customer_id GROUP BY "
        "email_domain ORDER BY notifications DESC, email_domain",
        rows_key="domains", strs=("email_domain", ), totals=("notifications", "sent", "failed",
        "queued"), ints=("notifications", "sent", "failed", "queued", "customers", "channels",
        "templates"), derived=(("sent_permille", "permille", "sent", "notifications"),
        ("failure_permille", "permille", "failed", "notifications"),
        ("notifications_per_customer_milli", "avg_milli", "notifications", "customers")))


def api_key_expiry_band_customers(conn: sqlite3.Connection, today: date) -> Record:
    """Api keys by expiry band as of a date as of a date.

    Keys expiring inside a quarter break integrations on a schedule
    nobody chose. Banding keys by time to expiry from a stated date,
    with suspended owners counted, turns that into a renewal list
    instead of an outage.
    """
    return band_report(conn, "SELECT CASE WHEN kea.expires_at IS NULL THEN 'no_expiry' WHEN "
        "substr(kea.expires_at, 1, 10) < ? THEN 'expired_by_date' WHEN "
        "substr(kea.expires_at, 1, 10) < date(?, '+90 days') THEN 'within_90_days' ELSE "
        "'later' END AS expiry_band, COUNT(*) AS keys, COALESCE(SUM(kea.status = 'active'), "
        "0) AS active, COALESCE(SUM(kea.status = 'revoked'), 0) AS revoked, "
        "COALESCE(SUM(kea.status = 'expired'), 0) AS expired_status, COUNT(DISTINCT "
        "kea.customer_id) AS customers, COUNT(DISTINCT CASE WHEN kec.status = 'suspended' "
        "THEN kec.id END) AS suspended_customers, COALESCE(SUM(kea.scopes LIKE '%admin%'), "
        "0) AS admin_keys, COALESCE(SUM(kea.last_used_at IS NULL), 0) AS never_used FROM "
        "api_keys kea LEFT JOIN customers kec ON kec.id = kea.customer_id GROUP BY "
        "expiry_band ORDER BY keys DESC, expiry_band",
        (2 * (today.isoformat(),)), rows_key="bands", key="expiry_band",
        labels=("expired_by_date", "within_90_days", "later", "no_expiry"), totals=("keys",
        "active", "revoked", "admin_keys"), today=today, ints=("keys", "active", "revoked",
        "expired_status", "customers", "suspended_customers", "admin_keys", "never_used"),
        derived=(("active_permille", "permille", "active", "keys"),
        ("never_used_permille", "permille", "never_used", "keys"),
        ("keys_per_customer_milli", "avg_milli", "keys", "customers")))


def vehicle_charge_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle charge rate band in a period.

    A slow-charging car on a rapid plug earns like a rapid car only
    until the bay time is counted. Sessions by the vehicle's own
    charge-rate band shows how much rapid capacity is spent on cars
    that cannot use it.
    """
    return band_report(conn, "SELECT CASE WHEN vcs.vehicle_id IS NULL THEN 'no_vehicle' WHEN "
        "vcv.max_charge_kw < 50 THEN 'under_50kw' WHEN vcv.max_charge_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS charge_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(vcs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(vcs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(vcs.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(vcs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT vcs.vehicle_id) "
        "AS vehicles, COUNT(DISTINCT vcs.customer_id) AS customers FROM sessions vcs LEFT "
        "JOIN vehicles vcv ON vcv.id = vcs.vehicle_id WHERE vcs.status = 'completed' AND "
        "vcs.ended_at >= ? AND vcs.ended_at < ? GROUP BY charge_band ORDER BY sessions "
        "DESC, charge_band",
        period_bounds(start, end), rows_key="bands", key="charge_band", labels=("no_vehicle",
        "under_50kw", "50_to_149kw", "150_plus_kw"), totals=("sessions", "energy_mwh",
        "amount_cents"), period=(start, end), ints=("sessions", "energy_mwh", "amount_cents",
        "tax_cents", "idle_minutes", "vehicles", "customers"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")))


def customer_joined_weekday_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions by weekday the customer joined in a period.

    Join weekday is a cheap cohort marker: weekend joiners are often
    leisure drivers, weekday joiners fleet onboarding. Sessions per
    customer by join weekday, unknown join dates apart, tests that
    guess with data already held.
    """
    return band_report(conn, "SELECT CASE WHEN jwc.joined_on IS NULL THEN 'unknown' ELSE "
        "CASE strftime('%w', jwc.joined_on) WHEN '1' THEN 'monday' WHEN '2' THEN 'tuesday' "
        "WHEN '3' THEN 'wednesday' WHEN '4' THEN 'thursday' WHEN '5' THEN 'friday' WHEN '6' "
        "THEN 'saturday' ELSE 'sunday' END END AS joined_weekday, COUNT(DISTINCT jwc.id) AS "
        "customers, COUNT(jws.id) AS sessions, COALESCE(SUM(jws.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(jws.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(jws.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "jws.connector_id) AS connectors, COUNT(DISTINCT jws.tariff_id) AS tariffs FROM "
        "customers jwc LEFT JOIN sessions jws ON jws.customer_id = jwc.id AND jws.status = "
        "'completed' AND jws.ended_at >= ? AND jws.ended_at < ? GROUP BY joined_weekday "
        "ORDER BY customers DESC, joined_weekday",
        period_bounds(start, end), rows_key="weekdays", key="joined_weekday", labels=("unknown",
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
        totals=("customers", "sessions", "energy_mwh", "amount_cents"), period=(start, end),
        ints=("customers", "sessions", "energy_mwh", "amount_cents", "idle_minutes",
        "connectors", "tariffs"),
        derived=(("sessions_per_customer_milli", "avg_milli", "sessions", "customers"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions"),
        ("energy_per_customer_milli_mwh", "avg_milli", "energy_mwh", "customers")))


def customer_credit_band_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer credit limit band.

    Dunning effort should follow exposure, and credit limit is the
    exposure already agreed. Notifications by credit band shows
    whether high-limit accounts hear from billing before their balance
    becomes the problem.
    """
    return band_report(conn, "SELECT CASE WHEN cnc.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "cnc.credit_limit_cents < 5000 THEN 'under_50' WHEN cnc.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT cnc.id) AS "
        "customers, COUNT(cnn.id) AS notifications, COALESCE(SUM(cnn.status = 'sent'), 0) "
        "AS sent, COALESCE(SUM(cnn.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(cnn.status = 'queued'), 0) AS queued, COUNT(DISTINCT cnn.channel) AS "
        "channels, COUNT(DISTINCT cnn.template) AS templates FROM customers cnc LEFT JOIN "
        "notifications cnn ON cnn.customer_id = cnc.id GROUP BY credit_band ORDER BY "
        "customers DESC, credit_band",
        rows_key="bands", key="credit_band", labels=CREDIT_BANDS, totals=("customers",
        "notifications", "sent", "failed"), ints=("customers", "notifications", "sent",
        "failed", "queued", "channels", "templates"),
        derived=(("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ("sent_permille", "permille", "sent", "notifications"),
        ("failure_permille", "permille", "failed", "notifications")))
