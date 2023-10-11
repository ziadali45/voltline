"""Invoicing analysis reports against seeded invoices."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, issued_invoice
from voltline.domain import invoicing, invoicing_analysis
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
