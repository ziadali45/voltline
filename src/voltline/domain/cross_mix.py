"""Cross-mix reports: demand joined across billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CREDIT_BANDS,
    band_report,
    label_report,
)
from voltline.specs_finance import INVOICE_STATUSES
from voltline.specs_network import CONNECTOR_STANDARDS
from voltline.store import Record
from voltline.timeutil import period_bounds


def session_tariff_currency_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff currency and customers in a period.

    Currency exposure is usually read from tariffs, but sessions say
    which currencies drivers actually pay in. Currency rows carry
    customer spread so one fleet cannot masquerade as a market.
    """
    return label_report(
        conn,
        "SELECT sct.currency AS currency, COUNT(*) AS sessions, "
        "COALESCE(SUM(scs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(scs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(scs.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(scs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "scs.customer_id) AS customers, COUNT(DISTINCT scs.connector_id) AS connectors, "
        "COUNT(DISTINCT scs.tariff_id) AS tariffs FROM sessions scs JOIN tariffs sct ON "
        "sct.id = scs.tariff_id WHERE scs.status = 'completed' AND scs.ended_at >= ? AND "
        "scs.ended_at < ? GROUP BY currency ORDER BY sessions DESC, currency",
        period_bounds(start, end), rows_key="currencies", strs=("currency",),
        ints=("sessions", "energy_mwh", "amount_cents", "tax_cents", "idle_minutes",
            "customers", "connectors", "tariffs"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
                 ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions"),
                 ("sessions_per_customer_milli", "avg_milli", "sessions", "customers")),
        totals=("sessions", "energy_mwh"),
        period=(start, end))


