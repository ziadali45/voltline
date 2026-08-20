"""Cross-customer reports: account attributes against money and activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    BALANCE_BANDS,
    CREDIT_BANDS,
    NO_SHOW_RATE,
    NOTIFICATION_FAILURE_RATE,
    NOTIFICATION_SENT_RATE,
    SESSIONS_PER_CUSTOMER,
    band_report,
    period_bands,
)
from voltline.specs_network import CONNECTOR_STANDARDS
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.specs_platform import NOTIFICATION_CHANNELS
from voltline.store import Record


def customer_status_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by customer account status in a period.

    Money arriving from suspended or closed accounts is a
    collections signal, not ordinary revenue; banding payment
    outcomes by account status keeps it visible. Net is completed
    minus refunded, stated per band rather than netted globally.
    """
    return period_bands(
        conn,
        "SELECT cp.status AS customer_status, COUNT(DISTINCT cp.id) AS "
        "customers, COUNT(pm.id) AS payments, COALESCE(SUM(pm.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(pm.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(pm.status = 'failed'), 0) AS failed, COALESCE(SUM(CASE WHEN pm.status "
        "= 'completed' THEN pm.amount_cents END), 0) AS completed_cents, COALESCE(SUM(CASE "
        "WHEN pm.status = 'refunded' THEN pm.amount_cents END), 0) AS refunded_cents FROM "
        "customers cp LEFT JOIN payments pm ON pm.customer_id = cp.id AND pm.received_at >= "
        "? AND pm.received_at < ? GROUP BY customer_status",
        start,
        end,
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        totals=("net_cents", "payments"),
        ints=(
            "customers",
            "payments",
            "completed",
            "refunded",
            "failed",
            "completed_cents",
            "refunded_cents",
        ),
        derived=(
            ("net_cents", "diff", "completed_cents", "refunded_cents"),
            ("failure_permille", "permille", "failed", "payments"),
        ),
    )


def customer_joined_cohort_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Period charging by customer joined-year cohort.

    Cohort counts say who signed up; this says which cohorts
    still charge. Active share per cohort separates a growing
    base from a growing graveyard. Customers with no joined date
    recorded are named unknown, never assigned a year.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN ch.joined_on IS NULL THEN 'unknown' WHEN "
        "substr(ch.joined_on, 1, 4) < '2024' THEN 'pre_2024' WHEN substr(ch.joined_on, 1, "
        "4) = '2024' THEN '2024' WHEN substr(ch.joined_on, 1, 4) = '2025' THEN '2025' ELSE "
        "'2026_plus' END AS cohort, COUNT(DISTINCT ch.id) AS customers, COUNT(ss.id) AS "
        "sessions, COUNT(DISTINCT ss.customer_id) AS active_customers, "
        "COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(ss.amount_cents), 0) "
        "AS amount_cents FROM customers ch LEFT JOIN sessions ss ON ss.customer_id = ch.id "
        "AND ss.status = 'completed' AND ss.ended_at >= ? AND ss.ended_at < ? GROUP BY "
        "cohort",
        start,
        end,
        rows_key="cohorts",
        key="cohort",
        labels=("unknown", "pre_2024", "2024", "2025", "2026_plus"),
        totals=("customers", "sessions"),
        ints=("customers", "sessions", "active_customers", "energy_mwh", "amount_cents"),
        derived=(
            ("active_permille", "permille", "active_customers", "customers"),
            SESSIONS_PER_CUSTOMER,
        ),
    )


