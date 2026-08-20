"""Cross-billing reports: invoices, payments and settlements joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    BALANCE_BANDS,
    COLLECTION_RATE,
    DAY_PARTS,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    band_report,
    period_bands,
    period_labels,
)
from voltline.specs_finance import INVOICE_STATUSES, PAYMENT_METHODS
from voltline.specs_operations import PARTNER_STATUSES
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.specs_pricing import TARIFF_STATUSES
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_status_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by linked invoice status in a period.

    Payment method mix says how money arrived; this says what it was
    paying for. A refund against an issued invoice and a refund with
    no invoice at all are different operational problems, so unlinked
    payments keep their own row instead of being folded into a status
    they never had.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(iv.status, 'unlinked') AS invoice_status, "
        "COUNT(*) AS payments, COALESCE(SUM(py.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(py.status = 'failed'), 0) AS failed, COALESCE(SUM(py.status = "
        "'refunded'), 0) AS refunded, COALESCE(SUM(CASE WHEN py.status = 'completed' THEN "
        "py.amount_cents END), 0) AS completed_cents, COALESCE(SUM(CASE WHEN py.status = "
        "'refunded' THEN py.amount_cents END), 0) AS refunded_cents, COUNT(DISTINCT "
        "py.customer_id) AS customers, COUNT(DISTINCT py.invoice_id) AS invoices FROM "
        "payments py LEFT JOIN invoices iv ON iv.id = py.invoice_id WHERE py.received_at >= "
        "? AND py.received_at < ? GROUP BY invoice_status ORDER BY payments DESC, "
        "invoice_status",
        start,
        end,
        rows_key="statuses",
        strs=("invoice_status",),
        ints=(
            "payments",
            "completed",
            "failed",
            "refunded",
            "completed_cents",
            "refunded_cents",
            "customers",
            "invoices",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "payments"),
            ("refund_permille", "permille", "refunded", "payments"),
            ("average_completed_milli_cents", "avg_milli", "completed_cents", "completed"),
        ),
        totals=("payments", "completed_cents", "refunded_cents"),
    )


def payment_method_invoice_linkage(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice linkage of payments by method in a period.

    Unlinked money has to be reconciled by hand, and the method that
    produces it is usually one integration or one till habit. Counting
    linkage by method points at the source; a single unlinked total
    would only say the pile exists.
    """
    return period_bands(
        conn,
        "SELECT py.method AS method, COUNT(*) AS payments, "
        "COALESCE(SUM(py.invoice_id IS NOT NULL), 0) AS linked, COALESCE(SUM(py.invoice_id "
        "IS NULL), 0) AS unlinked, COALESCE(SUM(py.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(py.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "py.status = 'completed' THEN py.amount_cents END), 0) AS completed_cents, "
        "COUNT(DISTINCT py.customer_id) AS customers, COUNT(DISTINCT py.invoice_id) AS "
        "invoices FROM payments py WHERE py.received_at >= ? AND py.received_at < ? GROUP "
        "BY method ORDER BY payments DESC, method",
        start,
        end,
        rows_key="methods",
        key="method",
        labels=PAYMENT_METHODS,
        ints=(
            "payments",
            "linked",
            "unlinked",
            "failed",
            "amount_cents",
            "completed_cents",
            "customers",
            "invoices",
        ),
        derived=(
            ("linked_permille", "permille", "linked", "payments"),
            ("failure_permille", "permille", "failed", "payments"),
            ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments"),
        ),
        totals=("payments", "linked", "unlinked", "amount_cents"),
    )


