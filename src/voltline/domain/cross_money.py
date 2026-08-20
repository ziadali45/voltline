"""Cross-money reports: billing joined to accounts."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CREDIT_BANDS,
    DUE_BANDS,
    SESSION_AMOUNT_AVERAGE,
    SESSION_SHARE,
    band_report,
    period_bands,
    period_labels,
)
from voltline.specs_adjustments import CREDIT_STATUSES, REFUND_STATUSES
from voltline.specs_debt import CASE_STATUSES, INSTALMENT_STATUSES
from voltline.specs_disputes import DISPUTE_STATUSES
from voltline.specs_finance import (
    INVOICE_STATUSES,
    PAYMENT_STATUSES,
    SETTLEMENT_STATUSES,
)
from voltline.specs_giftcard import CARD_STATUSES
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_status_customer_balance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by status with customer balance split in a period.

    An issued invoice for a customer already in credit is a different
    problem from one for a customer owing money. Status rows carry the
    balance split so collection effort lands on the second kind.
    """
    return period_bands(
        conn,
        "SELECT ibi.status AS invoice_status, COUNT(*) AS invoices, "
        "COUNT(DISTINCT ibi.customer_id) AS customers, COALESCE(SUM(ibi.total_cents), 0) AS "
        "total_cents, COALESCE(SUM(ibi.paid_cents), 0) AS paid_cents, "
        "COALESCE(SUM(ibi.total_cents - ibi.paid_cents), 0) AS outstanding_cents, "
        "COUNT(DISTINCT CASE WHEN ibc.balance_cents > 0 THEN ibc.id END) AS "
        "owing_customers, COUNT(DISTINCT CASE WHEN ibc.status = 'suspended' THEN ibc.id "
        "END) AS suspended_customers FROM invoices ibi JOIN customers ibc ON ibc.id = "
        "ibi.customer_id WHERE ibi.period_start >= substr(?, 1, 10) AND ibi.period_start < "
        "substr(?, 1, 10) GROUP BY invoice_status ORDER BY invoices DESC, invoice_status",
        start,
        end,
        rows_key="statuses",
        key="invoice_status",
        labels=INVOICE_STATUSES,
        ints=(
            "invoices",
            "customers",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
            "owing_customers",
            "suspended_customers",
        ),
        derived=(
            ("collection_permille", "permille", "paid_cents", "total_cents"),
            ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
            ("outstanding_share_permille", "permille", "outstanding_cents", "total_cents"),
        ),
        totals=("invoices", "total_cents", "paid_cents", "outstanding_cents"),
    )


def payment_status_method_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by status with method and linkage split in a period.

    Pending money, failed money and refunded money each need a
    different next step. Status rows carry method spread and invoice
    linkage so the step can be chosen without opening the payment
    list.
    """
    return period_bands(
        conn,
        "SELECT psp.status AS payment_status, COUNT(*) AS payments, "
        "COALESCE(SUM(psp.amount_cents), 0) AS amount_cents, COUNT(DISTINCT "
        "psp.customer_id) AS customers, COUNT(DISTINCT psp.method) AS methods, "
        "COALESCE(SUM(psp.invoice_id IS NOT NULL), 0) AS linked, "
        "COALESCE(SUM(psp.invoice_id IS NULL), 0) AS unlinked, COUNT(DISTINCT "
        "psp.invoice_id) AS invoices, COALESCE(SUM(psp.method = 'card'), 0) AS card_count "
        "FROM payments psp WHERE psp.received_at >= ? AND psp.received_at < ? GROUP BY "
        "payment_status ORDER BY payments DESC, payment_status",
        start,
        end,
        rows_key="statuses",
        key="payment_status",
        labels=PAYMENT_STATUSES,
        ints=(
            "payments",
            "amount_cents",
            "customers",
            "methods",
            "linked",
            "unlinked",
            "invoices",
            "card_count",
        ),
        derived=(
            ("linked_permille", "permille", "linked", "payments"),
            ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments"),
            ("card_permille", "permille", "card_count", "payments"),
        ),
        totals=("payments", "amount_cents", "linked", "unlinked"),
    )


def settlement_status_partner_commission(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Settlements by status with partner commission spread in a period.

    A disputed settlement at high commission is worth a phone call; a
    draft at low commission is paperwork. Status rows carry money and
    the commission spread of the partners inside each status.
    """
    return period_bands(
        conn,
        "SELECT sss.status AS settlement_status, COUNT(*) AS "
        "settlements, COUNT(DISTINCT sss.roaming_partner_id) AS partners, "
        "COALESCE(SUM(sss.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(sss.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(sss.net_cents), 0) AS net_cents, COALESCE(SUM(sss.session_count), 0) "
        "AS session_count, COALESCE(MAX(ssr.commission_bps), 0) AS max_commission_bps, "
        "COALESCE(MIN(ssr.commission_bps), 0) AS min_commission_bps FROM settlements sss "
        "JOIN roaming_partners ssr ON ssr.id = sss.roaming_partner_id WHERE "
        "sss.period_start >= substr(?, 1, 10) AND sss.period_start < substr(?, 1, 10) GROUP "
        "BY settlement_status ORDER BY settlements DESC, settlement_status",
        start,
        end,
        rows_key="statuses",
        key="settlement_status",
        labels=SETTLEMENT_STATUSES,
        ints=(
            "settlements",
            "partners",
            "gross_cents",
            "commission_cents",
            "net_cents",
            "session_count",
            "max_commission_bps",
            "min_commission_bps",
        ),
        derived=(
            ("commission_permille", "permille", "commission_cents", "gross_cents"),
            ("average_net_milli_cents", "avg_milli", "net_cents", "settlements"),
            ("sessions_per_settlement_milli", "avg_milli", "session_count", "settlements"),
        ),
        totals=("settlements", "gross_cents", "net_cents"),
    )


