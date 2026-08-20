"""Cross-fleet reports: vehicles and customers joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    BALANCE_BANDS,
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
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.store import Record


def customer_vehicle_count_band_sessions(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Sessions by how many vehicles the customer holds in a period.

    A customer with three vehicles is a fleet in all but name and
    charges like one. Sessions per customer by vehicle-count band
    separates fleet behaviour from single-car households without a
    fleet flag.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN (SELECT COUNT(*) FROM vehicles vcv2 WHERE "
        "vcv2.customer_id = vcc.id) = 0 THEN 'no_vehicle' WHEN (SELECT COUNT(*) FROM "
        "vehicles vcv2 WHERE vcv2.customer_id = vcc.id) = 1 THEN 'one_vehicle' ELSE "
        "'multi_vehicle' END AS vehicle_count_band, COUNT(DISTINCT vcc.id) AS customers, "
        "COUNT(vcs2.id) AS sessions, COALESCE(SUM(vcs2.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(vcs2.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(vcs2.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "vcs2.connector_id) AS connectors, COUNT(DISTINCT vcs2.tariff_id) AS tariffs FROM "
        "customers vcc LEFT JOIN sessions vcs2 ON vcs2.customer_id = vcc.id AND vcs2.status "
        "= 'completed' AND vcs2.ended_at >= ? AND vcs2.ended_at < ? GROUP BY "
        "vehicle_count_band ORDER BY customers DESC, vehicle_count_band",
        start,
        end,
        rows_key="bands",
        key="vehicle_count_band",
        labels=("no_vehicle", "one_vehicle", "multi_vehicle"),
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


def vehicle_standard_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle plug standard in a period.

    Connector mix is usually planned from registrations, but sessions
    show which standards drivers actually bring. Vehicle standard per
    session, no-vehicle apart, is the demand side of that planning.
    """
    return period_labels(
        conn,
        "SELECT CASE WHEN vss2.vehicle_id IS NULL THEN 'no_vehicle' "
        "ELSE COALESCE(vsv.connector_standard, 'unknown') END AS vehicle_standard, COUNT(*) "
        "AS sessions, COALESCE(SUM(vss2.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(vss2.amount_cents), 0) AS amount_cents, COALESCE(SUM(vss2.tax_cents), "
        "0) AS tax_cents, COALESCE(SUM(vss2.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT vss2.vehicle_id) AS vehicles, COUNT(DISTINCT vss2.customer_id) AS "
        "customers, COUNT(DISTINCT vss2.connector_id) AS connectors FROM sessions vss2 LEFT "
        "JOIN vehicles vsv ON vsv.id = vss2.vehicle_id WHERE vss2.status = 'completed' AND "
        "vss2.ended_at >= ? AND vss2.ended_at < ? GROUP BY vehicle_standard ORDER BY "
        "sessions DESC, vehicle_standard",
        start,
        end,
        rows_key="standards",
        strs=("vehicle_standard",),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "vehicles",
            "customers",
            "connectors",
        ),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE, SESSION_AMOUNT_AVERAGE),
        totals=("sessions", "energy_mwh", "amount_cents"),
    )


