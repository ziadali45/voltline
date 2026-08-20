"""Cross-demand reports: when and where charging happens."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    DAY_PARTS,
    NO_SHOW_RATE,
    POWER_BANDS,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    SESSIONS_PER_CUSTOMER,
    period_bands,
    period_labels,
)
from voltline.specs_network import (
    CONNECTOR_STATUSES,
    SITE_STATUSES,
)
from voltline.store import Record


def session_start_hour_band_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by start hour band in a period.

    Hourly profiles are noisy; four day-parts are enough to staff and
    price against. Sessions by start band, with customer spread inside
    each, shows whether evenings are many drivers or the same few.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN CAST(strftime('%H', hbs.started_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', hbs.started_at) AS INTEGER) < "
        "12 THEN 'morning' WHEN CAST(strftime('%H', hbs.started_at) AS INTEGER) < 18 THEN "
        "'afternoon' ELSE 'evening' END AS hour_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(hbs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(hbs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(hbs.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(hbs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "hbs.customer_id) AS customers, COUNT(DISTINCT hbs.connector_id) AS connectors, "
        "COUNT(DISTINCT hbs.vehicle_id) AS vehicles FROM sessions hbs WHERE hbs.status = "
        "'completed' AND hbs.ended_at >= ? AND hbs.ended_at < ? GROUP BY hour_band ORDER BY "
        "sessions DESC, hour_band",
        start,
        end,
        rows_key="bands",
        key="hour_band",
        labels=DAY_PARTS,
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "customers",
            "connectors",
            "vehicles",
        ),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE, SESSIONS_PER_CUSTOMER),
        totals=("sessions", "energy_mwh", "amount_cents"),
    )


def reservation_start_hour_band_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Reservation outcomes by start hour band in a period.

    No-shows cluster by time of day: evening bookings are plans,
    morning bookings are commitments. Outcomes by start band shows
    where hold fees should bite harder.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN CAST(strftime('%H', rhb.starts_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 12 "
        "THEN 'morning' WHEN CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 18 THEN "
        "'afternoon' ELSE 'evening' END AS hour_band, COUNT(*) AS reservations, "
        "COALESCE(SUM(rhb.status = 'completed'), 0) AS completed, COALESCE(SUM(rhb.status = "
        "'booked'), 0) AS booked, COALESCE(SUM(rhb.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(rhb.status = 'cancelled'), 0) AS cancelled, COALESCE(SUM(rhb.status = "
        "'expired'), 0) AS expired, COALESCE(SUM(rhb.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT rhb.customer_id) AS customers, COUNT(DISTINCT "
        "rhb.connector_id) AS connectors FROM reservations rhb WHERE rhb.starts_at >= ? AND "
        "rhb.starts_at < ? GROUP BY hour_band ORDER BY reservations DESC, hour_band",
        start,
        end,
        rows_key="bands",
        key="hour_band",
        labels=DAY_PARTS,
        ints=(
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "expired",
            "hold_fees_cents",
            "customers",
            "connectors",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservation_share_permille", "share", "reservations", "reservations"),
        ),
        totals=("reservations", "completed", "no_show", "hold_fees_cents"),
    )


def site_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by site status in a period.

    Charging sold at a site marked maintenance is either a status
    nobody updated or work happening around drivers. Sessions by
    current site status counts that ambiguity in money.
    """
    return period_bands(
        conn,
        "SELECT sss2.status AS site_status, COUNT(DISTINCT sss2.id) AS "
        "sites, COUNT(DISTINCT ssp.id) AS charge_points, COUNT(DISTINCT ssc.id) AS "
        "connectors, COUNT(ssss.id) AS sessions, COALESCE(SUM(ssss.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(ssss.amount_cents), 0) AS amount_cents, COUNT(DISTINCT "
        "ssss.customer_id) AS customers FROM sites sss2 JOIN charge_points ssp ON "
        "ssp.site_id = sss2.id JOIN connectors ssc ON ssc.charge_point_id = ssp.id LEFT "
        "JOIN sessions ssss ON ssss.connector_id = ssc.id AND ssss.status = 'completed' AND "
        "ssss.ended_at >= ? AND ssss.ended_at < ? GROUP BY site_status ORDER BY sites DESC, "
        "site_status",
        start,
        end,
        rows_key="statuses",
        key="site_status",
        labels=SITE_STATUSES,
        ints=(
            "sites",
            "charge_points",
            "connectors",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "customers",
        ),
        derived=(
            ("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
            SESSION_SHARE,
            SESSION_AMOUNT_AVERAGE,
        ),
        totals=("sites", "sessions", "energy_mwh", "amount_cents"),
    )


def connector_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by current connector status in a period.

    A plug that sold charging yesterday and is faulted today is the
    repair queue in one row. Sessions by current connector status
    sizes the demand each unavailable plug was carrying.
    """
    return period_bands(
        conn,
        "SELECT cnc.status AS connector_status, COUNT(DISTINCT cnc.id) "
        "AS connectors, COUNT(DISTINCT cnc.charge_point_id) AS charge_points, COUNT(cns.id) "
        "AS sessions, COALESCE(SUM(cns.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(cns.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(cns.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "cns.customer_id) AS customers FROM connectors cnc LEFT JOIN sessions cns ON "
        "cns.connector_id = cnc.id AND cns.status = 'completed' AND cns.ended_at >= ? AND "
        "cns.ended_at < ? GROUP BY connector_status ORDER BY connectors DESC, "
        "connector_status",
        start,
        end,
        rows_key="statuses",
        key="connector_status",
        labels=CONNECTOR_STATUSES,
        ints=(
            "connectors",
            "charge_points",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
        ),
        derived=(
            ("sessions_per_connector_milli", "avg_milli", "sessions", "connectors"),
            SESSION_SHARE,
            SESSION_ENERGY_AVERAGE,
        ),
        totals=("connectors", "sessions", "energy_mwh", "amount_cents"),
    )


def customer_joined_month_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions by month the customer joined in a period.

    Monthly cohorts show whether new joiners charge at all in their
    first season. Sessions per customer by join month, unknown join
    dates apart, is the activation curve already sitting in the data.
    """
    return period_labels(
        conn,
        "SELECT CASE WHEN jmc.joined_on IS NULL THEN 'unknown' ELSE "
        "substr(jmc.joined_on, 1, 7) END AS joined_month, COUNT(DISTINCT jmc.id) AS "
        "customers, COUNT(jms.id) AS sessions, COALESCE(SUM(jms.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(jms.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(jms.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "jms.connector_id) AS connectors, COUNT(DISTINCT jms.tariff_id) AS tariffs FROM "
        "customers jmc LEFT JOIN sessions jms ON jms.customer_id = jmc.id AND jms.status = "
        "'completed' AND jms.ended_at >= ? AND jms.ended_at < ? GROUP BY joined_month ORDER "
        "BY customers DESC, joined_month",
        start,
        end,
        rows_key="months",
        strs=("joined_month",),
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
        totals=("customers", "sessions", "energy_mwh", "amount_cents"),
    )


