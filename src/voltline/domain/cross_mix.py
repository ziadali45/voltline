"""Cross-mix reports: demand joined across billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    band_rows,
    label_rows,
    period_pair,
    permille_of,
    totals_of,
)
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def session_tariff_currency_customers(conn: sqlite3.Connection,
                                      sesscur_start: date, sesscur_end: date) -> Record:
    """Completed sessions by tariff currency and customers in a period.

    Currency exposure is usually read from tariffs, but sessions say
    which currencies drivers actually pay in. Currency rows carry
    customer spread so one fleet cannot masquerade as a market.
    """
    sesscur_bounds = period_bounds(sesscur_start, sesscur_end)
    sesscur_source = conn.execute(
        "SELECT sct.currency AS currency,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(scs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(scs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(scs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(scs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT scs.customer_id) AS customers,"
        " COUNT(DISTINCT scs.connector_id) AS connectors,"
        " COUNT(DISTINCT scs.tariff_id) AS tariffs"
        " FROM sessions scs JOIN tariffs sct ON sct.id = scs.tariff_id"
        " WHERE scs.status = 'completed' AND scs.ended_at >= ? AND scs.ended_at < ?"
        " GROUP BY currency ORDER BY sessions DESC, currency", sesscur_bounds).fetchall()
    sesscur_total = sum(int(r["sessions"]) for r in sesscur_source)
    sesscur_rows = label_rows(sesscur_source,
                              ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                  "idle_minutes", "customers", "connectors", "tariffs"),
                              strs=("currency",))
    for sesscur_entry in sesscur_rows:
        sesscur_entry["session_share_permille"] = permille_of(
            as_int(sesscur_entry, "sessions"), sesscur_total)
        sesscur_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(sesscur_entry, "amount_cents"), as_int(sesscur_entry, "sessions"))
        sesscur_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(sesscur_entry, "sessions"), as_int(sesscur_entry, "customers"))
    return {
        "period": period_pair(sesscur_start, sesscur_end), "currencies": sesscur_rows,
        **totals_of(sesscur_rows, ("sessions", "energy_mwh")),
    }


def reservation_connector_standard_customers(conn: sqlite3.Connection,
                                             resstd_start: date, resstd_end: date) -> Record:
    """Reservations by connector standard and customers in a period.

    Bookings by plug standard plan which plugs to reserve capacity on,
    and customer spread says whether the demand is broad or one
    account. Standard rows carry both beside outcomes.
    """
    resstd_bounds = period_bounds(resstd_start, resstd_end)
    resstd_source = conn.execute(
        "SELECT rsc.standard AS standard,"
        " COUNT(DISTINCT rsc.id) AS connectors,"
        " COUNT(DISTINCT rsc.charge_point_id) AS charge_points,"
        " COUNT(rsr.id) AS reservations,"
        " COALESCE(SUM(rsr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rsr.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(rsr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(rsr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rsr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT rsr.customer_id) AS customers"
        " FROM connectors rsc LEFT JOIN reservations rsr ON rsr.connector_id = rsc.id AND"
        " rsr.starts_at >= ? AND rsr.starts_at < ?"
        " GROUP BY standard ORDER BY connectors DESC, standard", resstd_bounds).fetchall()
    resstd_rows = band_rows(resstd_source, key="standard",
                            labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                            ints=("connectors", "charge_points", "reservations", "completed",
                                "booked", "no_show", "cancelled", "hold_fees_cents",
                                "customers"))
    for resstd_entry in resstd_rows:
        resstd_entry["no_show_permille"] = permille_of(
            as_int(resstd_entry, "no_show"), as_int(resstd_entry, "reservations"))
        resstd_entry["completion_permille"] = permille_of(
            as_int(resstd_entry, "completed"), as_int(resstd_entry, "reservations"))
        resstd_entry["reservations_per_connector_milli"] = average_milli_or_zero(
            as_int(resstd_entry, "reservations"), as_int(resstd_entry, "connectors"))
    return {
        "period": period_pair(resstd_start, resstd_end), "standards": resstd_rows,
        **totals_of(resstd_rows, ("connectors", "reservations", "hold_fees_cents")),
    }


def fault_connector_standard_sites(conn: sqlite3.Connection,
                                   fltstd_start: date, fltstd_end: date) -> Record:
    """Connector faults by standard across sites in a period.

    A standard faulting at one site is local; faulting everywhere it
    is installed is a design problem. Standard rows carry site spread
    beside severity to separate the two.
    """
    fltstd_bounds = period_bounds(fltstd_start, fltstd_end)
    fltstd_source = conn.execute(
        "SELECT fsc.standard AS standard,"
        " COUNT(DISTINCT fsc.id) AS connectors,"
        " COUNT(DISTINCT fsc.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT fsp.site_id) AS sites,"
        " COUNT(fsf2.id) AS faults,"
        " COALESCE(SUM(fsf2.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(fsf2.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(fsf2.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM connectors fsc JOIN charge_points fsp ON fsp.id = fsc.charge_point_id LEFT"
        " JOIN faults fsf2 ON fsf2.connector_id = fsc.id AND fsf2.reported_at >= ? AND"
        " fsf2.reported_at < ?"
        " GROUP BY standard ORDER BY connectors DESC, standard", fltstd_bounds).fetchall()
    fltstd_rows = band_rows(fltstd_source, key="standard",
                            labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                            ints=("connectors", "charge_points", "sites", "faults", "severe",
                                "open_faults", "resolved_faults"))
    for fltstd_entry in fltstd_rows:
        fltstd_entry["faults_per_connector_milli"] = average_milli_or_zero(
            as_int(fltstd_entry, "faults"), as_int(fltstd_entry, "connectors"))
        fltstd_entry["severe_permille"] = permille_of(
            as_int(fltstd_entry, "severe"), as_int(fltstd_entry, "faults"))
        fltstd_entry["open_permille"] = permille_of(
            as_int(fltstd_entry, "open_faults"), as_int(fltstd_entry, "faults"))
    return {
        "period": period_pair(fltstd_start, fltstd_end), "standards": fltstd_rows,
        **totals_of(fltstd_rows, ("connectors", "faults", "severe", "open_faults")),
    }


def invoice_status_due_customers(conn: sqlite3.Connection,
                                 invdue_start: date, invdue_end: date) -> Record:
    """Invoices by status with tax and customer split in a period.

    Draft, issued and paid invoices are three different kinds of
    money, and tax sits differently in each. Status rows carry
    subtotal, tax and customer spread so the book reconciles by
    status.
    """
    invdue_bounds = period_bounds(invdue_start, invdue_end)
    invdue_source = conn.execute(
        "SELECT idi.status AS invoice_status,"
        " COUNT(*) AS invoices,"
        " COUNT(DISTINCT idi.customer_id) AS customers,"
        " COALESCE(SUM(idi.subtotal_cents), 0) AS subtotal_cents,"
        " COALESCE(SUM(idi.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(idi.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(idi.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(idi.total_cents - idi.paid_cents), 0) AS outstanding_cents,"
        " COUNT(DISTINCT CASE WHEN idc.status = 'suspended' THEN idc.id END) AS"
        " suspended_customers"
        " FROM invoices idi JOIN customers idc ON idc.id = idi.customer_id"
        " WHERE idi.period_start >= substr(?, 1, 10) AND idi.period_start < substr(?, 1, 10)"
        " GROUP BY invoice_status ORDER BY invoices DESC, invoice_status",
        invdue_bounds).fetchall()
    invdue_rows = band_rows(invdue_source, key="invoice_status",
                            labels=("draft", "issued", "paid", "overdue", "void"),
                            ints=("invoices", "customers", "subtotal_cents", "tax_cents",
                                "total_cents", "paid_cents", "outstanding_cents",
                                "suspended_customers"))
    for invdue_entry in invdue_rows:
        invdue_entry["collection_permille"] = permille_of(
            as_int(invdue_entry, "paid_cents"), as_int(invdue_entry, "total_cents"))
        invdue_entry["tax_share_permille"] = permille_of(
            as_int(invdue_entry, "tax_cents"), as_int(invdue_entry, "total_cents"))
        invdue_entry["average_invoice_milli_cents"] = average_milli_or_zero(
            as_int(invdue_entry, "total_cents"), as_int(invdue_entry, "invoices"))
    return {
        "period": period_pair(invdue_start, invdue_end), "statuses": invdue_rows,
        **totals_of(invdue_rows, ("invoices", "total_cents", "paid_cents", "outstanding_cents")),
    }


def payment_customer_credit_band_status(conn: sqlite3.Connection,
                                        paycred_start: date, paycred_end: date) -> Record:
    """Payments by customer credit band and status in a period.

    Failure rates mean different things at different credit limits:
    expected at zero, alarming at the top. Credit bands carry full
    payment status so each rate is read against its own expectation.
    """
    paycred_bounds = period_bounds(paycred_start, paycred_end)
    paycred_source = conn.execute(
        "SELECT CASE WHEN pcc.credit_limit_cents <= 0 THEN 'zero' WHEN"
        " pcc.credit_limit_cents < 5000 THEN 'under_50' WHEN pcc.credit_limit_cents < 20000"
        " THEN '50_to_199' ELSE '200_plus' END AS credit_band,"
        " COUNT(DISTINCT pcc.id) AS customers,"
        " COUNT(pcp.id) AS payments,"
        " COALESCE(SUM(pcp.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(pcp.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(pcp.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(pcp.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(pcp.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT pcp.method) AS methods"
        " FROM customers pcc LEFT JOIN payments pcp ON pcp.customer_id = pcc.id AND"
        " pcp.received_at >= ? AND pcp.received_at < ?"
        " GROUP BY credit_band ORDER BY customers DESC, credit_band", paycred_bounds).fetchall()
    paycred_rows = band_rows(paycred_source, key="credit_band",
                             labels=("zero", "under_50", "50_to_199", "200_plus"),
                             ints=("customers", "payments", "completed", "failed", "refunded",
                                 "pending", "amount_cents", "methods"))
    for paycred_entry in paycred_rows:
        paycred_entry["completion_permille"] = permille_of(
            as_int(paycred_entry, "completed"), as_int(paycred_entry, "payments"))
        paycred_entry["failure_permille"] = permille_of(
            as_int(paycred_entry, "failed"), as_int(paycred_entry, "payments"))
        paycred_entry["payments_per_customer_milli"] = average_milli_or_zero(
            as_int(paycred_entry, "payments"), as_int(paycred_entry, "customers"))
    return {
        "period": period_pair(paycred_start, paycred_end), "bands": paycred_rows,
        **totals_of(paycred_rows, ("customers", "payments", "amount_cents")),
    }