def customer_status_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by customer account status in a period.

    A suspended account holding future bookings blocks plugs for
    drivers who can pay. Reservations by customer status counts that
    blockage and the hold fees attached to it.
    """
    return period_bands(
        conn,
        "SELECT crc.status AS customer_status, COUNT(DISTINCT crc.id) "
        "AS customers, COUNT(crr.id) AS reservations, COALESCE(SUM(crr.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(crr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(crr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(crr.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(crr.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT crr.connector_id) AS connectors FROM customers crc "
        "LEFT JOIN reservations crr ON crr.customer_id = crc.id AND crr.starts_at >= ? AND "
        "crr.starts_at < ? GROUP BY customer_status ORDER BY customers DESC, "
        "customer_status",
        start,
        end,
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        ints=(
            "customers",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "connectors",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservations_per_customer_milli", "avg_milli", "reservations", "customers"),
        ),
        totals=("customers", "reservations", "hold_fees_cents"),
    )


def customer_balance_band_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer balance band.

    Billing messages should thicken as balances grow; if the largest
    balances hear least, dunning is inverted. Notifications by balance
    band, settled apart, checks the shape of that effort.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN bnc.balance_cents <= 0 THEN 'settled' WHEN "
        "bnc.balance_cents < 1000 THEN 'under_10' WHEN bnc.balance_cents < 10000 THEN "
        "'10_to_99' ELSE '100_plus' END AS balance_band, COUNT(DISTINCT bnc.id) AS "
        "customers, COUNT(bnn.id) AS notifications, COALESCE(SUM(bnn.status = 'sent'), 0) "
        "AS sent, COALESCE(SUM(bnn.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(bnn.status = 'queued'), 0) AS queued, COUNT(DISTINCT bnn.channel) AS "
        "channels, COUNT(DISTINCT bnn.template) AS templates FROM customers bnc LEFT JOIN "
        "notifications bnn ON bnn.customer_id = bnc.id GROUP BY balance_band ORDER BY "
        "customers DESC, balance_band",
        rows_key="bands",
        key="balance_band",
        labels=BALANCE_BANDS,
        ints=("customers", "notifications", "sent", "failed", "queued", "channels", "templates"),
        derived=(
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
            NOTIFICATION_SENT_RATE,
            NOTIFICATION_FAILURE_RATE,
        ),
        totals=("customers", "notifications", "sent", "failed"),
    )


def vehicle_battery_band_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by battery size band and owner status.

    Battery size drives session length and tariff choice, and a big-
    battery car owned by a suspended account is demand that cannot
    charge. Vehicles by battery band carry the owner-status split for
    that reason.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN bcv.battery_capacity_kwh < 40 THEN "
        "'under_40kwh' WHEN bcv.battery_capacity_kwh < 70 THEN '40_to_69kwh' ELSE "
        "'70_plus_kwh' END AS battery_band, COUNT(*) AS vehicles, COUNT(DISTINCT "
        "bcv.customer_id) AS customers, COUNT(DISTINCT CASE WHEN bcc.status = 'active' THEN "
        "bcc.id END) AS active_customers, COUNT(DISTINCT CASE WHEN bcc.status = 'suspended' "
        "THEN bcc.id END) AS suspended_customers, COALESCE(SUM(bcv.battery_capacity_kwh), "
        "0) AS battery_kwh_total, COALESCE(SUM(bcv.max_charge_kw), 0) AS "
        "max_charge_kw_total, COUNT(DISTINCT bcv.connector_standard) AS standards FROM "
        "vehicles bcv JOIN customers bcc ON bcc.id = bcv.customer_id GROUP BY battery_band "
        "ORDER BY vehicles DESC, battery_band",
        rows_key="bands",
        key="battery_band",
        labels=("under_40kwh", "40_to_69kwh", "70_plus_kwh"),
        ints=(
            "vehicles",
            "customers",
            "active_customers",
            "suspended_customers",
            "battery_kwh_total",
            "max_charge_kw_total",
            "standards",
        ),
        derived=(
            ("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
            ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
            ("average_max_charge_milli_kw", "avg_milli", "max_charge_kw_total", "vehicles"),
        ),
        totals=("vehicles", "customers", "battery_kwh_total"),
    )


def customer_joined_year_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by year the customer joined.

    Older cohorts should need less hand-holding than new joiners; if
    notifications per customer rise with tenure, something is
    confusing the loyal. Join year, unknown apart, is the cohort split
    already held.
    """
    return label_report(
        conn,
        "SELECT CASE WHEN jyc.joined_on IS NULL THEN 'unknown' ELSE "
        "substr(jyc.joined_on, 1, 4) END AS joined_year, COUNT(DISTINCT jyc.id) AS "
        "customers, COUNT(jyn.id) AS notifications, COALESCE(SUM(jyn.status = 'sent'), 0) "
        "AS sent, COALESCE(SUM(jyn.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(jyn.status = 'queued'), 0) AS queued, COUNT(DISTINCT jyn.channel) AS "
        "channels, COUNT(DISTINCT jyn.template) AS templates FROM customers jyc LEFT JOIN "
        "notifications jyn ON jyn.customer_id = jyc.id GROUP BY joined_year ORDER BY "
        "customers DESC, joined_year",
        rows_key="years",
        strs=("joined_year",),
        ints=("customers", "notifications", "sent", "failed", "queued", "channels", "templates"),
        derived=(
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
            NOTIFICATION_SENT_RATE,
            NOTIFICATION_FAILURE_RATE,
        ),
        totals=("customers", "notifications", "sent", "failed"),
    )