def session_energy_band_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by energy delivered band in a period.

    Top-ups and full charges are different products sharing one plug.
    Sessions by energy band, with customer spread, shows which product
    each part of the estate really sells.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN ebs.energy_mwh < 5000000 THEN 'under_5kwh' "
        "WHEN ebs.energy_mwh < 20000000 THEN '5_to_19kwh' WHEN ebs.energy_mwh < 50000000 "
        "THEN '20_to_49kwh' ELSE '50_plus_kwh' END AS energy_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(ebs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(ebs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(ebs.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(ebs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "ebs.customer_id) AS customers, COUNT(DISTINCT ebs.vehicle_id) AS vehicles, "
        "COUNT(DISTINCT ebs.connector_id) AS connectors FROM sessions ebs WHERE ebs.status "
        "= 'completed' AND ebs.ended_at >= ? AND ebs.ended_at < ? GROUP BY energy_band "
        "ORDER BY sessions DESC, energy_band",
        start,
        end,
        rows_key="bands",
        key="energy_band",
        labels=("under_5kwh", "5_to_19kwh", "20_to_49kwh", "50_plus_kwh"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "customers",
            "vehicles",
            "connectors",
        ),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE, SESSION_AMOUNT_AVERAGE),
        totals=("sessions", "energy_mwh", "amount_cents"),
    )