def vehicle_standard_customer_status(conn: sqlite3.Connection) -> Record:
    """Vehicles by connector standard with owner account status.

    A standard whose owners are disproportionately suspended is a
    collections or fraud pattern, not a fleet pattern. Battery
    average uses only vehicles with capacity recorded, so missing
    data cannot read as small batteries.
    """
    return band_report(
        conn,
        "SELECT vh.connector_standard AS standard, COUNT(*) AS "
        "vehicles, COUNT(DISTINCT vh.customer_id) AS customers, COUNT(DISTINCT CASE WHEN "
        "cu.status = 'suspended' THEN cu.id END) AS suspended_customers, "
        "COALESCE(SUM(vh.battery_capacity_kwh IS NOT NULL), 0) AS battery_known, "
        "COALESCE(SUM(vh.battery_capacity_kwh), 0) AS battery_kwh_total FROM vehicles vh "
        "JOIN customers cu ON cu.id = vh.customer_id WHERE vh.connector_standard IS NOT "
        "NULL GROUP BY standard",
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        totals=("vehicles", "suspended_customers"),
        drop=("battery_kwh_total",),
        ints=("vehicles", "customers", "suspended_customers", "battery_known", "battery_kwh_total"),
        derived=(
            ("suspended_permille", "permille", "suspended_customers", "customers"),
            ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "battery_known"),
        ),
    )


def customer_status_api_keys(conn: sqlite3.Connection) -> Record:
    """API keys by customer account status.

    Active keys belonging to suspended or closed accounts should
    not exist; counting them by account status turns that policy
    into a number. Only counts and scope tallies are reported:
    hashes and prefixes never leave the store.
    """
    return band_report(
        conn,
        "SELECT ka.status AS customer_status, COUNT(DISTINCT ka.id) AS "
        "customers, COUNT(ak.id) AS api_keys, COALESCE(SUM(ak.status = 'active'), 0) AS "
        "active_keys, COALESCE(SUM(ak.status = 'revoked'), 0) AS revoked_keys, "
        "COALESCE(SUM(ak.status = 'expired'), 0) AS expired_keys, COALESCE(SUM(ak.scopes "
        "LIKE '%admin%'), 0) AS admin_keys, COALESCE(SUM(ak.last_used_at IS NULL), 0) AS "
        "never_used FROM customers ka LEFT JOIN api_keys ak ON ak.customer_id = ka.id GROUP "
        "BY customer_status",
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        totals=("active_keys", "admin_keys", "api_keys"),
        ints=(
            "customers",
            "api_keys",
            "active_keys",
            "revoked_keys",
            "expired_keys",
            "admin_keys",
            "never_used",
        ),
        derived=(
            ("keys_per_customer_milli", "avg_milli", "api_keys", "customers"),
            ("active_permille", "permille", "active_keys", "api_keys"),
        ),
    )


def notification_channel_customer_status(conn: sqlite3.Connection) -> Record:
    """Notifications by channel with recipient account status.

    Channel mix counts messages; this asks who they went to.
    Messages queued for suspended accounts are wasted sends and
    sometimes a compliance problem, so suspended recipients are
    counted per channel beside delivery outcomes. Payloads are
    never shown, only whether a summary was recorded.
    """
    return band_report(
        conn,
        "SELECT nt.channel AS channel, COUNT(*) AS notifications, "
        "COUNT(DISTINCT nt.customer_id) AS customers, COUNT(DISTINCT CASE WHEN nc.status = "
        "'suspended' THEN nc.id END) AS suspended_customers, COALESCE(SUM(nt.status = "
        "'queued'), 0) AS queued, COALESCE(SUM(nt.status = 'sent'), 0) AS sent, "
        "COALESCE(SUM(nt.status = 'failed'), 0) AS failed, COALESCE(SUM(nt.payload_summary "
        "IS NOT NULL), 0) AS payload_known FROM notifications nt JOIN customers nc ON nc.id "
        "= nt.customer_id GROUP BY channel",
        rows_key="channels",
        key="channel",
        labels=NOTIFICATION_CHANNELS,
        totals=("queued", "failed", "notifications"),
        ints=(
            "notifications",
            "customers",
            "suspended_customers",
            "queued",
            "sent",
            "failed",
            "payload_known",
        ),
        derived=(NOTIFICATION_FAILURE_RATE, NOTIFICATION_SENT_RATE),
    )


