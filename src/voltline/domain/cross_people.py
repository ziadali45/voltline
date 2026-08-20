"""Cross-people reports: customer and vehicle attributes against activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CREDIT_BANDS,
    NO_SHOW_RATE,
    NOTIFICATION_FAILURE_RATE,
    NOTIFICATION_SENT_RATE,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    SESSIONS_PER_CUSTOMER,
    band_report,
    label_report,
    period_bands,
    period_labels,
)
from voltline.store import Record


def vehicle_model_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle model in a period.

    Make-level charging hides one model that charges slowly or idles
    long. Sessions by model, with no-vehicle sessions apart, shows
    which cars actually use the network and how much energy each takes
    per visit.
    """
    return period_labels(
        conn,
        "SELECT CASE WHEN vms.vehicle_id IS NULL THEN 'no_vehicle' ELSE "
        "COALESCE(vmv.model, 'unknown_model') END AS model, COUNT(*) AS sessions, "
        "COALESCE(SUM(vms.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(vms.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(vms.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(vms.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "vms.customer_id) AS customers, COUNT(DISTINCT vms.vehicle_id) AS vehicles FROM "
        "sessions vms LEFT JOIN vehicles vmv ON vmv.id = vms.vehicle_id WHERE vms.status = "
        "'completed' AND vms.ended_at >= ? AND vms.ended_at < ? GROUP BY model ORDER BY "
        "sessions DESC, model",
        start,
        end,
        rows_key="models",
        strs=("model",),
        totals=("sessions", "energy_mwh", "amount_cents"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "customers",
            "vehicles",
        ),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE, SESSION_AMOUNT_AVERAGE),
    )


def customer_email_domain_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer email domain.

    A mail provider quietly filtering one domain looks like a template
    problem until delivery is split by recipient domain. This groups
    notifications by the customer's email domain; addresses themselves
    never leave the row.
    """
    return label_report(
        conn,
        "SELECT CASE WHEN instr(edc.email, '@') > 0 THEN "
        "substr(edc.email, instr(edc.email, '@') + 1) ELSE 'no_domain' END AS email_domain, "
        "COUNT(*) AS notifications, COALESCE(SUM(edn.status = 'sent'), 0) AS sent, "
        "COALESCE(SUM(edn.status = 'failed'), 0) AS failed, COALESCE(SUM(edn.status = "
        "'queued'), 0) AS queued, COUNT(DISTINCT edn.customer_id) AS customers, "
        "COUNT(DISTINCT edn.channel) AS channels, COUNT(DISTINCT edn.template) AS templates "
        "FROM notifications edn JOIN customers edc ON edc.id = edn.customer_id GROUP BY "
        "email_domain ORDER BY notifications DESC, email_domain",
        rows_key="domains",
        strs=("email_domain",),
        totals=("notifications", "sent", "failed", "queued"),
        ints=("notifications", "sent", "failed", "queued", "customers", "channels", "templates"),
        derived=(
            NOTIFICATION_SENT_RATE,
            NOTIFICATION_FAILURE_RATE,
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ),
    )


def api_key_expiry_band_customers(conn: sqlite3.Connection, today: date) -> Record:
    """Api keys by expiry band as of a date as of a date.

    Keys expiring inside a quarter break integrations on a schedule
    nobody chose. Banding keys by time to expiry from a stated date,
    with suspended owners counted, turns that into a renewal list
    instead of an outage.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN kea.expires_at IS NULL THEN 'no_expiry' WHEN "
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
        (2 * (today.isoformat(),)),
        rows_key="bands",
        key="expiry_band",
        labels=("expired_by_date", "within_90_days", "later", "no_expiry"),
        totals=("keys", "active", "revoked", "admin_keys"),
        today=today,
        ints=(
            "keys",
            "active",
            "revoked",
            "expired_status",
            "customers",
            "suspended_customers",
            "admin_keys",
            "never_used",
        ),
        derived=(
            ("active_permille", "permille", "active", "keys"),
            ("never_used_permille", "permille", "never_used", "keys"),
            ("keys_per_customer_milli", "avg_milli", "keys", "customers"),
        ),
    )


