"""Cross-demand reports: when and where charging happens."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    DAY_PARTS,
    band_report,
    label_report,
)
from voltline.specs_network import (
    CONNECTOR_STATUSES,
    SITE_STATUSES,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def session_start_hour_band_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by start hour band in a period.

    Hourly profiles are noisy; four day-parts are enough to staff and
    price against. Sessions by start band, with customer spread inside
    each, shows whether evenings are many drivers or the same few.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN CAST(strftime('%H', hbs.started_at) AS INTEGER) < 6 THEN 'night' "
        "WHEN CAST(strftime('%H', hbs.started_at) AS INTEGER) < 12 THEN 'morning' WHEN "
        "CAST(strftime('%H', hbs.started_at) AS INTEGER) < 18 THEN 'afternoon' ELSE "
        "'evening' END AS hour_band, COUNT(*) AS sessions, COALESCE(SUM(hbs.energy_mwh), 0) "
        "AS energy_mwh, COALESCE(SUM(hbs.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(hbs.tax_cents), 0) AS tax_cents, COALESCE(SUM(hbs.idle_minutes), 0) "
        "AS idle_minutes, COUNT(DISTINCT hbs.customer_id) AS customers, COUNT(DISTINCT "
        "hbs.connector_id) AS connectors, COUNT(DISTINCT hbs.vehicle_id) AS vehicles FROM "
        "sessions hbs WHERE hbs.status = 'completed' AND hbs.ended_at >= ? AND hbs.ended_at "
        "< ? GROUP BY hour_band ORDER BY sessions DESC, hour_band",
        period_bounds(start, end), rows_key="bands", key="hour_band",
        labels=DAY_PARTS,
        ints=("sessions", "energy_mwh", "amount_cents", "tax_cents", "idle_minutes",
            "customers", "connectors", "vehicles"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
                 ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions"),
                 ("sessions_per_customer_milli", "avg_milli", "sessions", "customers")),
        totals=("sessions", "energy_mwh", "amount_cents"), period=(start, end))


def reservation_start_hour_band_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Reservation outcomes by start hour band in a period.

    No-shows cluster by time of day: evening bookings are plans,
    morning bookings are commitments. Outcomes by start band shows
    where hold fees should bite harder.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 6 THEN 'night' "
        "WHEN CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 12 THEN 'morning' WHEN "
        "CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 18 THEN 'afternoon' ELSE "
        "'evening' END AS hour_band, COUNT(*) AS reservations, COALESCE(SUM(rhb.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(rhb.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(rhb.status = 'no_show'), 0) AS no_show, COALESCE(SUM(rhb.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(rhb.status = 'expired'), 0) AS "
        "expired, COALESCE(SUM(rhb.hold_fee_cents), 0) AS hold_fees_cents, COUNT(DISTINCT "
        "rhb.customer_id) AS customers, COUNT(DISTINCT rhb.connector_id) AS connectors FROM "
        "reservations rhb WHERE rhb.starts_at >= ? AND rhb.starts_at < ? GROUP BY hour_band "
        "ORDER BY reservations DESC, hour_band",
        period_bounds(start, end), rows_key="bands", key="hour_band",
        labels=DAY_PARTS,
        ints=("reservations", "completed", "booked", "no_show", "cancelled", "expired",
            "hold_fees_cents", "customers", "connectors"),
        derived=(("no_show_permille", "permille", "no_show", "reservations"),
                 ("completion_permille", "permille", "completed", "reservations"),
                 ("reservation_share_permille", "share", "reservations", "reservations")),
        totals=("reservations", "completed", "no_show", "hold_fees_cents"), period=(start, end))


def site_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by site status in a period.

    Charging sold at a site marked maintenance is either a status
    nobody updated or work happening around drivers. Sessions by
    current site status counts that ambiguity in money.
    """
    return band_report(conn, "SELECT sss2.status AS site_status, COUNT(DISTINCT sss2.id) AS sites, "
        "COUNT(DISTINCT ssp.id) AS charge_points, COUNT(DISTINCT ssc.id) AS connectors, "
        "COUNT(ssss.id) AS sessions, COALESCE(SUM(ssss.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(ssss.amount_cents), 0) AS amount_cents, COUNT(DISTINCT "
        "ssss.customer_id) AS customers FROM sites sss2 JOIN charge_points ssp ON "
        "ssp.site_id = sss2.id JOIN connectors ssc ON ssc.charge_point_id = ssp.id LEFT "
        "JOIN sessions ssss ON ssss.connector_id = ssc.id AND ssss.status = 'completed' AND "
        "ssss.ended_at >= ? AND ssss.ended_at < ? GROUP BY site_status ORDER BY sites DESC, "
        "site_status",
        period_bounds(start, end), rows_key="statuses", key="site_status",
        labels=SITE_STATUSES,
        ints=("sites", "charge_points", "connectors", "sessions", "energy_mwh", "amount_cents",
            "customers"),
        derived=(("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
                 ("session_share_permille", "share", "sessions", "sessions"),
                 ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")),
        totals=("sites", "sessions", "energy_mwh", "amount_cents"), period=(start, end))


def connector_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by current connector status in a period.

    A plug that sold charging yesterday and is faulted today is the
    repair queue in one row. Sessions by current connector status
    sizes the demand each unavailable plug was carrying.
    """
    return band_report(
        conn,
        "SELECT cnc.status AS connector_status, COUNT(DISTINCT cnc.id) AS connectors, "
        "COUNT(DISTINCT cnc.charge_point_id) AS charge_points, COUNT(cns.id) AS sessions, "
        "COALESCE(SUM(cns.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(cns.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(cns.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT cns.customer_id) AS customers FROM connectors cnc LEFT JOIN "
        "sessions cns ON cns.connector_id = cnc.id AND cns.status = 'completed' AND "
        "cns.ended_at >= ? AND cns.ended_at < ? GROUP BY connector_status ORDER BY "
        "connectors DESC, connector_status",
        period_bounds(start, end), rows_key="statuses", key="connector_status",
        labels=CONNECTOR_STATUSES,
        ints=("connectors", "charge_points", "sessions", "energy_mwh", "amount_cents",
            "idle_minutes", "customers"),
        derived=(("sessions_per_connector_milli", "avg_milli", "sessions", "connectors"),
                 ("session_share_permille", "share", "sessions", "sessions"),
                 ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions")),
        totals=("connectors", "sessions", "energy_mwh", "amount_cents"), period=(start, end))


def customer_joined_month_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions by month the customer joined in a period.

    Monthly cohorts show whether new joiners charge at all in their
    first season. Sessions per customer by join month, unknown join
    dates apart, is the activation curve already sitting in the data.
    """
    return label_report(
        conn,
        "SELECT CASE WHEN jmc.joined_on IS NULL THEN 'unknown' ELSE substr(jmc.joined_on, "
        "1, 7) END AS joined_month, COUNT(DISTINCT jmc.id) AS customers, COUNT(jms.id) AS "
        "sessions, COALESCE(SUM(jms.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(jms.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(jms.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "jms.connector_id) AS connectors, COUNT(DISTINCT jms.tariff_id) AS tariffs FROM "
        "customers jmc LEFT JOIN sessions jms ON jms.customer_id = jmc.id AND jms.status = "
        "'completed' AND jms.ended_at >= ? AND jms.ended_at < ? GROUP BY joined_month ORDER "
        "BY customers DESC, joined_month",
        period_bounds(start, end), rows_key="months", strs=("joined_month",),
        ints=("customers", "sessions", "energy_mwh", "amount_cents", "idle_minutes",
            "connectors", "tariffs"),
        derived=(("sessions_per_customer_milli", "avg_milli", "sessions", "customers"),
                 ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions"),
                 ("energy_per_customer_milli_mwh", "avg_milli", "energy_mwh", "customers")),
        totals=("customers", "sessions", "energy_mwh", "amount_cents"), period=(start, end))


def session_energy_band_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by energy delivered band in a period.

    Top-ups and full charges are different products sharing one plug.
    Sessions by energy band, with customer spread, shows which product
    each part of the estate really sells.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN ebs.energy_mwh < 5000000 THEN 'under_5kwh' WHEN ebs.energy_mwh < "
        "20000000 THEN '5_to_19kwh' WHEN ebs.energy_mwh < 50000000 THEN '20_to_49kwh' ELSE "
        "'50_plus_kwh' END AS energy_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(ebs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(ebs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(ebs.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(ebs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "ebs.customer_id) AS customers, COUNT(DISTINCT ebs.vehicle_id) AS vehicles, "
        "COUNT(DISTINCT ebs.connector_id) AS connectors FROM sessions ebs WHERE ebs.status "
        "= 'completed' AND ebs.ended_at >= ? AND ebs.ended_at < ? GROUP BY energy_band "
        "ORDER BY sessions DESC, energy_band",
        period_bounds(start, end), rows_key="bands", key="energy_band",
        labels=("under_5kwh", "5_to_19kwh", "20_to_49kwh", "50_plus_kwh"),
        ints=("sessions", "energy_mwh", "amount_cents", "tax_cents", "idle_minutes",
            "customers", "vehicles", "connectors"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
                 ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions"),
                 ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")),
        totals=("sessions", "energy_mwh", "amount_cents"), period=(start, end))