def customer_vehicle_count_band_reservations(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Reservations by how many vehicles the customer holds.

    Multi-vehicle accounts can strand several booked windows at
    once, so their no-show rate prices differently from a single
    car. Vehicle-count band against reservation outcomes shows
    whether hold fees should follow fleet size.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN (SELECT COUNT(*) FROM vehicles rsv2 WHERE "
        "rsv2.customer_id = rsc.id) = 0 THEN 'no_vehicle' WHEN (SELECT COUNT(*) FROM "
        "vehicles rsv2 WHERE rsv2.customer_id = rsc.id) = 1 THEN 'one_vehicle' ELSE "
        "'multi_vehicle' END AS vehicle_count_band, COUNT(DISTINCT rsc.id) AS customers, "
        "COUNT(rsr.id) AS reservations, COALESCE(SUM(rsr.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(rsr.status = 'booked'), 0) AS booked, COALESCE(SUM("
        "rsr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(rsr.status = 'cancelled'), "
        "0) AS cancelled, COALESCE(SUM(rsr.hold_fee_cents), 0) AS hold_fees_cents, "
        "COUNT(DISTINCT rsr.connector_id) AS connectors FROM customers rsc LEFT JOIN "
        "reservations rsr ON rsr.customer_id = rsc.id AND rsr.starts_at >= ? AND "
        "rsr.starts_at < ? GROUP BY vehicle_count_band ORDER BY customers DESC, "
        "vehicle_count_band",
        start,
        end,
        rows_key="bands",
        key="vehicle_count_band",
        labels=("no_vehicle", "one_vehicle", "multi_vehicle"),
        ints=(
            "customers",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "connectors",
        ),
        derived=(
            ("reservations_per_customer_milli", "avg_milli", "reservations", "customers"),
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
        ),
        totals=("customers", "reservations", "hold_fees_cents"),
    )


def customer_standard_mix_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by the plug-standard mix a customer owns.

    A household running two standards needs adapters or careful
    site choice; a single-standard one does not. Sessions split by
    owned-standard mix, guest sessions apart, shows how much demand
    carries that friction.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN mxs.customer_id IS NULL THEN 'no_customer' "
        "WHEN NOT EXISTS (SELECT 1 FROM vehicles mxv WHERE mxv.customer_id = "
        "mxs.customer_id) THEN 'no_vehicle' WHEN (SELECT COUNT(DISTINCT "
        "mxv.connector_standard) FROM vehicles mxv WHERE mxv.customer_id = "
        "mxs.customer_id) <= 1 THEN 'single_standard' ELSE 'multi_standard' END AS "
        "standard_mix, COUNT(*) AS sessions, COUNT(DISTINCT mxs.customer_id) AS customers, "
        "COUNT(DISTINCT mxs.vehicle_id) AS vehicles, COALESCE(SUM(mxs.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(mxs.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(mxs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "mxs.connector_id) AS connectors, COUNT(DISTINCT mxs.tariff_id) AS tariffs FROM "
        "sessions mxs WHERE mxs.status = 'completed' AND mxs.ended_at >= ? AND "
        "mxs.ended_at < ? GROUP BY standard_mix ORDER BY sessions DESC, standard_mix",
        start,
        end,
        rows_key="mixes",
        key="standard_mix",
        labels=("no_customer", "no_vehicle", "single_standard", "multi_standard"),
        ints=(
            "sessions",
            "customers",
            "vehicles",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "connectors",
            "tariffs",
        ),
        derived=(SESSION_SHARE, SESSIONS_PER_CUSTOMER, SESSION_ENERGY_AVERAGE),
        totals=("sessions", "customers", "energy_mwh", "amount_cents"),
    )