def customer_credit_band_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by customer credit limit band.

    Credit limits gate charging, not booking; this checks whether
    low-limit accounts book and abandon plugs at higher rates.
    Bands are in major units from the cent limit, with a zero
    limit named apart from a small one.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cr.credit_limit_cents = 0 THEN 'zero' WHEN "
        "cr.credit_limit_cents < 5000 THEN 'under_50' WHEN cr.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT cr.id) AS "
        "customers, COUNT(rb.id) AS reservations, COALESCE(SUM(rb.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(rb.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(rb.hold_fee_cents), 0) AS hold_fees_cents FROM customers cr LEFT JOIN "
        "reservations rb ON rb.customer_id = cr.id AND rb.starts_at >= ? AND rb.starts_at < "
        "? GROUP BY credit_band",
        start,
        end,
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        totals=("no_show", "reservations"),
        ints=("customers", "reservations", "completed", "no_show", "cancelled", "hold_fees_cents"),
        derived=(
            NO_SHOW_RATE,
            ("bookings_per_customer_milli", "avg_milli", "reservations", "customers"),
        ),
    )


def customer_contact_profile_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by which contact details the account holds.

    An SMS queued for an account with no phone number recorded
    cannot land, however healthy the channel looks in aggregate.
    Banding by phone and tax-id presence — never their values —
    separates unreachable accounts from merely quiet ones, and
    shows whether tax-registered accounts are messaged differently.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN cpf.phone IS NOT NULL AND cpf.phone <> '' "
        "AND cpf.tax_id IS NOT NULL AND cpf.tax_id <> '' THEN 'phone_and_tax' WHEN "
        "cpf.phone IS NOT NULL AND cpf.phone <> '' THEN 'phone_only' WHEN cpf.tax_id IS "
        "NOT NULL AND cpf.tax_id <> '' THEN 'tax_only' ELSE 'email_only' END AS "
        "contact_profile, COUNT(DISTINCT cpf.id) AS customers, COUNT(cpn.id) AS "
        "notifications, COALESCE(SUM(cpn.channel = 'sms'), 0) AS sms_messages, "
        "COALESCE(SUM(cpn.channel = 'email'), 0) AS email_messages, "
        "COALESCE(SUM(cpn.channel = 'push'), 0) AS push_messages, "
        "COALESCE(SUM(cpn.status = 'failed'), 0) AS failed_messages FROM customers cpf "
        "LEFT JOIN notifications cpn ON cpn.customer_id = cpf.id GROUP BY contact_profile",
        rows_key="profiles",
        key="contact_profile",
        labels=("email_only", "phone_only", "tax_only", "phone_and_tax"),
        totals=("customers", "notifications", "sms_messages"),
        ints=(
            "customers",
            "notifications",
            "sms_messages",
            "email_messages",
            "push_messages",
            "failed_messages",
        ),
        derived=(
            ("sms_share_permille", "permille", "sms_messages", "notifications"),
            ("messages_per_account_milli", "avg_milli", "notifications", "customers"),
            ("failed_message_permille", "permille", "failed_messages", "notifications"),
        ),
    )


def customer_credit_utilisation_payments(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Period payments by how much of the credit limit is drawn.

    A failed payment from an undrawn account is a card problem; the
    same failure at or over the limit is a collections problem.
    Utilisation bands use the current balance against the limit,
    with no-limit accounts named apart so their balance is never
    read as a share of nothing.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cup.credit_limit_cents <= 0 THEN "
        "'no_limit' WHEN cup.balance_cents <= 0 THEN 'undrawn' WHEN cup.balance_cents * 2 "
        "< cup.credit_limit_cents THEN 'under_half' WHEN cup.balance_cents < "
        "cup.credit_limit_cents THEN 'half_to_limit' ELSE 'at_or_over_limit' END AS "
        "utilisation_band, COUNT(DISTINCT cup.id) AS customers, COUNT(cpp.id) AS "
        "payments, COALESCE(SUM(cpp.status = 'completed'), 0) AS completed_payments, "
        "COALESCE(SUM(cpp.status = 'failed'), 0) AS failed_payments, "
        "COALESCE(SUM(cpp.status = 'refunded'), 0) AS refunded_payments, "
        "COALESCE(SUM(CASE WHEN cpp.status = 'completed' THEN cpp.amount_cents END), 0) "
        "AS completed_cents FROM customers cup LEFT JOIN payments cpp ON "
        "cpp.customer_id = cup.id AND cpp.received_at >= ? AND cpp.received_at < ? "
        "GROUP BY utilisation_band",
        start,
        end,
        rows_key="bands",
        key="utilisation_band",
        labels=("no_limit", "undrawn", "under_half", "half_to_limit", "at_or_over_limit"),
        totals=("customers", "payments", "completed_cents"),
        ints=(
            "customers",
            "payments",
            "completed_payments",
            "failed_payments",
            "refunded_payments",
            "completed_cents",
        ),
        derived=(
            ("payment_completion_permille", "permille", "completed_payments", "payments"),
            ("completed_share_permille", "share", "completed_cents", "completed_cents"),
            ("completed_payment_milli_cents", "avg_milli", "completed_cents", "completed_payments"),
        ),
    )


