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


def test_balance_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invoice = _issued(conn, network, day=10)
    audited_id = rid(network["customer"])
    payment = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=audited_id,
        amount_cents=400, method="card", invoice_id=rid(invoice))
    audit = invoice_insights.customer_balance_audit(conn, audited_id)
    assert audit["matches"] is True
    assert audit["stored_balance_cents"] == 550
    assert (audit["charged_cents"], audit["paid_cents"]) == (950, 400)
    assert audit["invoice_outstanding_cents"] == 550
    assert audit["over_credit_limit"] is False
    refunded_payment = invoicing.refund_payment(conn, rid(payment), actor=ACTOR)
    assert refunded_payment["status"] == "refunded"
    refunded = invoice_insights.customer_balance_audit(conn, audited_id)
    assert refunded["stored_balance_cents"] == 950
    assert refunded["expected_balance_cents"] == 950
    assert refunded["refunded_cents"] == 400
    tight = make(conn, "customer", credit_limit_cents=500)
    completed_session(conn, network, day=12, customer=tight)
    over = invoice_insights.customer_balance_audit(conn, rid(tight))
    assert over["over_credit_limit"] is True
    assert over["credit_headroom_cents"] == -450
    assert over["credit_used_permille"] == 1900


def test_invoice_detail(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first_claimed = completed_session(conn, network, day=10)
    assert first_claimed["status"] == "completed"
    invoice = _issued(conn, network, day=11)
    invoicing.record_payment(
        conn, actor=ACTOR, customer_id=rid(network["customer"]), amount_cents=400,
        method="bank_transfer", invoice_id=rid(invoice),
        reference="PAY-1")
    detail = invoice_insights.invoice_detail(conn, rid(invoice), limit=1)
    assert detail["sessions_total"] == 2
    assert detail["sessions_returned"] == 1
    assert detail["truncated"] is True
    assert detail["claimed_totals"]["amount_cents"] == 1900
    assert detail["claimed_totals"]["energy_mwh"] == 40_000_000
    assert detail["invoice"]["outstanding_cents"] == 1500
    assert detail["invoice"]["paid_permille"] == 211
    assert detail["payments_completed_cents"] == 400
    assert detail["payments"][0]["reference"] == "PAY-1"
    assert detail["customer"]["id"] == rid(network["customer"])
    with pytest.raises(ValidationError):
        invoice_insights.invoice_detail(conn, rid(invoice), limit=0)


def test_dunning_plan(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reminder_invoice = _issued(conn, network, day=10, due_days=0)
    assert reminder_invoice["due_on"] == "2026-12-31"
    escalated = make(conn, "customer")
    _issued(conn, network, customer=escalated, day=11,
            period=(date(2026, 12, 1), date(2026, 12, 11)), due_days=0)
    in_grace = make(conn, "customer")
    _issued(conn, network, customer=in_grace, day=12, due_days=18)
    plan = invoice_insights.dunning_plan(conn, date(2027, 1, 20), grace_days=3)
    assert plan["customer_count"] == 2
    assert plan["invoice_count"] == 2
    assert plan["outstanding_cents"] == 1900
    assert plan["customers"][0]["customer_id"] == rid(escalated)
    assert plan["customers"][0]["stage"] == "escalation"
    assert plan["customers"][0]["max_days_overdue"] == 40
    assert plan["customers"][1]["stage"] == "reminder_2"
    assert plan["customers"][1]["max_days_overdue"] == 20
    assert plan["customers"][1]["invoices"][0]["stage"] == "reminder_2"
    with pytest.raises(ValidationError):
        invoice_insights.dunning_plan(conn, date(2027, 1, 20), grace_days=-1)