def customer_status_invoices(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by customer account status in a period.

    Outstanding money owed by an active driver and money owed by a
    suspended account need different handling: one is normal credit,
    the other is already a collections case. Splitting the invoice
    book by account status keeps the suspended share visible instead
    of averaging it away.
    """
    return period_bands(
        conn,
        "SELECT cu.status AS customer_status, COUNT(DISTINCT cu.id) AS "
        "customers, COUNT(iv.id) AS invoices, COALESCE(SUM(iv.status = 'issued'), 0) AS "
        "issued, COALESCE(SUM(iv.status = 'paid'), 0) AS paid_invoices, "
        "COALESCE(SUM(iv.status = 'overdue'), 0) AS overdue, COALESCE(SUM(iv.total_cents), "
        "0) AS total_cents, COALESCE(SUM(iv.paid_cents), 0) AS paid_cents, "
        "COALESCE(SUM(iv.total_cents - iv.paid_cents), 0) AS outstanding_cents FROM "
        "customers cu LEFT JOIN invoices iv ON iv.customer_id = cu.id AND iv.period_start "
        ">= substr(?, 1, 10) AND iv.period_start < substr(?, 1, 10) GROUP BY "
        "customer_status ORDER BY customers DESC, customer_status",
        start,
        end,
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        ints=(
            "customers",
            "invoices",
            "issued",
            "paid_invoices",
            "overdue",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
        ),
        derived=(
            COLLECTION_RATE,
            ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
            ("invoices_per_customer_milli", "avg_milli", "invoices", "customers"),
        ),
        totals=("invoices", "total_cents", "outstanding_cents"),
    )


def partner_status_settlements(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlements by roaming partner status in a period.

    A settlement owed to a suspended partner is a negotiation, not a
    payment run. Grouping settlement money by partner status shows how
    much of the book sits with partners who can no longer send
    sessions, which a status-blind total would present as ordinary
    payable.
    """
    return period_bands(
        conn,
        "SELECT rp.status AS partner_status, COUNT(DISTINCT rp.id) AS "
        "partners, COUNT(st.id) AS settlements, COALESCE(SUM(st.status = 'draft'), 0) AS "
        "draft, COALESCE(SUM(st.status = 'issued'), 0) AS issued, COALESCE(SUM(st.status = "
        "'paid'), 0) AS paid, COALESCE(SUM(st.status = 'disputed'), 0) AS disputed, "
        "COALESCE(SUM(st.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(st.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(st.net_cents), 0) AS net_cents, COALESCE(SUM(st.session_count), 0) AS "
        "session_count FROM roaming_partners rp LEFT JOIN settlements st ON "
        "st.roaming_partner_id = rp.id AND st.period_start >= substr(?, 1, 10) AND "
        "st.period_start < substr(?, 1, 10) GROUP BY partner_status ORDER BY partners DESC, "
        "partner_status",
        start,
        end,
        rows_key="statuses",
        key="partner_status",
        labels=PARTNER_STATUSES,
        ints=(
            "partners",
            "settlements",
            "draft",
            "issued",
            "paid",
            "disputed",
            "gross_cents",
            "commission_cents",
            "net_cents",
            "session_count",
        ),
        derived=(
            ("commission_permille", "permille", "commission_cents", "gross_cents"),
            ("average_net_milli_cents", "avg_milli", "net_cents", "settlements"),
            ("settlements_per_partner_milli", "avg_milli", "settlements", "partners"),
        ),
        totals=("settlements", "gross_cents", "net_cents"),
    )


def tariff_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff status in a period.

    Sessions priced on a retired tariff mean a connector or an
    integration still points at dead pricing. Counting completed
    sessions by tariff status turns that leak into a number with money
    attached, instead of leaving it to be spotted in a tariff list.
    """
    return period_bands(
        conn,
        "SELECT tf.status AS tariff_status, COUNT(DISTINCT tf.id) AS "
        "tariffs, COUNT(ss.id) AS sessions, COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(ss.amount_cents), 0) AS amount_cents, COALESCE(SUM(ss.tax_cents), 0) "
        "AS tax_cents, COALESCE(SUM(ss.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "ss.customer_id) AS customers, COUNT(DISTINCT ss.connector_id) AS connectors FROM "
        "tariffs tf LEFT JOIN sessions ss ON ss.tariff_id = tf.id AND ss.status = "
        "'completed' AND ss.ended_at >= ? AND ss.ended_at < ? GROUP BY tariff_status ORDER "
        "BY tariffs DESC, tariff_status",
        start,
        end,
        rows_key="statuses",
        key="tariff_status",
        labels=TARIFF_STATUSES,
        ints=(
            "tariffs",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "customers",
            "connectors",
        ),
        derived=(SESSION_SHARE, SESSION_AMOUNT_AVERAGE, SESSION_ENERGY_AVERAGE),
        totals=("sessions", "energy_mwh", "amount_cents"),
    )


def customer_balance_band_invoices(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by customer balance band in a period.

    A customer can hold an issued invoice and a zero balance at once
    when payments were never linked, and that mismatch is where
    reconciliation breaks. Banding invoices by the customer's current
    balance puts settled accounts with open paper in their own row.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cu.balance_cents <= 0 THEN 'settled' WHEN "
        "cu.balance_cents < 1000 THEN 'under_10' WHEN cu.balance_cents < 10000 THEN "
        "'10_to_99' ELSE '100_plus' END AS balance_band, COUNT(DISTINCT cu.id) AS "
        "customers, COUNT(iv.id) AS invoices, COALESCE(SUM(iv.status = 'issued'), 0) AS "
        "issued, COALESCE(SUM(iv.status = 'paid'), 0) AS paid_invoices, "
        "COALESCE(SUM(iv.total_cents), 0) AS total_cents, COALESCE(SUM(iv.paid_cents), 0) "
        "AS paid_cents, COALESCE(SUM(iv.total_cents - iv.paid_cents), 0) AS "
        "outstanding_cents FROM customers cu LEFT JOIN invoices iv ON iv.customer_id = "
        "cu.id AND iv.period_start >= substr(?, 1, 10) AND iv.period_start < substr(?, 1, "
        "10) GROUP BY balance_band ORDER BY customers DESC, balance_band",
        start,
        end,
        rows_key="bands",
        key="balance_band",
        labels=BALANCE_BANDS,
        ints=(
            "customers",
            "invoices",
            "issued",
            "paid_invoices",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
        ),
        derived=(
            COLLECTION_RATE,
            ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
            ("outstanding_share_permille", "permille", "outstanding_cents", "total_cents"),
        ),
        totals=("customers", "invoices", "total_cents", "paid_cents"),
    )


def invoice_coverage_band_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by paid-coverage band with period payments in a period.

    Partially paid invoices are where allocation disputes live: the
    customer paid something, the book still shows a remainder, and a
    failed retry often sits beside the part payment. Banding by how
    much of the total is covered, with the period's payment attempts
    pre-aggregated per invoice so invoice money is never multiplied
    by attempt count, separates that queue from untouched and settled
    paper.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN cvi.total_cents <= 0 THEN 'zero_total' WHEN "
        "cvi.paid_cents <= 0 THEN 'unpaid' WHEN cvi.paid_cents < cvi.total_cents THEN "
        "'partial' ELSE 'settled_in_full' END AS coverage_band, COUNT(*) AS invoices, "
        "COUNT(DISTINCT cvi.customer_id) AS customers, COALESCE(SUM(cvi.total_cents), 0) AS "
        "total_cents, COALESCE(SUM(cvi.paid_cents), 0) AS paid_cents, "
        "COALESCE(SUM(cvp.payments), 0) AS payments, COALESCE(SUM(cvp.completed_payments), "
        "0) AS completed_payments, COALESCE(SUM(cvp.failed_payments), 0) AS "
        "failed_payments, COALESCE(SUM(cvp.completed_cents), 0) AS completed_cents, "
        "COALESCE(SUM(cvp.refunded_cents), 0) AS refunded_cents FROM invoices cvi LEFT JOIN "
        "(SELECT invoice_id, COUNT(*) AS payments, SUM(status = 'completed') AS "
        "completed_payments, SUM(status = 'failed') AS failed_payments, SUM(CASE WHEN "
        "status = 'completed' THEN amount_cents END) AS completed_cents, SUM(CASE WHEN "
        "status = 'refunded' THEN amount_cents END) AS refunded_cents FROM payments WHERE "
        "invoice_id IS NOT NULL AND received_at >= ? AND received_at < ? GROUP BY "
        "invoice_id) cvp ON cvp.invoice_id = cvi.id WHERE cvi.period_start >= substr(?, 1, "
        "10) AND cvi.period_start < substr(?, 1, 10) GROUP BY coverage_band ORDER BY "
        "invoices DESC, coverage_band",
        2 * period_bounds(start, end),
        rows_key="bands",
        key="coverage_band",
        labels=("zero_total", "unpaid", "partial", "settled_in_full"),
        ints=(
            "invoices",
            "customers",
            "total_cents",
            "paid_cents",
            "payments",
            "completed_payments",
            "failed_payments",
            "completed_cents",
            "refunded_cents",
        ),
        derived=(
            COLLECTION_RATE,
            ("failure_permille", "permille", "failed_payments", "payments"),
            ("completed_per_invoice_milli", "avg_milli", "completed_payments", "invoices"),
        ),
        totals=("invoices", "total_cents", "payments", "completed_cents"),
        period=(start, end),
    )


def payment_size_band_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by amount size band with invoice linkage in a period.

    A failed micro payment is a card retry; a refunded large payment
    is a finance event. Size bands keep those apart and show whether
    big money is the money that arrives unlinked or lands on overdue
    invoices, which a method or status split cannot see.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN szp.amount_cents < 500 THEN 'micro_under_5' "
        "WHEN szp.amount_cents < 2000 THEN 'small_5_to_19' WHEN szp.amount_cents < 10000 "
        "THEN 'medium_20_to_99' ELSE 'large_100_plus' END AS size_band, COUNT(*) AS "
        "payments, COALESCE(SUM(szp.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(szp.status = 'failed'), 0) AS failed, COALESCE(SUM(szp.status = "
        "'refunded'), 0) AS refunded, COALESCE(SUM(szp.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(szp.invoice_id IS NOT NULL), 0) AS linked, "
        "COALESCE(SUM(szi.status = 'overdue'), 0) AS overdue_linked, COUNT(DISTINCT "
        "szp.customer_id) AS customers, COUNT(DISTINCT szp.method) AS methods FROM "
        "payments szp LEFT JOIN invoices szi ON szi.id = szp.invoice_id WHERE "
        "szp.received_at >= ? AND szp.received_at < ? GROUP BY size_band ORDER BY payments "
        "DESC, size_band",
        start,
        end,
        rows_key="bands",
        key="size_band",
        labels=("micro_under_5", "small_5_to_19", "medium_20_to_99", "large_100_plus"),
        ints=(
            "payments",
            "completed",
            "failed",
            "refunded",
            "amount_cents",
            "linked",
            "overdue_linked",
            "customers",
            "methods",
        ),
        derived=(
            ("linked_permille", "permille", "linked", "payments"),
            ("overdue_link_permille", "permille", "overdue_linked", "linked"),
            ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments"),
        ),
        totals=("payments", "amount_cents", "linked"),
    )


def partner_currency_settlement_book(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement book by partner settlement currency in a period.

    Currency rows in the session reports size exposure; this sizes
    what is actually owed in each currency and how much of it is
    disputed or sits with suspended partners. Treasury pays from
    this book, not from session volume, so partners with no
    settlement in the period still appear in their currency row.
    """
    return period_labels(
        conn,
        "SELECT pcb.settlement_currency AS settlement_currency, "
        "COUNT(DISTINCT pcb.id) AS partners, COUNT(DISTINCT CASE WHEN pcb.status = "
        "'active' THEN pcb.id END) AS active_partners, COUNT(DISTINCT CASE WHEN "
        "pcb.status = 'suspended' THEN pcb.id END) AS suspended_partners, COUNT(pcs.id) AS "
        "settlements, COALESCE(SUM(pcs.status = 'disputed'), 0) AS disputed, "
        "COALESCE(SUM(pcs.status = 'paid'), 0) AS paid_settlements, "
        "COALESCE(SUM(pcs.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(pcs.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(pcs.net_cents), 0) AS net_cents, COALESCE(SUM(pcs.session_count), 0) "
        "AS session_count FROM roaming_partners pcb LEFT JOIN settlements pcs ON "
        "pcs.roaming_partner_id = pcb.id AND pcs.period_start >= substr(?, 1, 10) AND "
        "pcs.period_start < substr(?, 1, 10) GROUP BY settlement_currency ORDER BY "
        "partners DESC, settlement_currency",
        start,
        end,
        rows_key="currencies",
        strs=("settlement_currency",),
        ints=(
            "partners",
            "active_partners",
            "suspended_partners",
            "settlements",
            "disputed",
            "paid_settlements",
            "gross_cents",
            "commission_cents",
            "net_cents",
            "session_count",
        ),
        derived=(
            ("commission_permille", "permille", "commission_cents", "gross_cents"),
            ("disputed_permille", "permille", "disputed", "settlements"),
            ("net_per_session_milli_cents", "avg_milli", "net_cents", "session_count"),
        ),
        totals=("partners", "settlements", "net_cents"),
    )


def invoice_status_session_energy(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Claimed session energy by invoice status in a period.

    An invoice total is only as good as the sessions stamped onto it.
    Joining each invoice to its claimed completed sessions, aggregated
    per invoice first so totals are counted once, shows whether draft
    or overdue paper carries the same energy and amount per invoice
    as paid paper, or whether thin invoices are the ones stalling.
    """
    return period_bands(
        conn,
        "SELECT isi.status AS invoice_status, COUNT(*) AS invoices, "
        "COUNT(DISTINCT isi.customer_id) AS customers, COALESCE(SUM(iss.sessions), 0) AS "
        "sessions, COALESCE(SUM(iss.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(iss.session_amount_cents), 0) AS session_amount_cents, "
        "COALESCE(SUM(iss.idle_minutes), 0) AS idle_minutes, COALESCE(SUM(isi.total_cents), "
        "0) AS total_cents, COALESCE(SUM(isi.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(isi.paid_cents), 0) AS paid_cents FROM invoices isi LEFT JOIN "
        "(SELECT invoice_id, COUNT(*) AS sessions, SUM(energy_mwh) AS energy_mwh, "
        "SUM(amount_cents) AS session_amount_cents, SUM(idle_minutes) AS idle_minutes FROM "
        "sessions WHERE invoice_id IS NOT NULL AND status = 'completed' GROUP BY "
        "invoice_id) iss ON iss.invoice_id = isi.id WHERE isi.period_start >= substr(?, 1, "
        "10) AND isi.period_start < substr(?, 1, 10) GROUP BY invoice_status ORDER BY "
        "invoices DESC, invoice_status",
        start,
        end,
        rows_key="statuses",
        key="invoice_status",
        labels=INVOICE_STATUSES,
        ints=(
            "invoices",
            "customers",
            "sessions",
            "energy_mwh",
            "session_amount_cents",
            "idle_minutes",
            "total_cents",
            "tax_cents",
            "paid_cents",
        ),
        derived=(
            ("amount_coverage_permille", "permille", "session_amount_cents", "total_cents"),
            ("sessions_per_invoice_milli", "avg_milli", "sessions", "invoices"),
            SESSION_ENERGY_AVERAGE,
        ),
        totals=("invoices", "sessions", "total_cents", "session_amount_cents"),
    )


def settlement_net_band_partner_health(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlements by net payout band with partner health in a period.

    Small net settlements cost as much to process as large ones, and
    a disputed small payout to a suspended partner should not queue
    beside a clean large one. Net bands carry the dispute and
    suspended-partner split so the payment run can be ordered by
    value and risk together; a non-positive net is its own alarm.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN nbh.net_cents <= 0 THEN 'non_positive' WHEN "
        "nbh.net_cents < 1000 THEN 'under_10' WHEN nbh.net_cents < 2000 THEN '10_to_19' "
        "ELSE '20_plus' END AS net_band, COUNT(*) AS settlements, COUNT(DISTINCT "
        "nbh.roaming_partner_id) AS partners, COUNT(DISTINCT CASE WHEN nbr.status = "
        "'suspended' THEN nbr.id END) AS suspended_partners, COALESCE(SUM(nbh.status = "
        "'disputed'), 0) AS disputed, COALESCE(SUM(nbh.status = 'paid'), 0) AS "
        "paid_settlements, COALESCE(SUM(nbh.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(nbh.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(nbh.net_cents), 0) AS net_cents, COALESCE(SUM(nbh.session_count), 0) "
        "AS session_count FROM settlements nbh JOIN roaming_partners nbr ON nbr.id = "
        "nbh.roaming_partner_id WHERE nbh.period_start >= substr(?, 1, 10) AND "
        "nbh.period_start < substr(?, 1, 10) GROUP BY net_band ORDER BY settlements DESC, "
        "net_band",
        start,
        end,
        rows_key="bands",
        key="net_band",
        labels=("non_positive", "under_10", "10_to_19", "20_plus"),
        ints=(
            "settlements",
            "partners",
            "suspended_partners",
            "disputed",
            "paid_settlements",
            "gross_cents",
            "commission_cents",
            "net_cents",
            "session_count",
        ),
        derived=(
            ("disputed_permille", "permille", "disputed", "settlements"),
            ("suspended_partner_permille", "permille", "suspended_partners", "partners"),
            ("gross_per_session_milli_cents", "avg_milli", "gross_cents", "session_count"),
        ),
        totals=("settlements", "net_cents", "session_count"),
    )


def payment_daypart_invoice_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by received day-part with linkage outcomes in a period.

    Overnight payments are mostly automated retries and direct
    debits; afternoon refunds are mostly a person at a desk. Day-part
    rows with failure, refund and invoice-linkage splits show which
    hours produce money that still needs reconciling by hand.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN CAST(strftime('%H', dpp.received_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', dpp.received_at) AS INTEGER) < "
        "12 THEN 'morning' WHEN CAST(strftime('%H', dpp.received_at) AS INTEGER) < 18 THEN "
        "'afternoon' ELSE 'evening' END AS daypart, COUNT(*) AS payments, "
        "COALESCE(SUM(dpp.status = 'completed'), 0) AS completed, COALESCE(SUM(dpp.status "
        "= 'failed'), 0) AS failed, COALESCE(SUM(dpp.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(dpp.amount_cents), 0) AS amount_cents, COALESCE(SUM(dpp.invoice_id "
        "IS NOT NULL), 0) AS linked, COALESCE(SUM(dpi.status = 'overdue'), 0) AS "
        "overdue_linked, COUNT(DISTINCT dpp.customer_id) AS customers, COUNT(DISTINCT CASE "
        "WHEN dpc.status = 'suspended' THEN dpc.id END) AS suspended_customers FROM "
        "payments dpp JOIN customers dpc ON dpc.id = dpp.customer_id LEFT JOIN invoices "
        "dpi ON dpi.id = dpp.invoice_id WHERE dpp.received_at >= ? AND dpp.received_at < ? "
        "GROUP BY daypart ORDER BY payments DESC, daypart",
        start,
        end,
        rows_key="dayparts",
        key="daypart",
        labels=DAY_PARTS,
        ints=(
            "payments",
            "completed",
            "failed",
            "refunded",
            "amount_cents",
            "linked",
            "overdue_linked",
            "customers",
            "suspended_customers",
        ),
        derived=(
            ("failure_permille", "permille", "failed", "payments"),
            ("refund_permille", "permille", "refunded", "payments"),
            ("linked_permille", "permille", "linked", "payments"),
        ),
        totals=("payments", "amount_cents", "linked"),
    )
