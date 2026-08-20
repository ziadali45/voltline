"""Cross-check reports: exposure joined across queues."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    BALANCE_BANDS,
    CREDIT_BANDS,
    NOTIFICATION_FAILURE_RATE,
    NOTIFICATION_SENT_RATE,
    band_report,
    period_bands,
)
from voltline.specs_network import CHARGE_POINT_STATUSES
from voltline.specs_platform import LOAD_REASONS
from voltline.store import Record


def campaign_target_charge_point_status(conn: sqlite3.Connection) -> Record:
    """Campaign targets by charge point status.

    Updating a faulted charger is wasted effort and updating an
    offline one is impossible. Targets by current charge point status
    shows how much of a rollout can actually land.
    """
    return band_report(
        conn,
        "SELECT tcp.status AS charge_point_status, COUNT(DISTINCT "
        "tcp.id) AS charge_points, COUNT(DISTINCT tcp.site_id) AS sites, COUNT(tct.id) AS "
        "targets, COALESCE(SUM(tct.status = 'pending'), 0) AS pending, "
        "COALESCE(SUM(tct.status = 'updating'), 0) AS updating, COALESCE(SUM(tct.status = "
        "'updated'), 0) AS updated, COALESCE(SUM(tct.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(tct.status = 'rolled_back'), 0) AS rolled_back, COUNT(DISTINCT "
        "tct.campaign_id) AS campaigns, COUNT(DISTINCT tcc.target_version) AS versions FROM "
        "charge_points tcp LEFT JOIN campaign_targets tct ON tct.charge_point_id = tcp.id "
        "LEFT JOIN firmware_campaigns tcc ON tcc.id = tct.campaign_id GROUP BY "
        "charge_point_status ORDER BY charge_points DESC, charge_point_status",
        rows_key="statuses",
        key="charge_point_status",
        labels=CHARGE_POINT_STATUSES,
        ints=(
            "charge_points",
            "sites",
            "targets",
            "pending",
            "updating",
            "updated",
            "failed",
            "rolled_back",
            "campaigns",
            "versions",
        ),
        derived=(
            ("targets_per_point_milli", "avg_milli", "targets", "charge_points"),
            ("updated_permille", "permille", "updated", "targets"),
            ("failure_permille", "permille", "failed", "targets"),
        ),
        totals=("charge_points", "targets", "updated", "failed"),
    )


def load_event_reason_site_country(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by reason across site countries in a period.

    Grid signals are national, emergencies are local, and pooling them
    hides both. Reason rows carry country spread and capped duration
    beside cap size.
    """
    return period_bands(
        conn,
        "SELECT lcr.reason AS reason, COUNT(*) AS events, "
        "COALESCE(SUM(lcr.status = 'completed'), 0) AS completed, COALESCE(SUM(lcr.status = "
        "'active'), 0) AS active_events, COALESCE(SUM(lcr.status = 'scheduled'), 0) AS "
        "scheduled, COALESCE(SUM(lcr.cap_kw), 0) AS cap_kw_total, "
        "COALESCE(SUM(CAST(ROUND((julianday(lcr.ends_at) - julianday(lcr.starts_at)) * "
        "1440) AS INTEGER)), 0) AS duration_minutes, COUNT(DISTINCT lcr.site_id) AS sites, "
        "COUNT(DISTINCT lcs.country_code) AS countries, COALESCE(SUM(lcs.status = "
        "'active'), 0) AS active_site_events FROM load_events lcr JOIN sites lcs ON lcs.id "
        "= lcr.site_id WHERE lcr.starts_at >= ? AND lcr.starts_at < ? GROUP BY reason ORDER "
        "BY events DESC, reason",
        start,
        end,
        rows_key="reasons",
        key="reason",
        labels=LOAD_REASONS,
        ints=(
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cap_kw_total",
            "duration_minutes",
            "sites",
            "countries",
            "active_site_events",
        ),
        derived=(
            ("average_duration_milli_minutes", "avg_milli", "duration_minutes", "events"),
            ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
            ("completion_permille", "permille", "completed", "events"),
        ),
        totals=("events", "cap_kw_total", "duration_minutes"),
    )