def vehicle_charge_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle charge rate band in a period.

    A slow-charging car on a rapid plug earns like a rapid car only
    until the bay time is counted. Sessions by the vehicle's own
    charge-rate band shows how much rapid capacity is spent on cars
    that cannot use it.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN vcs.vehicle_id IS NULL THEN 'no_vehicle' WHEN "
        "vcv.max_charge_kw < 50 THEN 'under_50kw' WHEN vcv.max_charge_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS charge_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(vcs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(vcs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(vcs.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(vcs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT vcs.vehicle_id) "
        "AS vehicles, COUNT(DISTINCT vcs.customer_id) AS customers FROM sessions vcs LEFT "
        "JOIN vehicles vcv ON vcv.id = vcs.vehicle_id WHERE vcs.status = 'completed' AND "
        "vcs.ended_at >= ? AND vcs.ended_at < ? GROUP BY charge_band ORDER BY sessions "
        "DESC, charge_band",
        start,
        end,
        rows_key="bands",
        key="charge_band",
        labels=("no_vehicle", "under_50kw", "50_to_149kw", "150_plus_kw"),
        totals=("sessions", "energy_mwh", "amount_cents"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "vehicles",
            "customers",
        ),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE, SESSION_AMOUNT_AVERAGE),
    )


def customer_joined_weekday_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions by weekday the customer joined in a period.

    Join weekday is a cheap cohort marker: weekend joiners are often
    leisure drivers, weekday joiners fleet onboarding. Sessions per
    customer by join weekday, unknown join dates apart, tests that
    guess with data already held.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN jwc.joined_on IS NULL THEN 'unknown' ELSE "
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
        start,
        end,
        rows_key="weekdays",
        key="joined_weekday",
        labels=(
            "unknown",
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
        ),
        totals=("customers", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "customers",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "connectors",
            "tariffs",
        ),
        derived=(
            SESSIONS_PER_CUSTOMER,
            SESSION_AMOUNT_AVERAGE,
            ("energy_per_customer_milli_mwh", "avg_milli", "energy_mwh", "customers"),
        ),
    )


def customer_credit_band_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer credit limit band.

    Dunning effort should follow exposure, and credit limit is the
    exposure already agreed. Notifications by credit band shows
    whether high-limit accounts hear from billing before their balance
    becomes the problem.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN cnc.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "cnc.credit_limit_cents < 5000 THEN 'under_50' WHEN cnc.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT cnc.id) AS "
        "customers, COUNT(cnn.id) AS notifications, COALESCE(SUM(cnn.status = 'sent'), 0) "
        "AS sent, COALESCE(SUM(cnn.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(cnn.status = 'queued'), 0) AS queued, COUNT(DISTINCT cnn.channel) AS "
        "channels, COUNT(DISTINCT cnn.template) AS templates FROM customers cnc LEFT JOIN "
        "notifications cnn ON cnn.customer_id = cnc.id GROUP BY credit_band ORDER BY "
        "customers DESC, credit_band",
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        totals=("customers", "notifications", "sent", "failed"),
        ints=("customers", "notifications", "sent", "failed", "queued", "channels", "templates"),
        derived=(
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
            NOTIFICATION_SENT_RATE,
            NOTIFICATION_FAILURE_RATE,
        ),
    )


