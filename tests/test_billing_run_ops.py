"""Billing runs: stored methods, retry ladder, collection outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, issued_invoice, make, run_json
from voltline.domain import billing_run_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid

JAN = (date(2027, 1, 1), date(2027, 1, 31))


def _card(
    conn: sqlite3.Connection, customer_id: int, vault_ref: str = "tok_visa_1", **kw: object
) -> Record:
    return billing_run_ops.register_method(
        conn,
        **{
            "actor": ACTOR,
            "customer_id": customer_id,
            "kind": "card",
            "brand": "visa",
            "last4": "4242",
            "token_reference": vault_ref,
            "on": date(2027, 1, 2),
            "expiry_month": 8,
            "expiry_year": 2028,
            **kw,
        },
    )  # type: ignore[arg-type]


def _run_with_item(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> tuple[Record, Record, Record]:
    invoice = issued_invoice(conn, network)
    _card(conn, rid(network["customer"]))
    run = billing_run_ops.create_billing_run(
        conn, actor=ACTOR, period_start=JAN[0], period_end=JAN[1]
    )
    billing_run_ops.start_billing_run(conn, rid(run), actor=ACTOR)
    summary = billing_run_ops.billing_run_summary(conn, rid(run))
    item = summary["items"][0]
    return run, invoice, item


def test_register_method_validation_and_default(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    with pytest.raises(ValidationError) as last4:
        _card(conn, customer_id, last4="424242")
    assert last4.value.code == "bad_last4"
    with pytest.raises(ValidationError) as expired:
        _card(conn, customer_id, expiry_month=12, expiry_year=2026)
    assert expired.value.code == "method_already_expired"
    first = _card(conn, customer_id)
    assert first["is_default"] == 1
    second = _card(conn, customer_id, vault_ref="tok_mc_2", brand="mastercard", last4="5555")
    assert second["is_default"] == 0
    with pytest.raises(StateError) as taken:
        _card(conn, customer_id)
    assert taken.value.code == "token_taken"
    promoted = billing_run_ops.set_default_method(conn, rid(second), actor=ACTOR)
    assert promoted["is_default"] == 1
    revoked = billing_run_ops.revoke_method(conn, rid(second), actor=ACTOR)
    assert revoked["promoted_default_id"] == rid(first)
    restored = get_record(conn, get_entity("payment_method_record"), rid(first))
    assert restored["is_default"] == 1


def test_expiring_methods_defaults_first(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    _card(conn, customer_id, expiry_month=3, expiry_year=2027)
    second_customer = make(conn, "customer")
    _card(conn, rid(second_customer), vault_ref="tok_soon", expiry_month=2, expiry_year=2027)
    _card(
        conn,
        rid(second_customer),
        vault_ref="tok_far",
        expiry_month=1,
        expiry_year=2029,
        make_default=True,
    )
    report = billing_run_ops.expiring_methods(conn, date(2027, 1, 15), within_days=90)
    assert report["expiring_count"] == 2
    assert report["methods"][0]["is_default"] is True
    assert report["methods"][0]["expires_end_of"] == "2027-03-31"
    assert report["defaults_expiring"] == 1


def test_run_snapshots_due_invoice_with_default_method(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    method = _card(conn, rid(network["customer"]))
    run = billing_run_ops.create_billing_run(
        conn, actor=ACTOR, period_start=JAN[0], period_end=JAN[1]
    )
    assert run["items_total"] == 1
    summary = billing_run_ops.billing_run_summary(conn, rid(run))
    item = summary["items"][0]
    assert item["invoice_id"] == rid(invoice)
    assert item["amount_cents"] == 950
    assert item["status"] == "pending"
    assert summary["due_value_cents"] == 950
    with pytest.raises(StateError) as overlap:
        billing_run_ops.create_billing_run(
            conn, actor=ACTOR, period_start=date(2027, 1, 15), period_end=date(2027, 2, 14)
        )
    assert overlap.value.code == "run_overlap"
    assert method["is_default"] == 1


def test_invoice_without_method_is_skipped_visibly(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    run = billing_run_ops.create_billing_run(
        conn, actor=ACTOR, period_start=JAN[0], period_end=JAN[1]
    )
    summary = billing_run_ops.billing_run_summary(conn, rid(run))
    assert summary["by_status"] == {"skipped_no_method": 1}
    billing_run_ops.start_billing_run(conn, rid(run), actor=ACTOR)
    item_id = summary["items"][0]["item_id"]
    with pytest.raises(StateError) as closed:
        billing_run_ops.attempt_collection(
            conn, item_id, actor=ACTOR, outcome="success", on=date(2027, 1, 10)
        )
    assert closed.value.code == "item_closed"


def test_successful_collection_pays_invoice_and_completes_run(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    run, invoice, item = _run_with_item(conn, network)
    balance_before = get_record(conn, get_entity("customer"), rid(network["customer"]))[
        "balance_cents"
    ]
    result = billing_run_ops.attempt_collection(
        conn, int(item["item_id"]), actor=ACTOR, outcome="success", on=date(2027, 1, 10)
    )
    assert result["outcome"] == "collected"
    assert result["amount_cents"] == 950
    assert result["run_status"] == "completed"
    paid_invoice = get_record(conn, get_entity("invoice"), rid(invoice))
    assert (paid_invoice["status"], paid_invoice["paid_cents"]) == ("paid", 950)
    balance_after = get_record(conn, get_entity("customer"), rid(network["customer"]))[
        "balance_cents"
    ]
    assert balance_after == balance_before - 950  # type: ignore[operator]
    summary = billing_run_ops.billing_run_summary(conn, rid(run))
    assert summary["collection_permille"] == 1000
    assert summary["run"]["completed_on"] == "2027-01-10"
    payment = get_record(conn, get_entity("payment"), int(result["payment_id"]))
    assert payment["reference"] == f"billing-run-{rid(run)}-item-{item['item_id']}"


def test_failure_ladder_retries_then_exhausts(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _run, _invoice, item = _run_with_item(conn, network)
    item_id = int(item["item_id"])
    first = billing_run_ops.attempt_collection(
        conn,
        item_id,
        actor=ACTOR,
        outcome="failure",
        on=date(2027, 1, 10),
        failure_reason="insufficient_funds",
    )
    assert (first["outcome"], first["next_retry_on"]) == ("retry_scheduled", "2027-01-11")
    with pytest.raises(StateError) as early:
        billing_run_ops.attempt_collection(
            conn,
            item_id,
            actor=ACTOR,
            outcome="failure",
            on=date(2027, 1, 10),
            failure_reason="insufficient_funds",
        )
    assert early.value.code == "retry_too_early"
    due = billing_run_ops.due_retries(conn, date(2027, 1, 11))
    assert due["due_count"] == 1
    assert due["amount_at_risk_cents"] == 950
    second = billing_run_ops.attempt_collection(
        conn,
        item_id,
        actor=ACTOR,
        outcome="failure",
        on=date(2027, 1, 11),
        failure_reason="insufficient_funds",
    )
    assert second["next_retry_on"] == "2027-01-14"
    third = billing_run_ops.attempt_collection(
        conn,
        item_id,
        actor=ACTOR,
        outcome="failure",
        on=date(2027, 1, 14),
        failure_reason="card_declined",
    )
    assert third["next_retry_on"] == "2027-01-21"
    final = billing_run_ops.attempt_collection(
        conn,
        item_id,
        actor=ACTOR,
        outcome="failure",
        on=date(2027, 1, 21),
        failure_reason="card_declined",
    )
    assert final["outcome"] == "exhausted"
    assert final["attempts"] == 4
    assert final["run_status"] == "completed"


def test_method_registration_guards(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    with pytest.raises(ValidationError) as no_expiry:
        _card(conn, customer_id, expiry_month=None, expiry_year=None)
    assert no_expiry.value.code == "missing_expiry"
    with pytest.raises(ValidationError) as bad_month:
        _card(conn, customer_id, expiry_month=13)
    assert bad_month.value.code == "bad_expiry"
    with pytest.raises(ValidationError) as negative:
        billing_run_ops.expiring_methods(conn, date(2027, 1, 15), within_days=-1)
    assert negative.value.code == "bad_within_days"
    method = _card(conn, customer_id)
    billing_run_ops.revoke_method(conn, rid(method), actor=ACTOR)
    with pytest.raises(StateError) as revoked:
        billing_run_ops.revoke_method(conn, rid(method), actor=ACTOR)
    assert revoked.value.code == "method_revoked"
    with pytest.raises(StateError) as promote_revoked:
        billing_run_ops.set_default_method(conn, rid(method), actor=ACTOR)
    assert promote_revoked.value.code == "method_not_active"


def test_run_lifecycle_guards_and_collection_report(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    with pytest.raises(ValidationError) as reversed_period:
        billing_run_ops.create_billing_run(
            conn, actor=ACTOR, period_start=JAN[1], period_end=JAN[0]
        )
    assert reversed_period.value.code == "bad_period"
    run, _invoice, item = _run_with_item(conn, network)
    with pytest.raises(StateError) as restart:
        billing_run_ops.start_billing_run(conn, rid(run), actor=ACTOR)
    assert restart.value.code == "run_not_draft"
    with pytest.raises(ValidationError) as bad_outcome:
        billing_run_ops.attempt_collection(
            conn, int(item["item_id"]), actor=ACTOR, outcome="maybe", on=date(2027, 2, 1)
        )
    assert bad_outcome.value.code == "bad_outcome"
    billing_run_ops.attempt_collection(
        conn, int(item["item_id"]), actor=ACTOR, outcome="success", on=date(2027, 2, 1)
    )
    report = billing_run_ops.collection_report(conn, JAN[0], JAN[1])
    assert report["runs"] == 1
    assert report["completed_runs"] == 1
    assert report["collected_count"] == 1
    assert report["collection_permille"] == 1000
    empty = billing_run_ops.collection_report(conn, date(2026, 1, 1), date(2026, 1, 31))
    assert empty["runs"] == 0
    assert empty["collection_permille"] is None


def test_collection_trend_empty_estate(conn: sqlite3.Connection) -> None:
    collection_trend = billing_run_ops.collection_trend(conn, *DECEMBER)
    assert collection_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert collection_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert collection_trend["period_days"] == 31
    assert collection_trend["runs_current"] == 0
    assert collection_trend["runs_delta"] == 0
    assert collection_trend["completed_runs_current"] == 0
    assert collection_trend["completed_runs_delta"] == 0
    assert collection_trend["items_current"] == 0
    assert collection_trend["items_delta"] == 0
    assert collection_trend["metrics_up"] == 0
    assert collection_trend["metrics_down"] == 0
    assert collection_trend["metrics_flat"] == 6


def test_collection_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as collection_trend_refusal:
        billing_run_ops.collection_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert collection_trend_refusal.value.code == "bad_period"


def test_collection_trend_cli(db_path: Path) -> None:
    collection_trend_code, collection_trend_payload, collection_trend_err = run_json(
        db_path, "billing-run", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert collection_trend_code == 0, collection_trend_err
    assert isinstance(collection_trend_payload, dict)
    assert collection_trend_payload["period_days"] == 31
    assert collection_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert collection_trend_payload["metrics_flat"] == 6
