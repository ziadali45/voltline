"""Invoice insights: aging, allocation preview, credit, dunning."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, DEC, completed_session, make
from voltline.domain import invoice_insights, invoicing
from voltline.errors import ValidationError
from voltline.store import Record, rid


def _issued(conn: sqlite3.Connection, network: dict[str, Record], *,
            customer: Record | None = None, day: int = 10,
            period: tuple[date, date] = DEC, **kw: object) -> Record:
    """One completed session claimed by an issued invoice (950 cents)."""
    billed = customer or network["customer"]
    completed_session(conn, network, day=day, customer=billed)
    invoice = invoicing.generate_invoice(
        conn, actor=ACTOR, customer_id=rid(billed),
        period_start=period[0], period_end=period[1], **kw)  # type: ignore[arg-type]
    return invoicing.issue_invoice(conn, rid(invoice), actor=ACTOR)


def test_invoice_aging(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    aging_first = _issued(conn, network, day=10, due_days=0)
    assert aging_first["status"] == "issued"
    later = make(conn, "customer")
    _issued(conn, network, customer=later, day=11, due_days=60)
    draft_customer = make(conn, "customer")
    completed_session(conn, network, day=12, customer=draft_customer)
    invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(draft_customer),
                               period_start=DEC[0], period_end=DEC[1], due_days=0)
    aging = invoice_insights.invoice_aging(conn, date(2027, 1, 20))
    aging_by_label = {row["bucket"]: row for row in aging["buckets"]}
    assert aging["open_invoices"] == 2
    assert aging["outstanding_cents"] == 1900
    assert (aging["overdue_invoices"], aging["overdue_cents"]) == (1, 950)
    assert aging_by_label["1_30"]["invoices"] == 1
    assert aging_by_label["1_30"]["oldest_due_on"] == "2026-12-31"
    assert aging_by_label["current"]["outstanding_cents"] == 950
    assert aging_by_label["over_90"]["invoices"] == 0


def test_allocation_preview(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first = _issued(conn, network, day=10, due_days=0)
    second = _issued(conn, network, day=11, due_days=30)
    preview = invoice_insights.payment_allocation_preview(
        conn, rid(network["customer"]), 1200)
    assert [row["invoice_id"] for row in preview["allocations"]] == [
        rid(first), rid(second)]
    assert [row["allocated_cents"] for row in preview["allocations"]] == [950, 250]
    assert preview["allocations"][0]["would_close"] is True
    assert preview["allocations"][1]["remaining_cents"] == 700
    assert preview["unallocated_cents"] == 0
    assert preview["outstanding_after_cents"] == 700
    generous = invoice_insights.payment_allocation_preview(
        conn, rid(network["customer"]), 5000)
    assert generous["allocated_cents"] == 1900
    assert generous["unallocated_cents"] == 3100
    assert generous["invoices_closed"] == 2
    with pytest.raises(ValidationError):
        invoice_insights.payment_allocation_preview(
            conn, rid(network["customer"]), 0)


def test_credit_note_preview(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    taxed = _issued(conn, network, day=10, tax_bps=1000)
    assert (taxed["subtotal_cents"], taxed["tax_cents"],
            taxed["total_cents"]) == (950, 95, 1045)
    preview = invoice_insights.credit_note_preview(conn, rid(taxed), 209)
    assert preview["tax_credit_cents"] == 19
    assert preview["net_credit_cents"] == 190
    assert preview["new_total_cents"] == 836
    assert preview["new_outstanding_cents"] == 836
    assert preview["would_close"] is False
    closing = invoice_insights.credit_note_preview(conn, rid(taxed), 1045)
    assert closing["would_close"] is True
    assert closing["tax_credit_cents"] == 95
    with pytest.raises(ValidationError):
        invoice_insights.credit_note_preview(conn, rid(taxed), 1046)
    with pytest.raises(ValidationError):
        invoice_insights.credit_note_preview(conn, rid(taxed), 0)