def customer_active_api_key_privilege_sessions(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Period sessions by the widest active API key a customer holds.

    Integration access is usually counted as keys, not as charging.
    Classifying each customer once by their widest *active* key --
    revoked keys confer nothing -- and joining period sessions shows
    whether API holders actually charge more, or merely hold access.
    Customers with no session in the period stay in their band.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN EXISTS (SELECT 1 FROM api_keys akp "
        "WHERE akp.customer_id = akc.id AND akp.status = 'active' AND akp.scopes LIKE "
        "'%admin%') THEN 'admin' WHEN EXISTS (SELECT 1 FROM api_keys akp WHERE "
        "akp.customer_id = akc.id AND akp.status = 'active' AND akp.scopes LIKE "
        "'%write%') THEN 'write' WHEN EXISTS (SELECT 1 FROM api_keys akp WHERE "
        "akp.customer_id = akc.id AND akp.status = 'active') THEN 'read_only' ELSE "
        "'no_active_key' END AS key_privilege, COUNT(DISTINCT akc.id) AS customers, "
        "COUNT(DISTINCT aks.customer_id) AS active_customers, COUNT(aks.id) AS sessions, "
        "COALESCE(SUM(aks.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(aks.amount_cents), "
        "0) AS amount_cents, COALESCE(SUM(aks.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT aks.vehicle_id) AS vehicles, COUNT(DISTINCT aks.connector_id) AS "
        "connectors, COUNT(DISTINCT aks.tariff_id) AS tariffs FROM customers akc LEFT "
        "JOIN sessions aks ON aks.customer_id = akc.id AND aks.status = 'completed' AND "
        "aks.ended_at >= ? AND aks.ended_at < ? GROUP BY key_privilege ORDER BY customers "
        "DESC, key_privilege",
        start,
        end,
        rows_key="bands",
        key="key_privilege",
        labels=("no_active_key", "read_only", "write", "admin"),
        totals=("customers", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "customers",
            "active_customers",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "vehicles",
            "connectors",
            "tariffs",
        ),
        derived=(
            SESSIONS_PER_CUSTOMER,
            SESSION_AMOUNT_AVERAGE,
            ("active_customer_permille", "permille", "active_customers", "customers"),
            ("energy_per_customer_milli_mwh", "avg_milli", "energy_mwh", "customers"),
        ),
    )


def customer_email_domain_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by customer email domain in a period.

    One employer's drivers can quietly become a third of demand, and
    a fleet domain's idle time is a contract conversation, not a
    driver one. Sessions by recipient domain -- addresses themselves
    never leave the row, guest sessions apart -- sizes that.
    """
    return period_labels(
        conn,
        "SELECT CASE WHEN eds.customer_id IS NULL THEN "
        "'no_customer' WHEN instr(edc.email, '@') > 0 THEN substr(edc.email, "
        "instr(edc.email, '@') + 1) ELSE 'no_domain' END AS email_domain, COUNT(*) AS "
        "sessions, COALESCE(SUM(eds.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(eds.amount_cents), 0) AS amount_cents, COALESCE(SUM(eds.tax_cents), "
        "0) AS tax_cents, COALESCE(SUM(eds.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT eds.customer_id) AS customers, COUNT(DISTINCT eds.vehicle_id) AS "
        "vehicles, COUNT(DISTINCT eds.connector_id) AS connectors, COUNT(DISTINCT "
        "eds.tariff_id) AS tariffs FROM sessions eds LEFT JOIN customers edc ON edc.id = "
        "eds.customer_id WHERE eds.status = 'completed' AND eds.ended_at >= ? AND "
        "eds.ended_at < ? GROUP BY email_domain ORDER BY sessions DESC, email_domain",
        start,
        end,
        rows_key="domains",
        strs=("email_domain",),
        totals=("sessions", "energy_mwh", "amount_cents"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "customers",
            "vehicles",
            "connectors",
            "tariffs",
        ),
        derived=(
            SESSION_SHARE,
            SESSION_ENERGY_AVERAGE,
            SESSION_AMOUNT_AVERAGE,
            ("idle_minutes_per_session_milli", "avg_milli", "idle_minutes", "sessions"),
        ),
    )


def api_key_last_used_band_customers(conn: sqlite3.Connection, today: date) -> Record:
    """API keys by last-used recency as of a date.

    A key unused for a quarter is either a forgotten credential or a
    broken integration, and both want a different email. Recency
    bands from a stated date, never-used and future-dated apart,
    with suspended owners counted, separates the two.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN luk.last_used_at IS NULL THEN 'never_used' "
        "WHEN substr(luk.last_used_at, 1, 10) > ? THEN 'future_dated' WHEN "
        "substr(luk.last_used_at, 1, 10) < date(?, '-90 days') THEN 'stale_90_plus' ELSE "
        "'used_within_90' END AS last_used_band, COUNT(*) AS keys, "
        "COALESCE(SUM(luk.status = 'active'), 0) AS active, COALESCE(SUM(luk.status = "
        "'revoked'), 0) AS revoked, COALESCE(SUM(luk.status = 'expired'), 0) AS "
        "expired_status, COUNT(DISTINCT luk.customer_id) AS customers, COUNT(DISTINCT "
        "CASE WHEN luc.status = 'suspended' THEN luc.id END) AS suspended_customers, "
        "COALESCE(SUM(luk.scopes LIKE '%admin%'), 0) AS admin_keys, "
        "COALESCE(SUM(luk.expires_at IS NULL), 0) AS no_expiry_keys, "
        "COALESCE(SUM(luk.customer_id IS NULL), 0) AS ownerless_keys FROM api_keys luk "
        "LEFT JOIN customers luc ON luc.id = luk.customer_id GROUP BY last_used_band "
        "ORDER BY keys DESC, last_used_band",
        (2 * (today.isoformat(),)),
        rows_key="bands",
        key="last_used_band",
        labels=("never_used", "stale_90_plus", "used_within_90", "future_dated"),
        totals=("keys", "active", "admin_keys"),
        today=today,
        ints=(
            "keys",
            "active",
            "revoked",
            "expired_status",
            "customers",
            "suspended_customers",
            "admin_keys",
            "no_expiry_keys",
            "ownerless_keys",
        ),
        derived=(
            ("active_permille", "permille", "active", "keys"),
            ("admin_permille", "permille", "admin_keys", "keys"),
            ("keys_per_customer_milli", "avg_milli", "keys", "customers"),
        ),
    )