def customer_credit_limit_band_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by customer credit limit band in a period.

    Payment failure from a high-limit account is a warning; from a
    zero-limit account it is expected. Payments by credit band,
    customers with none included, keeps the warning visible.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cpc.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "cpc.credit_limit_cents < 5000 THEN 'under_50' WHEN cpc.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT cpc.id) AS "
        "customers, COUNT(cpp.id) AS payments, COALESCE(SUM(cpp.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(cpp.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(cpp.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(cpp.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "cpp.status = 'completed' THEN cpp.amount_cents END), 0) AS completed_cents, "
        "COUNT(DISTINCT cpp.method) AS methods FROM customers cpc LEFT JOIN payments cpp ON "
        "cpp.customer_id = cpc.id AND cpp.received_at >= ? AND cpp.received_at < ? GROUP BY "
        "credit_band ORDER BY customers DESC, credit_band",
        start,
        end,
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        ints=(
            "customers",
            "payments",
            "completed",
            "failed",
            "refunded",
            "amount_cents",
            "completed_cents",
            "methods",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "payments"),
            ("failure_permille", "permille", "failed", "payments"),
            ("payments_per_customer_milli", "avg_milli", "payments", "customers"),
        ),
        totals=("customers", "payments", "amount_cents", "completed_cents"),
    )


def invoice_due_band_customers(conn: sqlite3.Connection, today: date) -> Record:
    """Invoices by due band as of a date as of a date.

    Due dates only matter against today: the same invoice is routine a
    month out and urgent a day past. Banding open invoices by time to
    due from a stated date, closed invoices apart, is the collections
    queue.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN dbi.status IN ('paid', 'void') THEN 'closed' "
        "WHEN dbi.due_on IS NULL THEN 'no_due_date' WHEN dbi.due_on < ? THEN "
        "'overdue_by_date' WHEN dbi.due_on < date(?, '+14 days') THEN 'due_within_14' ELSE "
        "'later' END AS due_band, COUNT(*) AS invoices, COUNT(DISTINCT dbi.customer_id) AS "
        "customers, COALESCE(SUM(dbi.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(dbi.paid_cents), 0) AS paid_cents, COALESCE(SUM(dbi.total_cents - "
        "dbi.paid_cents), 0) AS outstanding_cents, COUNT(DISTINCT CASE WHEN dbc.status = "
        "'suspended' THEN dbc.id END) AS suspended_customers FROM invoices dbi JOIN "
        "customers dbc ON dbc.id = dbi.customer_id GROUP BY due_band ORDER BY invoices "
        "DESC, due_band",
        (2 * (today.isoformat(),)),
        rows_key="bands",
        key="due_band",
        labels=DUE_BANDS,
        ints=(
            "invoices",
            "customers",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
            "suspended_customers",
        ),
        derived=(
            ("collection_permille", "permille", "paid_cents", "total_cents"),
            ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
            ("outstanding_share_permille", "permille", "outstanding_cents", "total_cents"),
        ),
        totals=("invoices", "total_cents", "outstanding_cents"),
        today=today,
    )


def roaming_partner_currency_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Roaming sessions by partner settlement currency in a period.

    Settlement currency is where exchange risk sits, and session
    volume says how much risk each currency carries. Roaming sessions
    by partner currency, partners with none included, sizes that
    exposure.
    """
    return period_labels(
        conn,
        "SELECT pcr.settlement_currency AS settlement_currency, "
        "COUNT(DISTINCT pcr.id) AS partners, COUNT(pcs.id) AS sessions, "
        "COALESCE(SUM(pcs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(pcs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(pcs.tax_cents), 0) AS tax_cents, COUNT(DISTINCT "
        "pcs.connector_id) AS connectors, COUNT(DISTINCT pcs.external_id) AS external_ids "
        "FROM roaming_partners pcr LEFT JOIN sessions pcs ON pcs.roaming_partner_id = "
        "pcr.id AND pcs.status = 'completed' AND pcs.ended_at >= ? AND pcs.ended_at < ? "
        "GROUP BY settlement_currency ORDER BY partners DESC, settlement_currency",
        start,
        end,
        rows_key="currencies",
        strs=("settlement_currency",),
        ints=(
            "partners",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "connectors",
            "external_ids",
        ),
        derived=(
            SESSION_SHARE,
            ("sessions_per_partner_milli", "avg_milli", "sessions", "partners"),
            SESSION_AMOUNT_AVERAGE,
        ),
        totals=("partners", "sessions", "energy_mwh", "amount_cents"),
    )