def customer_balance_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Period sessions by the customer's current balance band.

    Sessions create the balance, so the band is where the account
    stands after the period's charging, not before it. Energy and
    amount per band show whether large balances come from many
    ordinary sessions or a few very large ones.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cbs.balance_cents <= 0 THEN 'settled' "
        "WHEN cbs.balance_cents < 1000 THEN 'under_10' WHEN cbs.balance_cents < 10000 "
        "THEN '10_to_99' ELSE '100_plus' END AS balance_band, COUNT(DISTINCT cbs.id) AS "
        "customers, COUNT(cbx.id) AS sessions, COALESCE(SUM(cbx.status = 'completed'), "
        "0) AS completed_sessions, COALESCE(SUM(cbx.status = 'faulted'), 0) AS "
        "faulted_sessions, COALESCE(SUM(cbx.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(cbx.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(cbx.idle_minutes), 0) AS idle_minutes FROM customers cbs LEFT "
        "JOIN sessions cbx ON cbx.customer_id = cbs.id AND cbx.ended_at >= ? AND "
        "cbx.ended_at < ? GROUP BY balance_band",
        start,
        end,
        rows_key="bands",
        key="balance_band",
        labels=BALANCE_BANDS,
        totals=("customers", "sessions", "amount_cents"),
        ints=(
            "customers",
            "sessions",
            "completed_sessions",
            "faulted_sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
        ),
        derived=(
            ("amount_per_customer_milli_cents", "avg_milli", "amount_cents", "customers"),
            ("billed_energy_share_permille", "share", "energy_mwh", "energy_mwh"),
            ("session_completion_permille", "permille", "completed_sessions", "sessions"),
        ),
    )


def customer_joined_cohort_invoices(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Period invoices by customer joined era.

    Newer cohorts should bill like older ones once settled in; a
    cohort whose invoices stay open is an onboarding or payment
    method problem. Future-dated join dates are banded apart as a
    data-quality signal rather than folded into the newest era.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cji.joined_on IS NULL THEN 'unknown' "
        "WHEN substr(cji.joined_on, 1, 4) < '2025' THEN 'joined_pre_2025' WHEN "
        "substr(cji.joined_on, 1, 4) = '2025' THEN 'joined_2025' WHEN "
        "substr(cji.joined_on, 1, 4) = '2026' THEN 'joined_2026' ELSE 'joined_future' "
        "END AS joined_era, COUNT(DISTINCT cji.id) AS customers, COUNT(cjv.id) AS "
        "invoices, COALESCE(SUM(cjv.status = 'issued'), 0) AS issued_invoices, "
        "COALESCE(SUM(cjv.status = 'paid'), 0) AS paid_invoices, "
        "COALESCE(SUM(cjv.status = 'overdue'), 0) AS overdue_invoices, "
        "COALESCE(SUM(cjv.total_cents), 0) AS billed_cents, "
        "COALESCE(SUM(cjv.paid_cents), 0) AS collected_cents, "
        "COALESCE(SUM(cjv.total_cents - cjv.paid_cents), 0) AS open_cents FROM "
        "customers cji LEFT JOIN invoices cjv ON cjv.customer_id = cji.id AND "
        "cjv.period_start >= substr(?, 1, 10) AND cjv.period_start < substr(?, 1, 10) "
        "GROUP BY joined_era",
        start,
        end,
        rows_key="eras",
        key="joined_era",
        labels=("unknown", "joined_pre_2025", "joined_2025", "joined_2026", "joined_future"),
        totals=("customers", "invoices", "billed_cents", "open_cents"),
        ints=(
            "customers",
            "invoices",
            "issued_invoices",
            "paid_invoices",
            "overdue_invoices",
            "billed_cents",
            "collected_cents",
            "open_cents",
        ),
        derived=(
            ("billed_share_permille", "share", "billed_cents", "billed_cents"),
            ("invoices_per_account_milli", "avg_milli", "invoices", "customers"),
            ("open_share_of_billed_permille", "permille", "open_cents", "billed_cents"),
        ),
    )