def customer_phone_presence_reservations(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Period reservations by whether the customer has a phone number.

    A booked bay whose driver cannot be texted is a no-show waiting
    to happen. Reservations starting in the period, split by phone
    presence -- never the number itself -- tests whether unreachable
    accounts really do waste more bays.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN phc.phone IS NOT NULL AND phc.phone <> '' "
        "THEN 'has_phone' ELSE 'no_phone' END AS phone_presence, COUNT(DISTINCT phc.id) AS "
        "customers, COUNT(phr.id) AS reservations, COALESCE(SUM(phr.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(phr.status = 'cancelled'), 0) AS "
        "cancelled, COALESCE(SUM(phr.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(phr.status IN ('booked', 'checked_in')), 0) AS open_reservations, "
        "COALESCE(SUM(phr.status = 'expired'), 0) AS expired, "
        "COALESCE(SUM(phr.hold_fee_cents), 0) AS hold_fee_cents, COUNT(DISTINCT "
        "phr.connector_id) AS connectors, COUNT(phr.session_id) AS linked_sessions FROM "
        "customers phc LEFT JOIN reservations phr ON phr.customer_id = phc.id AND "
        "phr.starts_at >= ? AND phr.starts_at < ? GROUP BY phone_presence ORDER BY "
        "customers DESC, phone_presence",
        start,
        end,
        rows_key="bands",
        key="phone_presence",
        labels=("has_phone", "no_phone"),
        totals=("customers", "reservations", "completed", "no_show", "hold_fee_cents"),
        ints=(
            "customers",
            "reservations",
            "completed",
            "cancelled",
            "no_show",
            "open_reservations",
            "expired",
            "hold_fee_cents",
            "connectors",
            "linked_sessions",
        ),
        derived=(
            ("reservations_per_customer_milli", "avg_milli", "reservations", "customers"),
            RESERVATION_COMPLETION,
            NO_SHOW_RATE,
        ),
    )


