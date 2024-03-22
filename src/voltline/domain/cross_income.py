"""Cross-income reports: billing periods and partners."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_period_length_band_customers(conn: sqlite3.Connection,
                                         invlen_start: date, invlen_end: date) -> Record:
    """Invoices by billing period length band in a period.

    Weekly, monthly and quarterly invoices collect at different speeds
    and dispute for different reasons. Invoices by period length shows
    which billing rhythm the money actually follows.
    """
    invlen_bounds = period_bounds(invlen_start, invlen_end)
    invlen_source = conn.execute(
        "SELECT CASE WHEN julianday(ili.period_end) - julianday(ili.period_start) < 7 THEN"
        " 'under_1w' WHEN julianday(ili.period_end) - julianday(ili.period_start) < 31 THEN"
        " '1_to_4w' WHEN julianday(ili.period_end) - julianday(ili.period_start) < 92 THEN"
        " '1_to_3m' ELSE '3_plus_m' END AS period_length_band,"
        " COUNT(*) AS invoices,"
        " COUNT(DISTINCT ili.customer_id) AS customers,"
        " COALESCE(SUM(ili.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(ili.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(ili.total_cents - ili.paid_cents), 0) AS outstanding_cents,"
        " COALESCE(SUM(ili.status = 'issued'), 0) AS issued,"
        " COUNT(DISTINCT CASE WHEN ilc.status = 'suspended' THEN ilc.id END) AS"
        " suspended_customers"
        " FROM invoices ili JOIN customers ilc ON ilc.id = ili.customer_id"
        " WHERE ili.period_start >= substr(?, 1, 10) AND ili.period_start < substr(?, 1, 10)"
        " GROUP BY period_length_band ORDER BY invoices DESC, period_length_band",
        invlen_bounds).fetchall()
    invlen_rows = band_rows(invlen_source, key="period_length_band",
                            labels=("under_1w", "1_to_4w", "1_to_3m", "3_plus_m"),
                            ints=("invoices", "customers", "total_cents", "paid_cents",
                                "outstanding_cents", "issued", "suspended_customers"))
    for invlen_entry in invlen_rows:
        invlen_entry["collection_permille"] = permille_of(
            as_int(invlen_entry, "paid_cents"), as_int(invlen_entry, "total_cents"))
        invlen_entry["average_invoice_milli_cents"] = average_milli_or_zero(
            as_int(invlen_entry, "total_cents"), as_int(invlen_entry, "invoices"))
        invlen_entry["outstanding_share_permille"] = permille_of(
            as_int(invlen_entry, "outstanding_cents"), as_int(invlen_entry, "total_cents"))
    return {
        "period": period_pair(invlen_start, invlen_end), "bands": invlen_rows,
        **totals_of(invlen_rows, ("invoices", "total_cents", "outstanding_cents")),
    }


def payment_method_customer_status(conn: sqlite3.Connection,
                                   paymeth_start: date, paymeth_end: date) -> Record:
    """Payments by method with customer status split in a period.

    A failed card payment from an active driver is a retry; from a
    suspended account it is a pattern. Method rows carry the customer-
    status split beside outcomes.
    """
    paymeth_bounds = period_bounds(paymeth_start, paymeth_end)
    paymeth_source = conn.execute(
        "SELECT pmc.method AS method,"
        " COUNT(*) AS payments,"
        " COALESCE(SUM(pmc.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(pmc.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(pmc.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(pmc.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(pmc.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(CASE WHEN pmc.status = 'completed' THEN pmc.amount_cents END), 0) AS"
        " completed_cents,"
        " COUNT(DISTINCT pmc.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN pmcu.status = 'suspended' THEN pmcu.id END) AS"
        " suspended_customers,"
        " COALESCE(SUM(pmc.invoice_id IS NOT NULL), 0) AS linked"
        " FROM payments pmc JOIN customers pmcu ON pmcu.id = pmc.customer_id"
        " WHERE pmc.received_at >= ? AND pmc.received_at < ?"
        " GROUP BY method ORDER BY payments DESC, method", paymeth_bounds).fetchall()
    paymeth_rows = band_rows(paymeth_source, key="method",
                             labels=("card", "bank_transfer", "wallet", "cash"),
                             ints=("payments", "completed", "failed", "refunded", "pending",
                                 "amount_cents", "completed_cents", "customers",
                                 "suspended_customers", "linked"))
    for paymeth_entry in paymeth_rows:
        paymeth_entry["completion_permille"] = permille_of(
            as_int(paymeth_entry, "completed"), as_int(paymeth_entry, "payments"))
        paymeth_entry["failure_permille"] = permille_of(
            as_int(paymeth_entry, "failed"), as_int(paymeth_entry, "payments"))
        paymeth_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(paymeth_entry, "amount_cents"), as_int(paymeth_entry, "payments"))
    return {
        "period": period_pair(paymeth_start, paymeth_end), "methods": paymeth_rows,
        **totals_of(paymeth_rows, ("payments", "amount_cents", "completed_cents")),
    }


def settlement_due_band_partners(conn: sqlite3.Connection, today: date) -> Record:
    """Settlements by due band as of a date as of a date.

    Partner settlements age like invoices but with a relationship
    attached. Banding by time to due from a stated date, closed
    settlements apart, is the partner payment queue.
    """
    setdue_source = conn.execute(
        "SELECT CASE WHEN sdi.status IN ('paid', 'cancelled') THEN 'closed' WHEN sdi.due_on"
        " IS NULL THEN 'no_due_date' WHEN sdi.due_on < ? THEN 'overdue_by_date' WHEN"
        " sdi.due_on < date(?, '+14 days') THEN 'due_within_14' ELSE 'later' END AS due_band,"
        " COUNT(*) AS settlements,"
        " COUNT(DISTINCT sdi.roaming_partner_id) AS partners,"
        " COALESCE(SUM(sdi.gross_cents), 0) AS gross_cents,"
        " COALESCE(SUM(sdi.commission_cents), 0) AS commission_cents,"
        " COALESCE(SUM(sdi.net_cents), 0) AS net_cents,"
        " COALESCE(SUM(sdi.session_count), 0) AS session_count,"
        " COALESCE(SUM(sdi.status = 'disputed'), 0) AS disputed"
        " FROM settlements sdi"
        " GROUP BY due_band ORDER BY settlements DESC, due_band",
        (today.isoformat(), today.isoformat())).fetchall()
    setdue_rows = band_rows(setdue_source, key="due_band",
                            labels=("overdue_by_date", "due_within_14", "later", "closed",
                                "no_due_date"),
                            ints=("settlements", "partners", "gross_cents", "commission_cents",
                                "net_cents", "session_count", "disputed"))
    for setdue_entry in setdue_rows:
        setdue_entry["commission_permille"] = permille_of(
            as_int(setdue_entry, "commission_cents"), as_int(setdue_entry, "gross_cents"))
        setdue_entry["average_net_milli_cents"] = average_milli_or_zero(
            as_int(setdue_entry, "net_cents"), as_int(setdue_entry, "settlements"))
        setdue_entry["sessions_per_settlement_milli"] = average_milli_or_zero(
            as_int(setdue_entry, "session_count"), as_int(setdue_entry, "settlements"))
    return {
        "today": today.isoformat(), "bands": setdue_rows,
        **totals_of(setdue_rows, ("settlements", "gross_cents", "net_cents")),
    }


def customer_balance_band_payments(conn: sqlite3.Connection,
                                   balpay_start: date, balpay_end: date) -> Record:
    """Payments by customer balance band in a period.

    Payments from settled customers are prepayments or mistakes;
    payments from owing customers are collection. Balance bands
    separate the two so neither inflates the other's success rate.
    """
    balpay_bounds = period_bounds(balpay_start, balpay_end)
    balpay_source = conn.execute(
        "SELECT CASE WHEN bpc.balance_cents <= 0 THEN 'settled' WHEN bpc.balance_cents <"
        " 1000 THEN 'under_10' WHEN bpc.balance_cents < 10000 THEN '10_to_99' ELSE"
        " '100_plus' END AS balance_band,"
        " COUNT(DISTINCT bpc.id) AS customers,"
        " COUNT(bpp.id) AS payments,"
        " COALESCE(SUM(bpp.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(bpp.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(bpp.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(bpp.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(CASE WHEN bpp.status = 'completed' THEN bpp.amount_cents END), 0) AS"
        " completed_cents,"
        " COUNT(DISTINCT bpp.method) AS methods"
        " FROM customers bpc LEFT JOIN payments bpp ON bpp.customer_id = bpc.id AND"
        " bpp.received_at >= ? AND bpp.received_at < ?"
        " GROUP BY balance_band ORDER BY customers DESC, balance_band",
        balpay_bounds).fetchall()
    balpay_rows = band_rows(balpay_source, key="balance_band",
                            labels=("settled", "under_10", "10_to_99", "100_plus"),
                            ints=("customers", "payments", "completed", "failed", "refunded",
                                "amount_cents", "completed_cents", "methods"))
    for balpay_entry in balpay_rows:
        balpay_entry["completion_permille"] = permille_of(
            as_int(balpay_entry, "completed"), as_int(balpay_entry, "payments"))
        balpay_entry["failure_permille"] = permille_of(
            as_int(balpay_entry, "failed"), as_int(balpay_entry, "payments"))
        balpay_entry["payments_per_customer_milli"] = average_milli_or_zero(
            as_int(balpay_entry, "payments"), as_int(balpay_entry, "customers"))
    return {
        "period": period_pair(balpay_start, balpay_end), "bands": balpay_rows,
        **totals_of(balpay_rows, ("customers", "payments", "amount_cents", "completed_cents")),
    }


def roaming_partner_status_sessions(conn: sqlite3.Connection,
                                    partstat_start: date, partstat_end: date) -> Record:
    """Roaming sessions by current partner status in a period.

    Sessions sold through a partner since terminated are settlement
    arguments waiting to happen. Roaming sessions by current partner
    status sizes that argument before it starts.
    """
    partstat_bounds = period_bounds(partstat_start, partstat_end)
    partstat_source = conn.execute(
        "SELECT psr.status AS partner_status,"
        " COUNT(DISTINCT psr.id) AS partners,"
        " COUNT(pss.id) AS sessions,"
        " COALESCE(SUM(pss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(pss.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(pss.tax_cents), 0) AS tax_cents,"
        " COUNT(DISTINCT pss.connector_id) AS connectors,"
        " COUNT(DISTINCT pss.external_id) AS external_ids"
        " FROM roaming_partners psr LEFT JOIN sessions pss ON pss.roaming_partner_id ="
        " psr.id AND pss.status = 'completed' AND pss.ended_at >= ? AND pss.ended_at < ?"
        " GROUP BY partner_status ORDER BY partners DESC, partner_status",
        partstat_bounds).fetchall()
    partstat_total = sum(int(r["sessions"]) for r in partstat_source)
    partstat_rows = band_rows(partstat_source, key="partner_status",
                              labels=("active", "suspended", "terminated"),
                              ints=("partners", "sessions", "energy_mwh", "amount_cents",
                                  "tax_cents", "connectors", "external_ids"))
    for partstat_entry in partstat_rows:
        partstat_entry["session_share_permille"] = permille_of(
            as_int(partstat_entry, "sessions"), partstat_total)
        partstat_entry["sessions_per_partner_milli"] = average_milli_or_zero(
            as_int(partstat_entry, "sessions"), as_int(partstat_entry, "partners"))
        partstat_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(partstat_entry, "amount_cents"), as_int(partstat_entry, "sessions"))
    return {
        "period": period_pair(partstat_start, partstat_end), "statuses": partstat_rows,
        **totals_of(partstat_rows, ("partners", "sessions", "energy_mwh", "amount_cents")),
    }


def invoice_customer_credit_band(conn: sqlite3.Connection,
                                 credinv_start: date, credinv_end: date) -> Record:
    """Invoices by customer credit limit band in a period.

    Credit limit is agreed exposure; invoices against it show how much
    of that exposure is drawn. Invoice totals by credit band,
    customers with none included, keeps undrawn headroom in the same
    picture.
    """
    credinv_bounds = period_bounds(credinv_start, credinv_end)
    credinv_source = conn.execute(
        "SELECT CASE WHEN cic.credit_limit_cents <= 0 THEN 'zero' WHEN"
        " cic.credit_limit_cents < 5000 THEN 'under_50' WHEN cic.credit_limit_cents < 20000"
        " THEN '50_to_199' ELSE '200_plus' END AS credit_band,"
        " COUNT(DISTINCT cic.id) AS customers,"
        " COUNT(cii.id) AS invoices,"
        " COALESCE(SUM(cii.status = 'issued'), 0) AS issued,"
        " COALESCE(SUM(cii.status = 'paid'), 0) AS paid_invoices,"
        " COALESCE(SUM(cii.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(cii.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(cii.total_cents - cii.paid_cents), 0) AS outstanding_cents"
        " FROM customers cic LEFT JOIN invoices cii ON cii.customer_id = cic.id AND"
        " cii.period_start >= substr(?, 1, 10) AND cii.period_start < substr(?, 1, 10)"
        " GROUP BY credit_band ORDER BY customers DESC, credit_band", credinv_bounds).fetchall()
    credinv_rows = band_rows(credinv_source, key="credit_band",
                             labels=("zero", "under_50", "50_to_199", "200_plus"),
                             ints=("customers", "invoices", "issued", "paid_invoices",
                                 "total_cents", "paid_cents", "outstanding_cents"))
    for credinv_entry in credinv_rows:
        credinv_entry["collection_permille"] = permille_of(
            as_int(credinv_entry, "paid_cents"), as_int(credinv_entry, "total_cents"))
        credinv_entry["invoices_per_customer_milli"] = average_milli_or_zero(
            as_int(credinv_entry, "invoices"), as_int(credinv_entry, "customers"))
        credinv_entry["average_invoice_milli_cents"] = average_milli_or_zero(
            as_int(credinv_entry, "total_cents"), as_int(credinv_entry, "invoices"))
    return {
        "period": period_pair(credinv_start, credinv_end), "bands": credinv_rows,
        **totals_of(credinv_rows, ("customers", "invoices", "total_cents", "outstanding_cents")),
    }