def vehicle_charge_rate_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle charge rate relative to battery.

    Peak kilowatts alone flatter big batteries; kilowatts per
    kilowatt-hour is the C-rate that decides how long a stop lasts.
    Sessions by C-rate band, unknown specification apart, separates
    genuinely fast-charging cars from merely large ones.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN crs.vehicle_id IS NULL THEN 'no_vehicle' "
        "WHEN crv.battery_capacity_kwh IS NULL OR crv.max_charge_kw IS NULL THEN "
        "'unknown_spec' WHEN crv.max_charge_kw < crv.battery_capacity_kwh THEN 'under_1c' "
        "WHEN crv.max_charge_kw < 2 * crv.battery_capacity_kwh THEN '1_to_under_2c' ELSE "
        "'2_plus_c' END AS charge_rate_band, COUNT(*) AS sessions, COUNT(DISTINCT "
        "crs.vehicle_id) AS vehicles, COUNT(DISTINCT crs.customer_id) AS customers, "
        "COALESCE(SUM(crs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(crs.amount_cents), "
        "0) AS amount_cents, COALESCE(SUM(crs.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT crs.connector_id) AS connectors, COALESCE(SUM("
        "crv.battery_capacity_kwh), 0) AS session_battery_kwh_total, COALESCE(SUM("
        "crv.max_charge_kw), 0) AS session_max_charge_kw_total FROM sessions crs LEFT "
        "JOIN vehicles crv ON crv.id = crs.vehicle_id WHERE crs.status = 'completed' AND "
        "crs.ended_at >= ? AND crs.ended_at < ? GROUP BY charge_rate_band ORDER BY "
        "sessions DESC, charge_rate_band",
        start,
        end,
        rows_key="bands",
        key="charge_rate_band",
        labels=("no_vehicle", "unknown_spec", "under_1c", "1_to_under_2c", "2_plus_c"),
        ints=(
            "sessions",
            "vehicles",
            "customers",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "connectors",
            "session_battery_kwh_total",
            "session_max_charge_kw_total",
        ),
        derived=(
            SESSION_SHARE,
            SESSION_ENERGY_AVERAGE,
            ("average_battery_milli_kwh", "avg_milli", "session_battery_kwh_total", "sessions"),
        ),
        totals=("sessions", "energy_mwh", "amount_cents"),
    )


def customer_largest_battery_band_payments(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Payments by the largest battery the customer owns.

    The biggest car in a household sets its charging bill, so
    payment failure should be read against that car, not whichever
    vehicle charged last. Largest-battery band against payment
    outcomes makes that comparison.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM vehicles lbv "
        "WHERE lbv.customer_id = lbc.id) THEN 'no_vehicle' WHEN (SELECT "
        "MAX(lbv.battery_capacity_kwh) FROM vehicles lbv WHERE lbv.customer_id = lbc.id) "
        "IS NULL THEN 'unknown_battery' WHEN (SELECT MAX(lbv.battery_capacity_kwh) FROM "
        "vehicles lbv WHERE lbv.customer_id = lbc.id) < 40 THEN 'under_40kwh' WHEN "
        "(SELECT MAX(lbv.battery_capacity_kwh) FROM vehicles lbv WHERE lbv.customer_id = "
        "lbc.id) < 70 THEN '40_to_69kwh' ELSE '70_plus_kwh' END AS largest_battery_band, "
        "COUNT(DISTINCT lbc.id) AS customers, COUNT(lbp.id) AS payments, COALESCE(SUM("
        "lbp.status = 'completed'), 0) AS completed, COALESCE(SUM(lbp.status = 'failed'), "
        "0) AS failed, COALESCE(SUM(lbp.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(lbp.status = 'pending'), 0) AS pending, COALESCE(SUM("
        "lbp.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN lbp.status = "
        "'completed' THEN lbp.amount_cents END), 0) AS completed_cents, COUNT(DISTINCT "
        "lbp.method) AS methods, COUNT(DISTINCT lbp.invoice_id) AS invoices FROM customers "
        "lbc LEFT JOIN payments lbp ON lbp.customer_id = lbc.id AND lbp.received_at >= ? "
        "AND lbp.received_at < ? GROUP BY largest_battery_band ORDER BY customers DESC, "
        "largest_battery_band",
        start,
        end,
        rows_key="bands",
        key="largest_battery_band",
        labels=("no_vehicle", "unknown_battery", "under_40kwh", "40_to_69kwh", "70_plus_kwh"),
        ints=(
            "customers",
            "payments",
            "completed",
            "failed",
            "refunded",
            "pending",
            "amount_cents",
            "completed_cents",
            "methods",
            "invoices",
        ),
        derived=(
            ("payments_per_customer_milli", "avg_milli", "payments", "customers"),
            ("completion_permille", "permille", "completed", "payments"),
            ("failure_permille", "permille", "failed", "payments"),
            ("average_completed_milli_cents", "avg_milli", "completed_cents", "completed"),
        ),
        totals=("customers", "payments", "completed_cents"),
    )


