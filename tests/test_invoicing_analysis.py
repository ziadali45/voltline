"""Invoicing analysis reports against seeded invoices."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, issued_invoice, make
from voltline.domain import invoice_patterns, invoicing, invoicing_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_collection_rate(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invoice = issued_invoice(conn, network, day=12)
    invoicing.record_payment(conn, actor=ACTOR, customer_id=rid(network["customer"]),
                             amount_cents=475, method="card",
                             invoice_id=rid(invoice), reference="CR-1",
                             received_at=datetime(2027, 1, 5, 9, tzinfo=UTC))
    report = invoicing_analysis.collection_rate(conn, *DEC)
    collection_lead = report["customers"][0]
    assert (collection_lead["billed_cents"], collection_lead["collected_cents"]) == (950, 475)
    assert collection_lead["collection_permille"] == 500
    assert report["outstanding_cents"] == 475
    assert report["draft_invoices"] == 0 and report["void_invoices"] == 0


def test_payment_behaviour(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    behaviour_invoice = issued_invoice(conn, network, day=13)
    behaviour_payer = rid(network["customer"])
    invoicing.record_payment(conn, actor=ACTOR, customer_id=behaviour_payer,
                             amount_cents=950, method="bank_transfer",
                             invoice_id=rid(behaviour_invoice),
                             reference="PB-1",
                             received_at=datetime(2026, 12, 20, 9, tzinfo=UTC))
    report = invoicing_analysis.payment_behaviour(
        conn, DEC[0], DEC[1])
    behaviour_lead = report["customers"][0]
    assert behaviour_lead["payments"] == 1 and behaviour_lead["bank_payments"] == 1
    assert behaviour_lead["paid_cents"] == 950 and behaviour_lead["unallocated"] == 0
    assert behaviour_lead["average_late_milli_days"] == -25_000
    assert report["paid_cents"] == 950


def test_tax_rate_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    issued_invoice(conn, network, day=14)
    report = invoicing_analysis.tax_rate_mix(conn, *DEC)
    assert report["invoices"] == 1
    rate_row = report["rates"][0]
    assert rate_row["tax_bps"] == 0
    assert rate_row["total_cents"] == 950
    assert rate_row["subtotal_cents"] + rate_row["tax_cents"] == 950
    assert report["total_cents"] == 950


def test_partial_payment_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    partial_invoice = issued_invoice(conn, network, day=15)
    partial_payer = rid(network["customer"])
    invoicing.record_payment(conn, actor=ACTOR, customer_id=partial_payer,
                             amount_cents=800, method="card",
                             invoice_id=rid(partial_invoice), reference="PP-1",
                             received_at=datetime(2026, 12, 21, 9, tzinfo=UTC))
    report = invoice_patterns.partial_payment_profile(conn, *DEC)
    partial_by_band = {row["band"]: row for row in report["bands"]}
    assert partial_by_band["half_to_full"]["invoices"] == 1
    assert partial_by_band["half_to_full"]["outstanding_cents"] == 150
    assert partial_by_band["half_to_full"]["paid_share_permille"] == 842
    assert partial_by_band["unpaid"]["invoices"] == 0
    assert report["open_invoices"] == 1 and report["paid_invoices"] == 0


def test_invoice_size_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    size_invoice = issued_invoice(conn, network, day=16)
    size_payer = rid(network["customer"])
    invoicing.record_payment(conn, actor=ACTOR, customer_id=size_payer,
                             amount_cents=950, method="wallet",
                             invoice_id=rid(size_invoice), reference="SB-1",
                             received_at=datetime(2026, 12, 22, 9, tzinfo=UTC))
    report = invoice_patterns.invoice_size_bands(conn, *DEC)
    size_by_band = {row["band"]: row for row in report["bands"]}
    assert size_by_band["under_10"]["invoices"] == 1
    assert size_by_band["under_10"]["collection_permille"] == 1000
    assert size_by_band["under_10"]["average_total_milli_cents"] == 950_000
    assert size_by_band["200_plus"]["invoices"] == 0
    assert report["invoices"] == 1 and report["billed_cents"] == 950


def test_invoice_due_weekday(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    first_invoice = issued_invoice(conn, network, day=16)
    second_customer = make(conn, "customer", name="Second Due")
    issued_invoice(conn, network, day=17, customer=second_customer)
    due_customer_id = rid(network["customer"])
    invoicing.record_payment(conn, actor=ACTOR, method="card", amount_cents=950,
                             customer_id=due_customer_id,
                             invoice_id=rid(first_invoice),
                             received_at=datetime(2026, 12, 20, 11, tzinfo=UTC))
    idue_report = invoice_patterns.due_weekday(conn, date(2027, 1, 1), date(2027, 1, 31))
    idue_by_label = {row["weekday"]: row for row in idue_report["weekdays"]}
    # December invoices fall due Thursday 2027-01-14.
    assert idue_by_label["thursday"]["invoices"] == 2
    assert idue_by_label["thursday"]["paid"] == 1
    assert idue_by_label["thursday"]["open"] == 1
    assert idue_by_label["thursday"]["outstanding_cents"] == 950
    assert idue_by_label["saturday"]["invoices"] == 0
    assert idue_report["invoices"] == 2
    assert idue_report["weekend_invoices"] == 0
    assert idue_report["outstanding_cents"] == 950