def debt_case_status_customer_book(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Debt cases by status against the owing customer in a period.

    A written-off case is a closed loss and a legal case is a cost
    centre; neither belongs in the same chase queue as an open one.
    Status rows carry the balance at stake, what has been recovered
    against it, and how much sits with suspended accounts.
    """
    return period_bands(
        conn,
        "SELECT dcs.status AS case_status, COUNT(*) AS cases, "
        "COUNT(DISTINCT dcs.customer_id) AS customers, COALESCE(SUM(dcs.balance_cents), 0) "
        "AS balance_cents, COALESCE(SUM(dcs.recovered_cents), 0) AS recovered_cents, "
        "COALESCE(SUM(dcs.closed_on IS NULL), 0) AS unclosed_cases, COUNT(DISTINCT CASE "
        "WHEN dcu.status = 'suspended' THEN dcu.id END) AS suspended_customers FROM "
        "debt_cases dcs JOIN customers dcu ON dcu.id = dcs.customer_id WHERE "
        "dcs.opened_on >= substr(?, 1, 10) AND dcs.opened_on < substr(?, 1, 10) GROUP BY "
        "case_status ORDER BY cases DESC, case_status",
        start,
        end,
        rows_key="statuses",
        key="case_status",
        labels=CASE_STATUSES,
        ints=(
            "cases",
            "customers",
            "balance_cents",
            "recovered_cents",
            "unclosed_cases",
            "suspended_customers",
        ),
        derived=(
            ("recovery_permille", "permille", "recovered_cents", "balance_cents"),
            ("unrecovered_cents", "diff", "balance_cents", "recovered_cents"),
            ("suspended_permille", "permille", "suspended_customers", "customers"),
        ),
        totals=("cases", "balance_cents", "recovered_cents"),
    )


def gift_card_status_load_redemption(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Gift cards by status with period loads and redemptions.

    Prepaid balance is a liability until it is spent, and a frozen
    card still being redeemed is a control failure. Status rows set
    period loads against period redemptions so breakage and leakage
    are visible per card state, cards with no activity included.
    """
    return band_report(
        conn,
        "SELECT gcg.status AS card_status, COUNT(*) AS cards, "
        "COALESCE(SUM(gcg.balance_cents), 0) AS balance_cents, "
        "COALESCE(SUM(gcl.loads), 0) AS loads, COALESCE(SUM(gcl.loaded_cents), 0) AS "
        "loaded_cents, COALESCE(SUM(gcl.reversed_loads), 0) AS reversed_loads, "
        "COALESCE(SUM(gcr.redemptions), 0) AS redemptions, "
        "COALESCE(SUM(gcr.redeemed_cents), 0) AS redeemed_cents, "
        "COALESCE(SUM(gcr.redeeming_customers), 0) AS redeeming_customers FROM gift_cards "
        "gcg LEFT JOIN (SELECT gift_card_id, COALESCE(SUM(status = 'applied'), 0) AS loads, "
        "COALESCE(SUM(CASE WHEN status = 'applied' THEN amount_cents END), 0) AS "
        "loaded_cents, COALESCE(SUM(status = 'reversed'), 0) AS reversed_loads FROM "
        "card_loads WHERE loaded_on >= substr(?, 1, 10) AND loaded_on < substr(?, 1, 10) "
        "GROUP BY gift_card_id) gcl ON gcl.gift_card_id = gcg.id LEFT JOIN (SELECT "
        "gift_card_id, COUNT(*) AS redemptions, COALESCE(SUM(amount_cents), 0) AS "
        "redeemed_cents, COUNT(DISTINCT customer_id) AS redeeming_customers FROM "
        "card_redemptions WHERE redeemed_on >= substr(?, 1, 10) AND redeemed_on < "
        "substr(?, 1, 10) GROUP BY gift_card_id) gcr ON gcr.gift_card_id = gcg.id GROUP BY "
        "card_status ORDER BY cards DESC, card_status",
        2 * period_bounds(start, end),
        rows_key="statuses",
        key="card_status",
        labels=CARD_STATUSES,
        ints=(
            "cards",
            "balance_cents",
            "loads",
            "loaded_cents",
            "reversed_loads",
            "redemptions",
            "redeemed_cents",
            "redeeming_customers",
        ),
        derived=(
            ("redemption_permille", "permille", "redeemed_cents", "loaded_cents"),
            ("loads_per_card_milli", "avg_milli", "loads", "cards"),
            ("average_redemption_milli_cents", "avg_milli", "redeemed_cents", "redemptions"),
        ),
        totals=("cards", "loaded_cents", "redeemed_cents"),
        period=(start, end),
    )


def instalment_status_plan_debt(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Plan instalments by status against plan and debt case in a period.

    One overdue instalment on a large case is a broken promise; the
    same count spread over small cases is noise. Status rows carry
    the plans, cases and customers behind instalments falling due
    in the period, suspended accounts marked.
    """
    return period_bands(
        conn,
        "SELECT ins.status AS instalment_status, COUNT(*) AS "
        "instalments, COUNT(DISTINCT ins.repayment_plan_id) AS plans, COUNT(DISTINCT "
        "ind.id) AS cases, COUNT(DISTINCT ind.customer_id) AS customers, "
        "COALESCE(SUM(ins.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(ins.paid_cents), 0) AS paid_cents, COUNT(DISTINCT CASE WHEN "
        "inc.status = 'suspended' THEN inc.id END) AS suspended_customers FROM "
        "plan_instalments ins JOIN repayment_plans inp ON inp.id = ins.repayment_plan_id "
        "JOIN debt_cases ind ON ind.id = inp.debt_case_id JOIN customers inc ON inc.id = "
        "ind.customer_id WHERE ins.due_on >= substr(?, 1, 10) AND ins.due_on < "
        "substr(?, 1, 10) GROUP BY instalment_status ORDER BY instalments DESC, "
        "instalment_status",
        start,
        end,
        rows_key="statuses",
        key="instalment_status",
        labels=INSTALMENT_STATUSES,
        ints=(
            "instalments",
            "plans",
            "cases",
            "customers",
            "amount_cents",
            "paid_cents",
            "suspended_customers",
        ),
        derived=(
            ("paid_permille", "permille", "paid_cents", "amount_cents"),
            ("average_instalment_milli_cents", "avg_milli", "amount_cents", "instalments"),
            ("suspended_permille", "permille", "suspended_customers", "customers"),
        ),
        totals=("instalments", "amount_cents", "paid_cents"),
    )


def credit_note_status_invoice_book(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit notes by status against the credited invoice in a period.

    A draft note is an intention, an applied note is money already
    given back, and a void note is an audit trail. Status rows for
    notes issued in the period show which stage the give-back book
    is actually sitting in, per invoice and customer.
    """
    return period_bands(
        conn,
        "SELECT cns.status AS credit_status, COUNT(*) AS notes, "
        "COUNT(DISTINCT cns.invoice_id) AS invoices, COUNT(DISTINCT cns.customer_id) AS "
        "customers, COALESCE(SUM(cns.amount_cents), 0) AS amount_cents, COUNT(DISTINCT "
        "CASE WHEN cni.status = 'paid' THEN cni.id END) AS paid_invoices, COUNT(DISTINCT "
        "CASE WHEN cnc.status = 'suspended' THEN cnc.id END) AS suspended_customers FROM "
        "credit_notes cns JOIN invoices cni ON cni.id = cns.invoice_id JOIN customers cnc "
        "ON cnc.id = cns.customer_id WHERE cns.issued_on >= substr(?, 1, 10) AND "
        "cns.issued_on < substr(?, 1, 10) GROUP BY credit_status ORDER BY notes DESC, "
        "credit_status",
        start,
        end,
        rows_key="statuses",
        key="credit_status",
        labels=CREDIT_STATUSES,
        ints=(
            "notes",
            "invoices",
            "customers",
            "amount_cents",
            "paid_invoices",
            "suspended_customers",
        ),
        derived=(
            ("average_credit_milli_cents", "avg_milli", "amount_cents", "notes"),
            ("notes_per_invoice_milli", "avg_milli", "notes", "invoices"),
            ("amount_share_permille", "share", "amount_cents", "amount_cents"),
        ),
        totals=("notes", "amount_cents"),
    )


def refund_status_payment_book(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refunds by status against the original payment in a period.

    Requested refunds are a queue, processed refunds are cash gone,
    and failed refunds are customers about to complain. Status rows
    for refunds requested in the period carry the payment method
    and invoice linkage behind each stage.
    """
    return period_bands(
        conn,
        "SELECT rfs.status AS refund_status, COUNT(*) AS refunds, "
        "COUNT(DISTINCT rfs.payment_id) AS payments, COUNT(DISTINCT rfs.customer_id) AS "
        "customers, COALESCE(SUM(rfs.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(rfp.method = 'card'), 0) AS card_payments, "
        "COALESCE(SUM(rfp.invoice_id IS NOT NULL), 0) AS invoice_linked, COUNT(DISTINCT "
        "CASE WHEN rfc.status = 'suspended' THEN rfc.id END) AS suspended_customers FROM "
        "refunds rfs JOIN payments rfp ON rfp.id = rfs.payment_id JOIN customers rfc ON "
        "rfc.id = rfs.customer_id WHERE rfs.requested_at >= ? AND rfs.requested_at < ? "
        "GROUP BY refund_status ORDER BY refunds DESC, refund_status",
        start,
        end,
        rows_key="statuses",
        key="refund_status",
        labels=REFUND_STATUSES,
        ints=(
            "refunds",
            "payments",
            "customers",
            "amount_cents",
            "card_payments",
            "invoice_linked",
            "suspended_customers",
        ),
        derived=(
            ("average_refund_milli_cents", "avg_milli", "amount_cents", "refunds"),
            ("card_permille", "permille", "card_payments", "refunds"),
            ("amount_share_permille", "share", "amount_cents", "amount_cents"),
        ),
        totals=("refunds", "amount_cents"),
    )


def dispute_status_payment_exposure(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment disputes by status against the clawed-back payment.

    An opened dispute is revenue at risk, a lost one is revenue
    gone plus the processor fee, and a won one is evidence that
    worked. Status rows for disputes opened in the period price
    each stage against the payments underneath it.
    """
    return period_bands(
        conn,
        "SELECT dps.status AS dispute_status, COUNT(*) AS disputes, "
        "COUNT(DISTINCT dps.payment_id) AS payments, COUNT(DISTINCT dps.customer_id) AS "
        "customers, COALESCE(SUM(dps.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(dps.fee_cents), 0) AS fee_cents, COALESCE(SUM(dpp.method = 'card'), "
        "0) AS card_payments, COALESCE(SUM(dpp.invoice_id IS NOT NULL), 0) AS "
        "invoice_linked FROM payment_disputes dps JOIN payments dpp ON dpp.id = "
        "dps.payment_id JOIN customers dpc ON dpc.id = dps.customer_id WHERE "
        "dps.opened_at >= ? AND dps.opened_at < ? GROUP BY dispute_status ORDER BY "
        "disputes DESC, dispute_status",
        start,
        end,
        rows_key="statuses",
        key="dispute_status",
        labels=DISPUTE_STATUSES,
        ints=(
            "disputes",
            "payments",
            "customers",
            "amount_cents",
            "fee_cents",
            "card_payments",
            "invoice_linked",
        ),
        derived=(
            ("fee_permille", "permille", "fee_cents", "amount_cents"),
            ("average_dispute_milli_cents", "avg_milli", "amount_cents", "disputes"),
            ("amount_share_permille", "share", "amount_cents", "amount_cents"),
        ),
        totals=("disputes", "amount_cents", "fee_cents"),
    )
