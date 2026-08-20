"""Cross-billing reports: invoices, payments and settlements joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    expect_rows,
    generated_invoice,
    issued_invoice,
    make,
    payment_for,
    session_on,
    settlement_for,
)
from voltline.domain import accounts, cross_billing, invoicing
from voltline.store import Record, rid


def test_invoice_status_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invpay_invoice = issued_invoice(conn, network, day=9)
    payment_for(
        conn,
        network,
        invoice_id=rid(invpay_invoice),
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-12T12:00:00Z",
    )
    payment_for(
        conn,
        network,
        invoice_id=rid(invpay_invoice),
        amount_cents=200,
        method="wallet",
        status="failed",
        received_at="2026-12-13T12:00:00Z",
    )
    payment_for(
        conn,
        network,
        invoice_id=rid(invpay_invoice),
        amount_cents=100,
        method="card",
        status="refunded",
        received_at="2026-12-14T12:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=300,
        method="cash",
        status="completed",
        received_at="2026-12-15T12:00:00Z",
    )
    report = cross_billing.invoice_status_payments(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "invoice_status",
        {
            "issued": {
                "payments": 3,
                "completed": 1,
                "failed": 1,
                "refunded": 1,
                "completed_cents": 950,
                "completion_permille": 333,
                "refund_permille": 333,
                "average_completed_milli_cents": 950000,
            },
            "unlinked": {"payments": 1, "completed_cents": 300},
        },
        payments=4,
        completed_cents=1250,
    )


def test_payment_method_invoice_linkage(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    paylink_invoice = issued_invoice(conn, network, day=8)
    payment_for(
        conn,
        network,
        invoice_id=rid(paylink_invoice),
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-11T09:00:00Z",
    )
    payment_for(
        conn,
        network,
        invoice_id=rid(paylink_invoice),
        amount_cents=200,
        method="card",
        status="failed",
        received_at="2026-12-11T10:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=300,
        method="wallet",
        status="completed",
        received_at="2026-12-12T09:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=100,
        method="cash",
        status="refunded",
        received_at="2026-12-12T10:00:00Z",
    )
    report = cross_billing.payment_method_invoice_linkage(conn, *DEC)
    expect_rows(
        report,
        "methods",
        "method",
        {
            "card": {
                "payments": 2,
                "linked": 2,
                "linked_permille": 1000,
                "failure_permille": 500,
                "amount_cents": 1150,
                "average_amount_milli_cents": 575000,
            },
            "wallet": {"unlinked": 1},
            "cash": {"payments": 1},
            "bank_transfer": {"payments": 0},
        },
        payments=4,
        unlinked=2,
        amount_cents=1550,
    )


def test_customer_status_invoices(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    issued_invoice(conn, network, day=7)
    custinv_other = make(conn, "customer")
    completed_session(conn, network, day=8, customer=custinv_other)
    generated_invoice(conn, network, custinv_other)
    accounts.set_customer_status(conn, rid(custinv_other), "suspended", actor=ACTOR)
    report = cross_billing.customer_status_invoices(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {
                "customers": 1,
                "invoices": 1,
                "issued": 1,
                "total_cents": 950,
                "outstanding_cents": 950,
                "collection_permille": 0,
            },
            "suspended": {"customers": 1, "invoices": 1, "issued": 0, "total_cents": 950},
            "closed": {"customers": 0, "invoices": 0},
        },
        invoices=2,
        total_cents=1900,
    )


def test_partner_status_settlements(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    parset_partner = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="EUR"
    )
    completed_session(conn, network, day=9, partner=parset_partner)
    settlement_for(conn, parset_partner)
    make(
        conn, "roaming_partner", status="suspended", commission_bps=1500, settlement_currency="USD"
    )
    report = cross_billing.partner_status_settlements(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "partner_status",
        {
            "active": {
                "partners": 1,
                "settlements": 1,
                "gross_cents": 950,
                "commission_cents": 95,
                "net_cents": 855,
                "commission_permille": 100,
                "session_count": 1,
            },
            "suspended": {"partners": 1, "settlements": 0},
            "terminated": {"partners": 0},
        },
        settlements=1,
        net_cents=855,
    )


def test_tariff_status_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec_session: Record,
) -> None:
    tarstat_retired = make(
        conn, "tariff", status="active", energy_rate_cents_per_kwh=45, session_fee_cents=50
    )
    session_on(conn, network, day=11, end_meter=21_000_000, tariff_id=rid(tarstat_retired))
    # Priced while active, retired afterwards.
    conn.execute("UPDATE tariffs SET status = 'retired' WHERE id = ?", (rid(tarstat_retired),))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=60, session_fee_cents=0)
    report = cross_billing.tariff_status_sessions(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "tariff_status",
        {
            "active": {
                "tariffs": 1,
                "sessions": 1,
                "amount_cents": 950,
                "session_share_permille": 500,
            },
            "retired": {"tariffs": 1, "sessions": 1, "energy_mwh": 20000000},
            "draft": {"tariffs": 1, "sessions": 0},
        },
        sessions=2,
        amount_cents=1900,
    )


def test_customer_balance_band_invoices(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=6)
    balband_payer = make(conn, "customer")
    completed_session(conn, network, day=7, customer=balband_payer)
    balband_invoice = generated_invoice(conn, network, balband_payer)
    invoicing.issue_invoice(conn, rid(balband_invoice), actor=ACTOR)
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=rid(balband_payer),
        amount_cents=950,
        method="card",
        invoice_id=rid(balband_invoice),
        received_at=at(12, 12),
    )
    report = cross_billing.customer_balance_band_invoices(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "balance_band",
        {
            "settled": {
                "customers": 1,
                "invoices": 1,
                "paid_cents": 950,
                "collection_permille": 1000,
            },
            "under_10": {
                "customers": 1,
                "invoices": 1,
                "outstanding_cents": 950,
                "outstanding_share_permille": 1000,
            },
            "100_plus": {"customers": 0},
        },
        invoices=2,
        paid_cents=950,
    )


def test_invoice_coverage_band_payments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=5)
    cover_partial_customer = make(conn, "customer")
    completed_session(conn, network, day=6, customer=cover_partial_customer)
    cover_partial = generated_invoice(conn, network, cover_partial_customer)
    invoicing.issue_invoice(conn, rid(cover_partial), actor=ACTOR)
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=rid(cover_partial_customer),
        amount_cents=400,
        method="card",
        invoice_id=rid(cover_partial),
        received_at=at(13, 9),
    )
    make(
        conn,
        "payment",
        customer_id=rid(cover_partial_customer),
        invoice_id=rid(cover_partial),
        amount_cents=123,
        method="wallet",
        status="failed",
        received_at="2026-12-14T09:00:00Z",
    )
    cover_settled_customer = make(conn, "customer")
    completed_session(conn, network, day=7, customer=cover_settled_customer)
    cover_settled = generated_invoice(conn, network, cover_settled_customer)
    invoicing.issue_invoice(conn, rid(cover_settled), actor=ACTOR)
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=rid(cover_settled_customer),
        amount_cents=950,
        method="bank_transfer",
        invoice_id=rid(cover_settled),
        received_at=at(15, 9),
    )
    report = cross_billing.invoice_coverage_band_payments(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "coverage_band",
        {
            "unpaid": {
                "invoices": 1,
                "total_cents": 950,
                "paid_cents": 0,
                "payments": 0,
                "collection_permille": 0,
            },
            "partial": {
                "invoices": 1,
                "paid_cents": 400,
                "payments": 2,
                "completed_payments": 1,
                "failed_payments": 1,
                "completed_cents": 400,
                "collection_permille": 421,
                "failure_permille": 500,
                "completed_per_invoice_milli": 1000,
            },
            "settled_in_full": {
                "invoices": 1,
                "paid_cents": 950,
                "completed_cents": 950,
                "collection_permille": 1000,
            },
            "zero_total": {"invoices": 0},
        },
        invoices=3,
        total_cents=2850,
        payments=3,
        completed_cents=1350,
    )


def test_payment_size_band_outcomes(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    size_invoice = issued_invoice(conn, network, day=4)
    size_overdue_customer = make(conn, "customer")
    completed_session(conn, network, day=5, customer=size_overdue_customer)
    size_overdue = generated_invoice(conn, network, size_overdue_customer)
    invoicing.issue_invoice(conn, rid(size_overdue), actor=ACTOR)
    conn.execute("UPDATE invoices SET status = 'overdue' WHERE id = ?", (rid(size_overdue),))
    payment_for(
        conn,
        network,
        invoice_id=rid(size_invoice),
        amount_cents=450,
        method="card",
        status="completed",
        received_at="2026-12-10T08:00:00Z",
    )
    payment_for(
        conn,
        network,
        invoice_id=rid(size_invoice),
        amount_cents=1500,
        method="wallet",
        status="failed",
        received_at="2026-12-10T09:00:00Z",
    )
    make(
        conn,
        "payment",
        customer_id=rid(size_overdue_customer),
        invoice_id=rid(size_overdue),
        amount_cents=700,
        method="card",
        status="completed",
        received_at="2026-12-11T08:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=2500,
        method="cash",
        status="completed",
        received_at="2026-12-12T08:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=12500,
        method="bank_transfer",
        status="refunded",
        received_at="2026-12-13T08:00:00Z",
    )
    report = cross_billing.payment_size_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "size_band",
        {
            "micro_under_5": {
                "payments": 1,
                "linked": 1,
                "amount_cents": 450,
                "linked_permille": 1000,
                "average_amount_milli_cents": 450000,
            },
            "small_5_to_19": {
                "payments": 2,
                "completed": 1,
                "failed": 1,
                "linked": 2,
                "overdue_linked": 1,
                "amount_cents": 2200,
                "overdue_link_permille": 500,
                "average_amount_milli_cents": 1100000,
            },
            "medium_20_to_99": {"payments": 1, "linked": 0, "amount_cents": 2500},
            "large_100_plus": {"payments": 1, "refunded": 1, "amount_cents": 12500},
        },
        payments=5,
        amount_cents=17650,
        linked=3,
    )


def test_partner_currency_settlement_book(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    book_euro = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="EUR"
    )
    completed_session(conn, network, day=8, partner=book_euro, external_id="EXT-BOOK-EUR")
    settlement_for(conn, book_euro)
    make(
        conn, "roaming_partner", status="suspended", commission_bps=1500, settlement_currency="EUR"
    )
    book_dollar = make(
        conn, "roaming_partner", status="active", commission_bps=2000, settlement_currency="USD"
    )
    completed_session(conn, network, day=9, partner=book_dollar, external_id="EXT-BOOK-USD-1")
    completed_session(conn, network, day=10, partner=book_dollar, external_id="EXT-BOOK-USD-2")
    book_settlement = settlement_for(conn, book_dollar)
    conn.execute("UPDATE settlements SET status = 'disputed' WHERE id = ?", (rid(book_settlement),))
    report = cross_billing.partner_currency_settlement_book(conn, *DEC)
    expect_rows(
        report,
        "currencies",
        "settlement_currency",
        {
            "EUR": {
                "partners": 2,
                "active_partners": 1,
                "suspended_partners": 1,
                "settlements": 1,
                "gross_cents": 950,
                "net_cents": 855,
                "commission_permille": 100,
                "net_per_session_milli_cents": 855000,
                "disputed": 0,
            },
            "USD": {
                "partners": 1,
                "settlements": 1,
                "disputed": 1,
                "disputed_permille": 1000,
                "gross_cents": 1900,
                "commission_cents": 380,
                "net_cents": 1520,
                "session_count": 2,
                "net_per_session_milli_cents": 760000,
            },
        },
        partners=3,
        settlements=2,
        net_cents=2375,
    )


def test_invoice_status_session_energy(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=3)
    energy_draft_customer = make(conn, "customer")
    completed_session(conn, network, day=4, customer=energy_draft_customer)
    completed_session(conn, network, day=5, customer=energy_draft_customer)
    generated_invoice(conn, network, energy_draft_customer)
    energy_paid_customer = make(conn, "customer")
    completed_session(conn, network, day=6, customer=energy_paid_customer)
    energy_paid = generated_invoice(conn, network, energy_paid_customer)
    invoicing.issue_invoice(conn, rid(energy_paid), actor=ACTOR)
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=rid(energy_paid_customer),
        amount_cents=950,
        method="card",
        invoice_id=rid(energy_paid),
        received_at=at(16, 10),
    )
    report = cross_billing.invoice_status_session_energy(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "invoice_status",
        {
            "issued": {
                "invoices": 1,
                "sessions": 1,
                "energy_mwh": 20000000,
                "session_amount_cents": 950,
                "amount_coverage_permille": 1000,
                "sessions_per_invoice_milli": 1000,
                "average_energy_milli_mwh": 20000000000,
            },
            "draft": {
                "invoices": 1,
                "sessions": 2,
                "energy_mwh": 40000000,
                "session_amount_cents": 1900,
                "total_cents": 1900,
                "sessions_per_invoice_milli": 2000,
            },
            "paid": {"invoices": 1, "sessions": 1, "paid_cents": 950},
            "overdue": {"invoices": 0, "sessions": 0},
            "void": {"invoices": 0},
        },
        invoices=3,
        sessions=4,
        total_cents=3800,
        session_amount_cents=3800,
    )


def test_settlement_net_band_partner_health(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    net_small = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="EUR"
    )
    completed_session(conn, network, day=2, partner=net_small, external_id="EXT-NET-SMALL")
    settlement_for(conn, net_small)
    net_suspended = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="USD"
    )
    completed_session(conn, network, day=3, partner=net_suspended, external_id="EXT-NET-MID-1")
    completed_session(conn, network, day=4, partner=net_suspended, external_id="EXT-NET-MID-2")
    net_mid = settlement_for(conn, net_suspended)
    conn.execute("UPDATE settlements SET status = 'disputed' WHERE id = ?", (rid(net_mid),))
    # Sessions were sold while active; suspension came afterwards.
    conn.execute(
        "UPDATE roaming_partners SET status = 'suspended' WHERE id = ?", (rid(net_suspended),)
    )
    net_large = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="GBP"
    )
    for net_day in (5, 6, 7):
        completed_session(
            conn, network, day=net_day, partner=net_large, external_id=f"EXT-NET-LARGE-{net_day}"
        )
    settlement_for(conn, net_large)
    report = cross_billing.settlement_net_band_partner_health(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "net_band",
        {
            "under_10": {
                "settlements": 1,
                "partners": 1,
                "suspended_partners": 0,
                "gross_cents": 950,
                "net_cents": 855,
                "session_count": 1,
                "gross_per_session_milli_cents": 950000,
            },
            "10_to_19": {
                "settlements": 1,
                "suspended_partners": 1,
                "disputed": 1,
                "disputed_permille": 1000,
                "suspended_partner_permille": 1000,
                "gross_cents": 1900,
                "net_cents": 1710,
                "session_count": 2,
            },
            "20_plus": {
                "settlements": 1,
                "gross_cents": 2850,
                "commission_cents": 285,
                "net_cents": 2565,
                "session_count": 3,
            },
            "non_positive": {"settlements": 0},
        },
        settlements=3,
        net_cents=5130,
        session_count=6,
    )


def test_payment_daypart_invoice_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    daypart_invoice = issued_invoice(conn, network, day=9)
    payment_for(
        conn,
        network,
        invoice_id=rid(daypart_invoice),
        amount_cents=600,
        method="bank_transfer",
        status="completed",
        received_at="2026-12-17T02:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=700,
        method="card",
        status="failed",
        received_at="2026-12-17T09:00:00Z",
    )
    payment_for(
        conn,
        network,
        invoice_id=rid(daypart_invoice),
        amount_cents=800,
        method="card",
        status="completed",
        received_at="2026-12-17T10:00:00Z",
    )
    daypart_suspended = make(conn, "customer")
    accounts.set_customer_status(conn, rid(daypart_suspended), "suspended", actor=ACTOR)
    make(
        conn,
        "payment",
        customer_id=rid(daypart_suspended),
        amount_cents=300,
        method="wallet",
        status="refunded",
        received_at="2026-12-17T15:00:00Z",
    )
    report = cross_billing.payment_daypart_invoice_outcomes(conn, *DEC)
    expect_rows(
        report,
        "dayparts",
        "daypart",
        {
            "night": {
                "payments": 1,
                "completed": 1,
                "amount_cents": 600,
                "linked": 1,
                "linked_permille": 1000,
                "failure_permille": 0,
            },
            "morning": {
                "payments": 2,
                "completed": 1,
                "failed": 1,
                "amount_cents": 1500,
                "linked": 1,
                "failure_permille": 500,
                "linked_permille": 500,
            },
            "afternoon": {
                "payments": 1,
                "refunded": 1,
                "refund_permille": 1000,
                "suspended_customers": 1,
                "amount_cents": 300,
            },
            "evening": {"payments": 0},
        },
        payments=4,
        amount_cents=2400,
        linked=2,
    )