def session_reservation_linkage_customers(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Completed sessions by whether a reservation preceded them.

    Booked-ahead and walk-in demand need different estate: one is
    promised plugs, the other is spare capacity found on arrival.
    Splitting sessions by reservation linkage, with customer spread,
    shows which channel actually fills the network.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN rlk.reservation_id IS NULL THEN 'walk_in' "
        "ELSE 'reserved' END AS channel, COUNT(*) AS sessions, COALESCE(SUM(rlk.energy_mwh), "
        "0) AS energy_mwh, COALESCE(SUM(rlk.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(rlk.tax_cents), 0) AS tax_cents, COALESCE(SUM(rlk.idle_minutes), 0) AS "
        "idle_minutes, COUNT(DISTINCT rlk.customer_id) AS customers, COUNT(DISTINCT "
        "rlk.connector_id) AS connectors, COUNT(DISTINCT rlk.vehicle_id) AS vehicles, "
        "COUNT(DISTINCT rlk.reservation_id) AS reservations FROM sessions rlk WHERE "
        "rlk.status = 'completed' AND rlk.ended_at >= ? AND rlk.ended_at < ? GROUP BY "
        "channel ORDER BY sessions DESC, channel",
        start,
        end,
        rows_key="channels",
        key="channel",
        labels=("reserved", "walk_in"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "customers",
            "connectors",
            "vehicles",
            "reservations",
        ),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE, SESSIONS_PER_CUSTOMER),
        totals=("sessions", "energy_mwh", "amount_cents"),
    )


def session_day_of_month_band_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by week-of-month band they started in.

    Payday cycles move charging just as they move other spending:
    demand in the first week of a month is not the same wallet as
    demand in the last. Start day banded by week shows that rhythm
    without a noisy row per calendar day.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN CAST(strftime('%d', dom.started_at) AS "
        "INTEGER) < 8 THEN 'days_1_7' WHEN CAST(strftime('%d', dom.started_at) AS INTEGER) < "
        "15 THEN 'days_8_14' WHEN CAST(strftime('%d', dom.started_at) AS INTEGER) < 22 THEN "
        "'days_15_21' ELSE 'days_22_plus' END AS month_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(dom.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(dom.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(dom.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT dom.customer_id) AS customers, COUNT(DISTINCT dom.connector_id) AS "
        "connectors, COUNT(DISTINCT dom.tariff_id) AS tariffs FROM sessions dom WHERE "
        "dom.status = 'completed' AND dom.ended_at >= ? AND dom.ended_at < ? GROUP BY "
        "month_band ORDER BY sessions DESC, month_band",
        start,
        end,
        rows_key="bands",
        key="month_band",
        labels=("days_1_7", "days_8_14", "days_15_21", "days_22_plus"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
            "connectors",
            "tariffs",
        ),
        derived=(SESSION_SHARE, SESSION_AMOUNT_AVERAGE, SESSIONS_PER_CUSTOMER),
        totals=("sessions", "energy_mwh", "amount_cents"),
    )


def session_spans_midnight_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by whether they crossed midnight.

    An overnight session holds a plug through the hours nobody is
    watching and often idles until morning. Same-day against
    overnight, with idle minutes beside the money, sizes the
    overnight-stay product hiding inside ordinary demand.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN date(smn.started_at) = date(smn.ended_at) "
        "THEN 'same_day' ELSE 'overnight' END AS span, COUNT(*) AS sessions, "
        "COALESCE(SUM(smn.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(smn.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(smn.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT smn.customer_id) AS customers, COUNT(DISTINCT smn.connector_id) AS "
        "connectors, COUNT(DISTINCT smn.vehicle_id) AS vehicles FROM sessions smn WHERE "
        "smn.status = 'completed' AND smn.ended_at >= ? AND smn.ended_at < ? GROUP BY span "
        "ORDER BY sessions DESC, span",
        start,
        end,
        rows_key="spans",
        key="span",
        labels=("same_day", "overnight"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
            "connectors",
            "vehicles",
        ),
        derived=(
            SESSION_SHARE,
            SESSION_ENERGY_AVERAGE,
            ("idle_minutes_per_session_milli", "avg_milli", "idle_minutes", "sessions"),
        ),
        totals=("sessions", "energy_mwh", "amount_cents", "idle_minutes"),
    )


def session_start_minute_band_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by minute-of-hour band they started in.

    Starts piled exactly on the hour are scheduled demand; starts
    scattered through the hour are arrivals. The minute band shows
    how much of the load a timetable, rather than traffic, creates,
    which is the part tariff windows can actually move.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN CAST(strftime('%M', mnt.started_at) AS "
        "INTEGER) = 0 THEN 'on_the_hour' WHEN CAST(strftime('%M', mnt.started_at) AS "
        "INTEGER) < 30 THEN 'first_half' WHEN CAST(strftime('%M', mnt.started_at) AS "
        "INTEGER) = 30 THEN 'on_half_hour' ELSE 'second_half' END AS minute_band, COUNT(*) "
        "AS sessions, COALESCE(SUM(mnt.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(mnt.amount_cents), 0) AS amount_cents, COUNT(DISTINCT "
        "mnt.customer_id) AS customers, COUNT(DISTINCT mnt.connector_id) AS connectors, "
        "COUNT(DISTINCT mnt.reservation_id) AS reservations FROM sessions mnt WHERE "
        "mnt.status = 'completed' AND mnt.ended_at >= ? AND mnt.ended_at < ? GROUP BY "
        "minute_band ORDER BY sessions DESC, minute_band",
        start,
        end,
        rows_key="bands",
        key="minute_band",
        labels=("on_the_hour", "first_half", "on_half_hour", "second_half"),
        ints=("sessions", "energy_mwh", "amount_cents", "customers", "connectors", "reservations"),
        derived=(SESSION_SHARE, SESSIONS_PER_CUSTOMER, SESSION_AMOUNT_AVERAGE),
        totals=("sessions", "energy_mwh", "amount_cents"),
    )