def customer_joined_year_vehicles(conn: sqlite3.Connection) -> Record:
    """Vehicles held by year the customer joined.

    Early cohorts bought smaller batteries and fewer second cars;
    newer joiners may arrive with a full household fleet. Vehicles,
    battery and standard spread by join year, unknown apart, tracks
    that adoption shift.
    """
    return label_report(
        conn,
        "SELECT CASE WHEN jvc.joined_on IS NULL THEN 'unknown' ELSE "
        "substr(jvc.joined_on, 1, 4) END AS joined_year, COUNT(DISTINCT jvc.id) AS "
        "customers, COUNT(jvv.id) AS vehicles, COUNT(DISTINCT CASE WHEN jvc.status = "
        "'active' THEN jvc.id END) AS active_customers, COUNT(DISTINCT CASE WHEN "
        "jvc.status = 'suspended' THEN jvc.id END) AS suspended_customers, COALESCE(SUM("
        "jvv.battery_capacity_kwh), 0) AS battery_kwh_total, COALESCE(SUM("
        "jvv.max_charge_kw), 0) AS max_charge_kw_total, COUNT(DISTINCT "
        "jvv.connector_standard) AS standards, COUNT(DISTINCT jvv.make) AS makes FROM "
        "customers jvc LEFT JOIN vehicles jvv ON jvv.customer_id = jvc.id GROUP BY "
        "joined_year ORDER BY customers DESC, joined_year",
        rows_key="years",
        strs=("joined_year",),
        ints=(
            "customers",
            "vehicles",
            "active_customers",
            "suspended_customers",
            "battery_kwh_total",
            "max_charge_kw_total",
            "standards",
            "makes",
        ),
        derived=(
            ("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
            ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
            ("battery_per_customer_milli_kwh", "avg_milli", "battery_kwh_total", "customers"),
        ),
        totals=("customers", "vehicles", "battery_kwh_total"),
    )


def customer_fastest_vehicle_band_support_tickets(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Support tickets by the fastest vehicle the customer owns.

    Owners of very fast-charging cars notice derating and failed
    starts that slow-car drivers never see. Tickets by fastest-
    vehicle band, cannot-charge apart in the counts, shows whether
    support load follows charging speed.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM vehicles fvv "
        "WHERE fvv.customer_id = fvc.id) THEN 'no_vehicle' WHEN (SELECT "
        "MAX(fvv.max_charge_kw) FROM vehicles fvv WHERE fvv.customer_id = fvc.id) IS "
        "NULL THEN 'unknown_charge_rate' WHEN (SELECT MAX(fvv.max_charge_kw) FROM "
        "vehicles fvv WHERE fvv.customer_id = fvc.id) < 50 THEN 'under_50kw' WHEN "
        "(SELECT MAX(fvv.max_charge_kw) FROM vehicles fvv WHERE fvv.customer_id = fvc.id) "
        "< 150 THEN '50_to_149kw' ELSE '150_plus_kw' END AS fastest_vehicle_band, "
        "COUNT(DISTINCT fvc.id) AS customers, COUNT(fvt.id) AS tickets, COALESCE(SUM("
        "fvt.status IN ('open', 'triaged', 'in_progress', 'waiting_customer')), 0) AS "
        "unresolved, COALESCE(SUM(fvt.status IN ('resolved', 'closed')), 0) AS "
        "resolved_or_closed, COALESCE(SUM(fvt.priority = 'critical'), 0) AS critical, "
        "COALESCE(SUM(fvt.priority = 'high'), 0) AS high, COALESCE(SUM(fvt.category = "
        "'cannot_charge'), 0) AS cannot_charge, COUNT(DISTINCT fvt.site_id) AS sites, "
        "COUNT(DISTINCT fvt.category) AS categories FROM customers fvc LEFT JOIN "
        "support_tickets fvt ON fvt.customer_id = fvc.id AND fvt.opened_at >= ? AND "
        "fvt.opened_at < ? GROUP BY fastest_vehicle_band ORDER BY customers DESC, "
        "fastest_vehicle_band",
        start,
        end,
        rows_key="bands",
        key="fastest_vehicle_band",
        labels=("no_vehicle", "unknown_charge_rate", "under_50kw", "50_to_149kw", "150_plus_kw"),
        ints=(
            "customers",
            "tickets",
            "unresolved",
            "resolved_or_closed",
            "critical",
            "high",
            "cannot_charge",
            "sites",
            "categories",
        ),
        derived=(
            ("tickets_per_customer_milli", "avg_milli", "tickets", "customers"),
            ("unresolved_permille", "permille", "unresolved", "tickets"),
            ("cannot_charge_permille", "permille", "cannot_charge", "tickets"),
        ),
        totals=("customers", "tickets", "unresolved"),
    )