def customer_credit_band_support_tickets(conn: sqlite3.Connection) -> Record:
    """Support tickets by customer credit limit band.

    Support load from high-limit accounts is relationship risk;
    load from zero-limit accounts is often a payment wall wearing a
    support costume. Tickets by credit band, urgent and still-open
    counted, shows which queue is actually which.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN scc.credit_limit_cents <= 0 THEN 'zero' "
        "WHEN scc.credit_limit_cents < 5000 THEN 'under_50' WHEN scc.credit_limit_cents < "
        "20000 THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT scc.id) "
        "AS customers, COUNT(DISTINCT sct.customer_id) AS customers_with_tickets, "
        "COUNT(sct.id) AS tickets, COALESCE(SUM(sct.status IN ('open', 'triaged', "
        "'in_progress', 'waiting_customer')), 0) AS open_tickets, COALESCE(SUM(sct.status "
        "IN ('resolved', 'closed')), 0) AS resolved_or_closed, COALESCE(SUM(sct.priority "
        "IN ('critical', 'high')), 0) AS critical_or_high, COUNT(DISTINCT sct.category) AS "
        "categories, COUNT(DISTINCT sct.site_id) AS sites, COUNT(DISTINCT sct.assignee) "
        "AS assignees FROM customers scc LEFT JOIN support_tickets sct ON sct.customer_id "
        "= scc.id GROUP BY credit_band ORDER BY customers DESC, credit_band",
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        totals=("customers", "tickets", "open_tickets", "critical_or_high"),
        ints=(
            "customers",
            "customers_with_tickets",
            "tickets",
            "open_tickets",
            "resolved_or_closed",
            "critical_or_high",
            "categories",
            "sites",
            "assignees",
        ),
        derived=(
            ("tickets_per_customer_milli", "avg_milli", "tickets", "customers"),
            ("open_permille", "permille", "open_tickets", "tickets"),
            ("critical_or_high_permille", "permille", "critical_or_high", "tickets"),
            ("affected_customer_permille", "permille", "customers_with_tickets", "customers"),
        ),
    )


def customer_joined_tenure_band_payments(conn: sqlite3.Connection, today: date) -> Record:
    """Payments by how long the customer had been joined as of a date.

    New accounts fail payments for onboarding reasons; old accounts
    fail them for money reasons, and the remedy differs. Tenure
    bands from a stated date, unknown and future join dates apart,
    with only payments received by that date, keeps the two apart.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN tnc.joined_on IS NULL THEN 'unknown' WHEN "
        "tnc.joined_on > ? THEN 'future_joined' WHEN tnc.joined_on > date(?, '-90 days') "
        "THEN 'under_90_days' WHEN tnc.joined_on > date(?, '-365 days') THEN "
        "'90_to_364_days' ELSE '365_plus_days' END AS tenure_band, COUNT(DISTINCT tnc.id) "
        "AS customers, COUNT(DISTINCT tnp.customer_id) AS paying_customers, COUNT(tnp.id) "
        "AS payments, COALESCE(SUM(tnp.status = 'completed'), 0) AS completed_payments, "
        "COALESCE(SUM(tnp.status = 'failed'), 0) AS failed_payments, "
        "COALESCE(SUM(tnp.status = 'refunded'), 0) AS refunded_payments, "
        "COALESCE(SUM(CASE WHEN tnp.status = 'completed' THEN tnp.amount_cents ELSE 0 "
        "END), 0) AS completed_amount_cents, COUNT(DISTINCT tnp.method) AS methods, "
        "COUNT(DISTINCT tnp.invoice_id) AS linked_invoices FROM customers tnc LEFT JOIN "
        "payments tnp ON tnp.customer_id = tnc.id AND substr(tnp.received_at, 1, 10) <= ? "
        "GROUP BY tenure_band ORDER BY customers DESC, tenure_band",
        (4 * (today.isoformat(),)),
        rows_key="bands",
        key="tenure_band",
        labels=("unknown", "future_joined", "under_90_days", "90_to_364_days", "365_plus_days"),
        totals=("customers", "payments", "completed_payments", "completed_amount_cents"),
        today=today,
        ints=(
            "customers",
            "paying_customers",
            "payments",
            "completed_payments",
            "failed_payments",
            "refunded_payments",
            "completed_amount_cents",
            "methods",
            "linked_invoices",
        ),
        derived=(
            ("payments_per_customer_milli", "avg_milli", "payments", "customers"),
            ("completed_permille", "permille", "completed_payments", "payments"),
            (
                "completed_amount_per_customer_milli_cents",
                "avg_milli",
                "completed_amount_cents",
                "customers",
            ),
            ("paying_customer_permille", "permille", "paying_customers", "customers"),
        ),
    )