def reservation_connector_standard_customers(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Reservations by connector standard and customers in a period.

    Bookings by plug standard plan which plugs to reserve capacity on,
    and customer spread says whether the demand is broad or one
    account. Standard rows carry both beside outcomes.
    """
    return band_report(
        conn,
        "SELECT rsc.standard AS standard, COUNT(DISTINCT rsc.id) AS connectors, "
        "COUNT(DISTINCT rsc.charge_point_id) AS charge_points, COUNT(rsr.id) AS "
        "reservations, COALESCE(SUM(rsr.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(rsr.status = 'booked'), 0) AS booked, COALESCE(SUM(rsr.status = "
        "'no_show'), 0) AS no_show, COALESCE(SUM(rsr.status = 'cancelled'), 0) AS "
        "cancelled, COALESCE(SUM(rsr.hold_fee_cents), 0) AS hold_fees_cents, COUNT(DISTINCT "
        "rsr.customer_id) AS customers FROM connectors rsc LEFT JOIN reservations rsr ON "
        "rsr.connector_id = rsc.id AND rsr.starts_at >= ? AND rsr.starts_at < ? GROUP BY "
        "standard ORDER BY connectors DESC, standard",
        period_bounds(start, end), rows_key="standards", key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=("connectors", "charge_points", "reservations", "completed", "booked", "no_show",
            "cancelled", "hold_fees_cents", "customers"),
        derived=(("no_show_permille", "permille", "no_show", "reservations"),
                 ("completion_permille", "permille", "completed", "reservations"),
                 ("reservations_per_connector_milli", "avg_milli", "reservations", "connectors")),
        totals=("connectors", "reservations", "hold_fees_cents"),
        period=(start, end))


def fault_connector_standard_sites(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector faults by standard across sites in a period.

    A standard faulting at one site is local; faulting everywhere it
    is installed is a design problem. Standard rows carry site spread
    beside severity to separate the two.
    """
    return band_report(
        conn,
        "SELECT fsc.standard AS standard, COUNT(DISTINCT fsc.id) AS connectors, "
        "COUNT(DISTINCT fsc.charge_point_id) AS charge_points, COUNT(DISTINCT fsp.site_id) "
        "AS sites, COUNT(fsf2.id) AS faults, COALESCE(SUM(fsf2.severity IN ('high', "
        "'critical')), 0) AS severe, COALESCE(SUM(fsf2.status IN ('open', 'acknowledged', "
        "'in_progress')), 0) AS open_faults, COALESCE(SUM(fsf2.status IN ('resolved', "
        "'closed')), 0) AS resolved_faults FROM connectors fsc JOIN charge_points fsp ON "
        "fsp.id = fsc.charge_point_id LEFT JOIN faults fsf2 ON fsf2.connector_id = fsc.id "
        "AND fsf2.reported_at >= ? AND fsf2.reported_at < ? GROUP BY standard ORDER BY "
        "connectors DESC, standard",
        period_bounds(start, end), rows_key="standards", key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=("connectors", "charge_points", "sites", "faults", "severe", "open_faults",
            "resolved_faults"),
        derived=(("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
                 ("severe_permille", "permille", "severe", "faults"),
                 ("open_permille", "permille", "open_faults", "faults")),
        totals=("connectors", "faults", "severe", "open_faults"),
        period=(start, end))


def invoice_status_due_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by status with tax and customer split in a period.

    Draft, issued and paid invoices are three different kinds of
    money, and tax sits differently in each. Status rows carry
    subtotal, tax and customer spread so the book reconciles by
    status.
    """
    return band_report(
        conn,
        "SELECT idi.status AS invoice_status, COUNT(*) AS invoices, COUNT(DISTINCT "
        "idi.customer_id) AS customers, COALESCE(SUM(idi.subtotal_cents), 0) AS "
        "subtotal_cents, COALESCE(SUM(idi.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(idi.total_cents), 0) AS total_cents, COALESCE(SUM(idi.paid_cents), 0) "
        "AS paid_cents, COALESCE(SUM(idi.total_cents - idi.paid_cents), 0) AS "
        "outstanding_cents, COUNT(DISTINCT CASE WHEN idc.status = 'suspended' THEN idc.id "
        "END) AS suspended_customers FROM invoices idi JOIN customers idc ON idc.id = "
        "idi.customer_id WHERE idi.period_start >= substr(?, 1, 10) AND idi.period_start < "
        "substr(?, 1, 10) GROUP BY invoice_status ORDER BY invoices DESC, invoice_status",
        period_bounds(start, end), rows_key="statuses", key="invoice_status",
        labels=INVOICE_STATUSES,
        ints=("invoices", "customers", "subtotal_cents", "tax_cents", "total_cents",
            "paid_cents", "outstanding_cents", "suspended_customers"),
        derived=(("collection_permille", "permille", "paid_cents", "total_cents"),
                 ("tax_share_permille", "permille", "tax_cents", "total_cents"),
                 ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices")),
        totals=("invoices", "total_cents", "paid_cents", "outstanding_cents"),
        period=(start, end))


def payment_customer_credit_band_status(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by customer credit band and status in a period.

    Failure rates mean different things at different credit limits:
    expected at zero, alarming at the top. Credit bands carry full
    payment status so each rate is read against its own expectation.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN pcc.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "pcc.credit_limit_cents < 5000 THEN 'under_50' WHEN pcc.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT pcc.id) AS "
        "customers, COUNT(pcp.id) AS payments, COALESCE(SUM(pcp.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(pcp.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(pcp.status = 'refunded'), 0) AS refunded, COALESCE(SUM(pcp.status = "
        "'pending'), 0) AS pending, COALESCE(SUM(pcp.amount_cents), 0) AS amount_cents, "
        "COUNT(DISTINCT pcp.method) AS methods FROM customers pcc LEFT JOIN payments pcp ON "
        "pcp.customer_id = pcc.id AND pcp.received_at >= ? AND pcp.received_at < ? GROUP BY "
        "credit_band ORDER BY customers DESC, credit_band",
        period_bounds(start, end), rows_key="bands", key="credit_band",
        labels=CREDIT_BANDS,
        ints=("customers", "payments", "completed", "failed", "refunded", "pending",
            "amount_cents", "methods"),
        derived=(("completion_permille", "permille", "completed", "payments"),
                 ("failure_permille", "permille", "failed", "payments"),
                 ("payments_per_customer_milli", "avg_milli", "payments", "customers")),
        totals=("customers", "payments", "amount_cents"),
        period=(start, end))
