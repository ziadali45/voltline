"""Payment disputes: opening bounds, evidence, clawback and reports."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, make, paid_invoice, run_json, status_of
from voltline.domain import dispute_ops
from voltline.errors import ConflictError, StateError, ValidationError, VoltlineError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def _open(conn: sqlite3.Connection, payment: Record, **kw: object) -> Record:
    return dispute_ops.open_dispute(
        conn,
        **{
            "actor": ACTOR,
            "payment_id": rid(payment),
            "reason": "fraudulent",
            "opened_at": T0,
            "fee_cents": 1500,
            "processor_reference": f"dp_{rid(payment)}_{len(kw)}",
            **kw,
        },
    )  # type: ignore[arg-type]


def _balance(conn: sqlite3.Connection, customer_id: int) -> int:
    customer = get_record(conn, get_entity("customer"), customer_id)
    return int(customer["balance_cents"])  # type: ignore[arg-type]


def test_open_defaults_amount_and_deadline_and_refuses_duplicates(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _invoice, payment = paid_invoice(conn, network, received_at=T0 - timedelta(days=2))
    dispute = _open(conn, payment)
    assert dispute["amount_cents"] == 950
    assert dispute["customer_id"] == network["customer"]["id"]
    assert dispute["evidence_due_at"] == "2026-12-19T10:00:00Z"
    assert dispute["status"] == "opened"
    with pytest.raises(ConflictError) as duplicate:
        _open(conn, payment, processor_reference="dp_other")
    assert duplicate.value.code == "dispute_already_open"
    with pytest.raises(ValidationError):
        _open(
            conn,
            make(conn, "payment", customer_id=rid(network["customer"])),
            evidence_due_at=T0 - timedelta(days=1),
            processor_reference="dp_late",
        )


def test_open_refuses_amount_beyond_remaining_after_refund(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _invoice, payment = paid_invoice(conn, network, received_at=T0 - timedelta(days=2))
    with pytest.raises(ConflictError) as exceeds:
        _open(conn, payment, amount_cents=951)
    assert exceeds.value.code == "dispute_exceeds_payment"
    partial = _open(conn, payment, amount_cents=400)
    assert partial["amount_cents"] == 400


def test_evidence_deadline_and_review_requires_evidence(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _invoice, payment = paid_invoice(conn, network, received_at=T0 - timedelta(days=2))
    dispute = _open(conn, payment)
    with pytest.raises(StateError) as bare:
        dispute_ops.mark_under_review(conn, rid(dispute), actor=ACTOR)
    assert bare.value.code == "dispute_without_evidence"
    evidence = dispute_ops.submit_evidence(
        conn,
        rid(dispute),
        actor=ACTOR,
        kind="session_log",
        reference="s3://evidence/session-1.json",
        submitted_at=T0 + timedelta(days=2),
    )
    assert evidence["kind"] == "session_log"
    with pytest.raises(StateError) as late:
        dispute_ops.submit_evidence(
            conn,
            rid(dispute),
            actor=ACTOR,
            kind="receipt",
            reference="s3://evidence/receipt.pdf",
            submitted_at=T0 + timedelta(days=8),
        )
    assert late.value.code == "evidence_deadline_passed"
    reviewed = dispute_ops.mark_under_review(conn, rid(dispute), actor=ACTOR)
    assert reviewed["status"] == "under_review"


def test_won_dispute_moves_no_money(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invoice, payment = paid_invoice(conn, network, received_at=T0 - timedelta(days=2))
    balance_before = _balance(conn, rid(network["customer"]))
    dispute = _open(conn, payment)
    dispute_ops.submit_evidence(
        conn,
        rid(dispute),
        actor=ACTOR,
        kind="receipt",
        reference="receipt-950",
        submitted_at=T0 + timedelta(days=1),
    )
    dispute_ops.mark_under_review(conn, rid(dispute), actor=ACTOR)
    won = dispute_ops.resolve_dispute(
        conn,
        rid(dispute),
        actor=ACTOR,
        outcome="won",
        at=T0 + timedelta(days=9),
        outcome_reason="evidence accepted",
    )
    assert won["status"] == "won"
    assert _balance(conn, rid(network["customer"])) == balance_before
    assert status_of(conn, "payment", rid(payment)) == "completed"
    assert status_of(conn, "invoice", rid(invoice)) == "paid"
    with pytest.raises(ValidationError):
        dispute_ops.resolve_dispute(conn, rid(dispute), actor=ACTOR, outcome="settled")


def test_lost_dispute_claws_back_amount_fee_invoice_and_payment(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    invoice, payment = paid_invoice(conn, network, received_at=T0 - timedelta(days=2))
    balance_before = _balance(conn, rid(network["customer"]))
    dispute = _open(conn, payment)
    dispute_ops.submit_evidence(
        conn,
        rid(dispute),
        actor=ACTOR,
        kind="terms_acceptance",
        reference="terms-v3",
        submitted_at=T0 + timedelta(days=1),
    )
    dispute_ops.mark_under_review(conn, rid(dispute), actor=ACTOR)
    lost = dispute_ops.resolve_dispute(
        conn, rid(dispute), actor=ACTOR, outcome="lost", at=T0 + timedelta(days=11)
    )
    assert lost["status"] == "lost"
    assert _balance(conn, rid(network["customer"])) == balance_before + 950 + 1500
    refreshed = get_record(conn, get_entity("invoice"), rid(invoice))
    assert refreshed["paid_cents"] == 0
    assert refreshed["status"] == "issued"
    assert status_of(conn, "payment", rid(payment)) == "refunded"


def test_accept_partial_dispute_keeps_payment_completed(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    invoice, payment = paid_invoice(conn, network, received_at=T0 - timedelta(days=2))
    balance_before = _balance(conn, rid(network["customer"]))
    dispute = _open(conn, payment, amount_cents=300, fee_cents=0)
    accepted = dispute_ops.accept_dispute(
        conn, rid(dispute), actor=ACTOR, at=T0 + timedelta(days=1)
    )
    assert accepted["status"] == "accepted"
    assert _balance(conn, rid(network["customer"])) == balance_before + 300
    refreshed = get_record(conn, get_entity("invoice"), rid(invoice))
    assert refreshed["paid_cents"] == 650
    assert status_of(conn, "payment", rid(payment)) == "completed"
    with pytest.raises(StateError):
        dispute_ops.accept_dispute(conn, rid(dispute), actor=ACTOR)


def test_deadlines_report_and_customer_history(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _invoice, payment = paid_invoice(conn, network, received_at=T0 - timedelta(days=2))
    dispute = _open(conn, payment)
    deadlines = dispute_ops.dispute_deadlines(conn, at=T0 + timedelta(days=5), within_days=3)
    rows = deadlines["deadlines"]
    assert isinstance(rows, list) and len(rows) == 1
    assert rows[0]["dispute_id"] == dispute["id"]
    assert rows[0]["evidence_items"] == 0
    assert rows[0]["overdue"] is False
    assert deadlines["amount_at_risk_cents"] == 950
    overdue = dispute_ops.dispute_deadlines(conn, at=T0 + timedelta(days=9))
    assert overdue["overdue"] == 1

    report = dispute_ops.dispute_report(conn, *DECEMBER)
    assert report["opened_cases"] == 1
    assert report["open_amount_cents"] == 950
    assert report["win_permille"] is None

    history = dispute_ops.customer_dispute_history(conn, rid(network["customer"]))
    assert history["open_cases"] == 1
    assert history["open_amount_cents"] == 950
    assert history["repeat_risk"] is False


def test_dispute_cli_roundtrip(cli_network: dict[str, int], db_path: Path) -> None:
    payment = cli_json(
        db_path,
        "payment",
        "record",
        "--customer-id",
        str(cli_network["customer"]),
        "--amount-cents",
        "950",
        "--method",
        "card",
        "--at",
        "2026-12-10T10:00:00Z",
    )
    dispute = cli_json(
        db_path,
        "payment-dispute",
        "open",
        "--payment-id",
        str(payment["id"]),
        "--reason",
        "duplicate",
        "--opened-at",
        "2026-12-12T10:00:00Z",
        "--fee-cents",
        "1500",
        "--processor-reference",
        "dp_cli_1",
    )
    assert dispute["status"] == "opened"
    assert dispute["amount_cents"] == 950
    cli_json(
        db_path,
        "payment-dispute",
        "submit-evidence",
        str(dispute["id"]),
        "--kind",
        "receipt",
        "--reference",
        "receipt-cli",
        "--submitted-at",
        "2026-12-13T10:00:00Z",
    )
    reviewed = cli_json(db_path, "payment-dispute", "under-review", str(dispute["id"]))
    assert reviewed["status"] == "under_review"
    resolved = cli_json(
        db_path,
        "payment-dispute",
        "resolve",
        str(dispute["id"]),
        "--outcome",
        "won",
        "--at",
        "2026-12-20T10:00:00Z",
    )
    assert resolved["status"] == "won"
    deadlines = cli_json(
        db_path, "payment-dispute", "deadlines", "--at", "2026-12-20T10:00:00Z", actor=None
    )
    assert deadlines["deadlines"] == []


def test_dispute_trend_empty_estate(conn: sqlite3.Connection) -> None:
    dispute_trend = dispute_ops.dispute_trend(conn, *DECEMBER)
    assert dispute_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert dispute_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert dispute_trend["period_days"] == 31
    assert dispute_trend["opened_cases_current"] == 0
    assert dispute_trend["opened_cases_delta"] == 0
    assert dispute_trend["open_amount_cents_current"] == 0
    assert dispute_trend["open_amount_cents_delta"] == 0
    assert dispute_trend["decided_cases_current"] == 0
    assert dispute_trend["decided_cases_delta"] == 0
    assert dispute_trend["metrics_up"] == 0
    assert dispute_trend["metrics_down"] == 0
    assert dispute_trend["metrics_flat"] == 3


def test_dispute_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as dispute_trend_refusal:
        dispute_ops.dispute_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert dispute_trend_refusal.value.code == "bad_period"


def test_dispute_trend_cli(db_path: Path) -> None:
    dispute_trend_code, dispute_trend_payload, dispute_trend_err = run_json(
        db_path, "payment-dispute", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert dispute_trend_code == 0, dispute_trend_err
    assert isinstance(dispute_trend_payload, dict)
    assert dispute_trend_payload["period_days"] == 31
    assert dispute_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert dispute_trend_payload["metrics_flat"] == 3