def session_delivered_power_band_customers(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Completed sessions by average power actually delivered.

    A 150 kW plug delivering 20 kW is a vehicle limit, a taper, or
    a fault nobody raised. Energy over elapsed time, banded like
    connector power, separates fast charging sold from slow
    charging endured; zero-length sessions stay unknown, not fast.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN dpw.ended_at IS NULL OR dpw.ended_at <= "
        "dpw.started_at THEN 'unknown' WHEN dpw.energy_mwh * 3600 < 22000000 * "
        "(strftime('%s', dpw.ended_at) - strftime('%s', dpw.started_at)) THEN 'under_22kw' "
        "WHEN dpw.energy_mwh * 3600 < 50000000 * (strftime('%s', dpw.ended_at) - "
        "strftime('%s', dpw.started_at)) THEN '22_to_49kw' WHEN dpw.energy_mwh * 3600 < "
        "150000000 * (strftime('%s', dpw.ended_at) - strftime('%s', dpw.started_at)) THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(*) AS sessions, "
        "COALESCE(SUM(dpw.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(dpw.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(dpw.idle_minutes), 0) AS idle_minutes, "
        "COALESCE(SUM(CASE WHEN dpw.ended_at > dpw.started_at THEN strftime('%s', "
        "dpw.ended_at) - strftime('%s', dpw.started_at) ELSE 0 END), 0) AS duration_seconds, "
        "COUNT(DISTINCT dpw.customer_id) AS customers, COUNT(DISTINCT dpw.connector_id) AS "
        "connectors, COUNT(DISTINCT dpw.vehicle_id) AS vehicles FROM sessions dpw WHERE "
        "dpw.status = 'completed' AND dpw.ended_at >= ? AND dpw.ended_at < ? GROUP BY "
        "power_band ORDER BY sessions DESC, power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=("unknown", *POWER_BANDS),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "duration_seconds",
            "customers",
            "connectors",
            "vehicles",
        ),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE, SESSION_AMOUNT_AVERAGE),
        totals=("sessions", "energy_mwh", "amount_cents", "duration_seconds"),
    )


def site_contact_presence_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by whether the site has a contact email.

    Demand at a site nobody can be emailed about is demand with no
    one to warn before a closure or a price change. Sessions split
    by contact presence, over every site whether it sold or not,
    prices that blind spot instead of leaving it in a data audit.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN ctc.contact_email IS NULL OR "
        "TRIM(ctc.contact_email) = '' THEN 'without_contact' ELSE 'with_contact' END AS "
        "contact_presence, COUNT(DISTINCT ctc.id) AS sites, COUNT(DISTINCT ctp.id) AS "
        "charge_points, COUNT(DISTINCT ctg.id) AS connectors, COUNT(cts.id) AS sessions, "
        "COALESCE(SUM(cts.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(cts.amount_cents), 0) "
        "AS amount_cents, COUNT(DISTINCT cts.customer_id) AS customers FROM sites ctc JOIN "
        "charge_points ctp ON ctp.site_id = ctc.id JOIN connectors ctg ON "
        "ctg.charge_point_id = ctp.id LEFT JOIN sessions cts ON cts.connector_id = ctg.id "
        "AND cts.status = 'completed' AND cts.ended_at >= ? AND cts.ended_at < ? GROUP BY "
        "contact_presence ORDER BY sites DESC, contact_presence",
        start,
        end,
        rows_key="presences",
        key="contact_presence",
        labels=("with_contact", "without_contact"),
        ints=(
            "sites",
            "charge_points",
            "connectors",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "customers",
        ),
        derived=(
            ("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
            SESSION_SHARE,
            SESSION_AMOUNT_AVERAGE,
        ),
        totals=("sites", "sessions", "energy_mwh", "amount_cents"),
    )
