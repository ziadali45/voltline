"""Cross-money reports: billing joined to accounts. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, issued_invoice, make
from voltline.domain import cross_money, invoicing
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_invoice_status_customer_balance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=8)
    invbal_payer = make(conn, "customer", email="payer8@example.com")
    completed_session(conn, network, day=9, customer=invbal_payer)
    invbal_paid = invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invbal_payer),
            period_start=DEC[0], period_end=DEC[1])
    invoicing.issue_invoice(conn, rid(invbal_paid), actor=ACTOR)
    invoicing.record_payment(conn, actor=ACTOR, customer_id=rid(invbal_payer),
            amount_cents=950, method="card", invoice_id=rid(invbal_paid),
            received_at=datetime(2026, 12, 12, 12, tzinfo=UTC))
    invbal_drafter = make(conn, "customer", email="draft8@example.com")
    completed_session(conn, network, day=10, customer=invbal_drafter)
    invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invbal_drafter),
            period_start=DEC[0], period_end=DEC[1])
    report = cross_money.invoice_status_customer_balance(conn, *DEC)
    by_invbal = {row["invoice_status"]: row for row in report["statuses"]}
    assert by_invbal['issued']["invoices"] == 1
    assert by_invbal['issued']["total_cents"] == 950
    assert by_invbal['issued']["owing_customers"] == 1
    assert by_invbal['paid']["invoices"] == 1
    assert by_invbal['paid']["paid_cents"] == 950
    assert by_invbal['paid']["collection_permille"] == 1000
    assert by_invbal['draft']["invoices"] == 1
    assert by_invbal['draft']["outstanding_cents"] == 950
    assert by_invbal['overdue']["invoices"] == 0
    assert report["invoices"] == 3