def customer_status_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter samples behind period sessions, by account status.

    A completed session with no meter trail is billed on trust.
    Samples per session by account status shows whether suspended
    or closed accounts also carry thinner evidence, and the sample
    span bounds the energy the readings actually witness.
    """
    return period_bands(
        conn,
        "SELECT csm.status AS customer_status, "
        "COUNT(DISTINCT csm.id) AS customers, COUNT(DISTINCT csx.id) AS sessions, "
        "COUNT(csr.id) AS meter_samples, COALESCE(SUM(csr.power_kw_milli IS NOT NULL), "
        "0) AS powered_samples, COALESCE(MAX(csr.power_kw_milli), 0) AS "
        "peak_power_kw_milli, COALESCE(MIN(csr.meter_mwh), 0) AS lowest_meter_mwh, "
        "COALESCE(MAX(csr.meter_mwh), 0) AS highest_meter_mwh FROM customers csm LEFT "
        "JOIN sessions csx ON csx.customer_id = csm.id AND csx.ended_at >= ? AND "
        "csx.ended_at < ? LEFT JOIN meter_readings csr ON csr.session_id = csx.id "
        "GROUP BY customer_status",
        start,
        end,
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        totals=("customers", "sessions", "meter_samples"),
        ints=(
            "customers",
            "sessions",
            "meter_samples",
            "powered_samples",
            "peak_power_kw_milli",
            "lowest_meter_mwh",
            "highest_meter_mwh",
        ),
        derived=(
            ("samples_per_session_milli", "avg_milli", "meter_samples", "sessions"),
            ("powered_sample_permille", "permille", "powered_samples", "meter_samples"),
            ("sample_span_mwh", "diff", "highest_meter_mwh", "lowest_meter_mwh"),
        ),
    )


def customer_status_session_connectors(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector and site reach of period sessions, by account status.

    Session counts hide spread: one account roaming many plugs and
    sites is a different risk and support profile from one account
    on a home plug. Distinct connectors, standards and sites per
    status band state that reach without naming any account.
    """
    return period_bands(
        conn,
        "SELECT csc.status AS customer_status, "
        "COUNT(DISTINCT csc.id) AS customers, COUNT(DISTINCT csn.id) AS sessions, "
        "COUNT(DISTINCT csn.connector_id) AS connectors_used, COUNT(DISTINCT "
        "csk.standard) AS standards_used, COUNT(DISTINCT csp.site_id) AS sites_used, "
        "COALESCE(SUM(csn.energy_mwh), 0) AS energy_mwh FROM customers csc LEFT JOIN "
        "sessions csn ON csn.customer_id = csc.id AND csn.ended_at >= ? AND "
        "csn.ended_at < ? LEFT JOIN connectors csk ON csk.id = csn.connector_id LEFT "
        "JOIN charge_points csp ON csp.id = csk.charge_point_id GROUP BY "
        "customer_status",
        start,
        end,
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        totals=("customers", "sessions", "energy_mwh"),
        ints=(
            "customers",
            "sessions",
            "connectors_used",
            "standards_used",
            "sites_used",
            "energy_mwh",
        ),
        derived=(
            ("connectors_per_customer_milli", "avg_milli", "connectors_used", "customers"),
            ("sites_per_session_milli", "avg_milli", "sites_used", "sessions"),
            ("energy_per_connector_milli_mwh", "avg_milli", "energy_mwh", "connectors_used"),
        ),
    )
