"""Cross-billing reports: invoices, payments and settlements joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, issued_invoice, make
from voltline.domain import cross_billing
from voltline.store import Record, rid


def test_invoice_status_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invpay_invoice = issued_invoice(conn, network, day=9)
    make(conn, "payment", customer_id=rid(network["customer"]),
         invoice_id=rid(invpay_invoice), amount_cents=950,
         method="card", status="completed",
         received_at="2026-12-12T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         invoice_id=rid(invpay_invoice), amount_cents=200,
         method="wallet", status="failed",
         received_at="2026-12-13T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         invoice_id=rid(invpay_invoice), amount_cents=100,
         method="card", status="refunded",
         received_at="2026-12-14T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         amount_cents=300, method="cash", status="completed",
         received_at="2026-12-15T12:00:00Z")
    report = cross_billing.invoice_status_payments(conn, *DEC)
    by_invpay = {row["invoice_status"]: row for row in report["statuses"]}
    assert by_invpay['issued']["payments"] == 3
    assert by_invpay['issued']["completed"] == 1
    assert by_invpay['issued']["failed"] == 1
    assert by_invpay['issued']["refunded"] == 1
    assert by_invpay['issued']["completed_cents"] == 950
    assert by_invpay['issued']["completion_permille"] == 333
    assert by_invpay['issued']["refund_permille"] == 333
    assert by_invpay['issued']["average_completed_milli_cents"] == 950000
    assert by_invpay['unlinked']["payments"] == 1
    assert by_invpay['unlinked']["completed_cents"] == 300
    assert report["payments"] == 4
    assert report["completed_cents"] == 1250