def notification_customer_credit_band(conn: sqlite3.Connection) -> Record:
    """Notifications by customer credit limit band.

    Billing messages should follow agreed exposure, not just arrears.
    Notifications by credit band, customers with none included, shows
    whether high-limit accounts hear early or only when overdue.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN ncc.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "ncc.credit_limit_cents < 5000 THEN 'under_50' WHEN ncc.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT ncc.id) AS "
        "customers, COUNT(ncn.id) AS notifications, COALESCE(SUM(ncn.status = 'sent'), 0) "
        "AS sent, COALESCE(SUM(ncn.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(ncn.status = 'queued'), 0) AS queued, COUNT(DISTINCT ncn.channel) AS "
        "channels, COUNT(DISTINCT ncn.template) AS templates FROM customers ncc LEFT JOIN "
        "notifications ncn ON ncn.customer_id = ncc.id GROUP BY credit_band ORDER BY "
        "customers DESC, credit_band",
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        ints=("customers", "notifications", "sent", "failed", "queued", "channels", "templates"),
        derived=(
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
            NOTIFICATION_SENT_RATE,
            NOTIFICATION_FAILURE_RATE,
        ),
        totals=("customers", "notifications", "sent", "failed"),
    )


def api_key_customer_balance_band(conn: sqlite3.Connection) -> Record:
    """Api keys by owner balance band.

    An admin key held by a customer deep in arrears is access tied to
    a failing account. Keys by owner balance band, settled apart, puts
    that exposure in one row.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN kbc.balance_cents <= 0 THEN 'settled' WHEN "
        "kbc.balance_cents < 1000 THEN 'under_10' WHEN kbc.balance_cents < 10000 THEN "
        "'10_to_99' ELSE '100_plus' END AS balance_band, COUNT(DISTINCT kbc.id) AS "
        "customers, COUNT(kba.id) AS keys, COALESCE(SUM(kba.status = 'active'), 0) AS "
        "active_keys, COALESCE(SUM(kba.status = 'revoked'), 0) AS revoked_keys, "
        "COALESCE(SUM(kba.scopes LIKE '%admin%'), 0) AS admin_keys, COALESCE(SUM(kba.scopes "
        "LIKE '%write%'), 0) AS write_keys, COALESCE(SUM(kba.expires_at IS NOT NULL), 0) AS "
        "expiring_keys, COALESCE(SUM(kba.last_used_at IS NULL), 0) AS never_used FROM "
        "customers kbc LEFT JOIN api_keys kba ON kba.customer_id = kbc.id GROUP BY "
        "balance_band ORDER BY customers DESC, balance_band",
        rows_key="bands",
        key="balance_band",
        labels=BALANCE_BANDS,
        ints=(
            "customers",
            "keys",
            "active_keys",
            "revoked_keys",
            "admin_keys",
            "write_keys",
            "expiring_keys",
            "never_used",
        ),
        derived=(
            ("keys_per_customer_milli", "avg_milli", "keys", "customers"),
            ("admin_permille", "permille", "admin_keys", "keys"),
            ("never_used_permille", "permille", "never_used", "keys"),
        ),
        totals=("customers", "keys", "admin_keys", "never_used"),
    )


def vehicle_customer_credit_band(conn: sqlite3.Connection) -> Record:
    """Vehicles by owner credit limit band.

    Fleet size and credit limit should grow together; vehicles held
    against zero credit are unsecured exposure. Vehicles by owner
    credit band, customers with none included, shows the mismatch.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN vcc2.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "vcc2.credit_limit_cents < 5000 THEN 'under_50' WHEN vcc2.credit_limit_cents < "
        "20000 THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT vcc2.id) "
        "AS customers, COUNT(vcv2.id) AS vehicles, COUNT(DISTINCT CASE WHEN vcv2.id IS NOT "
        "NULL THEN vcc2.id END) AS customers_with_vehicles, "
        "COALESCE(SUM(vcv2.battery_capacity_kwh), 0) AS battery_kwh_total, "
        "COALESCE(SUM(vcv2.max_charge_kw), 0) AS max_charge_kw_total, COUNT(DISTINCT "
        "vcv2.make) AS makes, COUNT(DISTINCT vcv2.connector_standard) AS standards FROM "
        "customers vcc2 LEFT JOIN vehicles vcv2 ON vcv2.customer_id = vcc2.id GROUP BY "
        "credit_band ORDER BY customers DESC, credit_band",
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        ints=(
            "customers",
            "vehicles",
            "customers_with_vehicles",
            "battery_kwh_total",
            "max_charge_kw_total",
            "makes",
            "standards",
        ),
        derived=(
            ("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
            ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
            ("owner_permille", "permille", "customers_with_vehicles", "customers"),
        ),
        totals=("customers", "vehicles", "battery_kwh_total"),
    )
