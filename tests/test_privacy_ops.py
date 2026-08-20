"""Consent and privacy requests: clocks, identity gate, erasure."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, make
from voltline.domain import privacy_ops, subscription_ops
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid

T0 = datetime(2027, 2, 1, 10, 0, tzinfo=UTC)


def _grant(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return privacy_ops.record_consent(
        conn,
        **{
            "actor": ACTOR,
            "customer_id": rid(network["customer"]),
            "purpose": "marketing",
            "source": "app",
            "at": T0,
            **kw,
        },
    )  # type: ignore[arg-type]


def _open(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return privacy_ops.open_privacy_request(
        conn,
        **{
            "actor": ACTOR,
            "customer_id": rid(network["customer"]),
            "kind": "access",
            "at": T0,
            **kw,
        },
    )  # type: ignore[arg-type]


def test_grant_supersedes_previous_answer(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    first = _grant(conn, network, evidence="app toggle v3")
    second = _grant(conn, network, source="web", at=T0 + timedelta(days=9))
    first_now = get_record(conn, get_entity("consent_record"), rid(first))
    assert first_now["status"] == "superseded"
    status = privacy_ops.consent_status(
        conn, rid(network["customer"]), "marketing", T0 + timedelta(days=10)
    )
    assert status["effective_status"] == "granted"
    assert status["consent_record_id"] == rid(second)
    assert status["source"] == "web"
    never = privacy_ops.consent_status(conn, rid(network["customer"]), "analytics", T0)
    assert never["effective_status"] == "never_asked"
    assert never["consent_record_id"] is None


def test_expiry_judged_at_read_time_without_a_sweep(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _grant(conn, network, purpose="location_history", expires_at=T0 + timedelta(days=30))
    before = privacy_ops.consent_status(
        conn, rid(network["customer"]), "location_history", T0 + timedelta(days=29)
    )
    assert before["effective_status"] == "granted"
    after = privacy_ops.consent_status(
        conn, rid(network["customer"]), "location_history", T0 + timedelta(days=31)
    )
    assert after["effective_status"] == "expired"
    overview = privacy_ops.consent_overview(conn, T0 + timedelta(days=31))
    assert overview["by_purpose"]["location_history"]["expired"] == 1
    assert overview["granted_total"] == 0
    with pytest.raises(ValidationError) as backwards:
        _grant(conn, network, purpose="analytics", expires_at=T0 - timedelta(days=1))
    assert backwards.value.code == "expiry_before_grant"


def test_withdrawal_stamps_and_refuses_when_nothing_live(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _grant(conn, network, purpose="partner_offers")
    withdrawn = privacy_ops.withdraw_consent(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        purpose="partner_offers",
        at=T0 + timedelta(days=3),
    )
    assert withdrawn["status"] == "withdrawn"
    assert withdrawn["withdrawn_at"] == "2027-02-04T10:00:00Z"
    with pytest.raises(StateError) as again:
        privacy_ops.withdraw_consent(
            conn,
            actor=ACTOR,
            customer_id=rid(network["customer"]),
            purpose="partner_offers",
            at=T0 + timedelta(days=4),
        )
    assert again.value.code == "no_live_consent"
    status = privacy_ops.consent_status(
        conn, rid(network["customer"]), "partner_offers", T0 + timedelta(days=5)
    )
    assert status["effective_status"] == "withdrawn"


def test_request_clock_is_thirty_days_and_duplicates_refuse(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    request = _open(conn, network)
    assert request["due_on"] == "2027-03-03"
    assert request["status"] == "received"
    with pytest.raises(StateError) as duplicate:
        _open(conn, network, at=T0 + timedelta(days=1))
    assert duplicate.value.code == "request_already_open"
    other_kind = _open(conn, network, kind="rectification")
    assert other_kind["kind"] == "rectification"
    with pytest.raises(ValidationError):
        _open(conn, network, kind="forget_everything")


def test_identity_gate_blocks_completion(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    request = _open(conn, network)
    with pytest.raises(StateError) as unverified:
        privacy_ops.complete_privacy_request(
            conn,
            rid(request),
            actor=ACTOR,
            summary="export sent",
            export_reference="EXP-1",
            at=T0 + timedelta(days=2),
        )
    assert unverified.value.code == "not_in_progress"
    privacy_ops.request_identity(conn, rid(request), actor=ACTOR)
    verified = privacy_ops.verify_request_identity(
        conn, rid(request), actor=ACTOR, method="document", at=T0 + timedelta(days=4)
    )
    assert verified["status"] == "in_progress"
    assert verified["identity_method"] == "document"
    with pytest.raises(ValidationError) as no_export:
        privacy_ops.complete_privacy_request(
            conn, rid(request), actor=ACTOR, summary="export sent", at=T0 + timedelta(days=5)
        )
    assert no_export.value.code == "missing_export_reference"
    done = privacy_ops.complete_privacy_request(
        conn,
        rid(request),
        actor=ACTOR,
        summary="export sent",
        export_reference="EXP-2027-0042",
        at=T0 + timedelta(days=6),
    )
    assert done["met_deadline"] is True
    assert done["days_taken"] == 6
    assert done["request"]["export_reference"] == "EXP-2027-0042"


def test_extension_once_and_never_after_the_due_date(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    request = _open(conn, network, kind="portability")
    extended = privacy_ops.extend_request_deadline(
        conn,
        rid(request),
        actor=ACTOR,
        reason="five years of roaming records to assemble",
        today=date(2027, 2, 20),
    )
    assert extended["due_on"] == "2027-05-02"
    assert extended["deadline_extended"] == 1
    with pytest.raises(StateError) as twice:
        privacy_ops.extend_request_deadline(
            conn, rid(request), actor=ACTOR, reason="still hard", today=date(2027, 3, 1)
        )
    assert twice.value.code == "already_extended"
    late = _open(conn, network, kind="restriction")
    with pytest.raises(StateError) as overdue:
        privacy_ops.extend_request_deadline(
            conn, rid(late), actor=ACTOR, reason="forgot", today=date(2027, 3, 10)
        )
    assert overdue.value.code == "extend_overdue"


def test_erasure_anonymises_and_withdraws_consents(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    _grant(conn, network)
    request = _open(conn, network, kind="erasure")
    privacy_ops.verify_request_identity(
        conn, rid(request), actor=ACTOR, method="in_person", at=T0 + timedelta(days=1)
    )
    done = privacy_ops.complete_privacy_request(
        conn,
        rid(request),
        actor=ACTOR,
        summary="account anonymised, sessions retained de-identified",
        at=T0 + timedelta(days=2),
    )
    assert done["request"]["status"] == "completed"
    customer = get_record(conn, get_entity("customer"), customer_id)
    assert customer["name"] == f"Erased customer {customer_id}"
    assert customer["email"] == f"erased-{customer_id}@invalid.example"
    assert customer["phone"] is None
    assert customer["status"] == "closed"
    consent = privacy_ops.consent_status(conn, customer_id, "marketing", T0)
    assert consent["effective_status"] == "withdrawn"


def test_erasure_refuses_open_balance_and_live_subscription(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    plan = subscription_ops.create_plan(
        conn,
        actor=ACTOR,
        code="PRIV-1",
        name="Privacy Plan",
        monthly_fee_cents=900,
        included_energy_mwh=10_000_000,
        overage_rate_cents_per_kwh=40,
    )
    subscription_ops.activate_plan(conn, rid(plan), actor=ACTOR)
    subscription_ops.subscribe(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        plan_id=rid(plan),
        starts_on=date(2027, 2, 1),
    )
    request = _open(conn, network, kind="erasure")
    privacy_ops.verify_request_identity(
        conn, rid(request), actor=ACTOR, method="account_login", at=T0 + timedelta(hours=2)
    )
    with pytest.raises(StateError) as balance:
        privacy_ops.complete_privacy_request(
            conn, rid(request), actor=ACTOR, summary="erase", at=T0 + timedelta(days=1)
        )
    assert balance.value.code == "erasure_balance_open"


def test_rejection_records_the_exemption(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    request = _open(conn, network, kind="erasure")
    with pytest.raises(ValidationError):
        privacy_ops.reject_privacy_request(conn, rid(request), actor=ACTOR, reason="  ", at=T0)
    rejected = privacy_ops.reject_privacy_request(
        conn,
        rid(request),
        actor=ACTOR,
        reason="tax records must be retained for seven years",
        at=T0 + timedelta(days=3),
    )
    assert rejected["status"] == "rejected"
    assert "tax records" in str(rejected["rejection_reason"])
    reopened = _open(conn, network, kind="erasure", at=T0 + timedelta(days=30))
    assert reopened["status"] == "received"


def test_overdue_and_due_soon_split(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    old = _open(conn, network, at=datetime(2027, 1, 5, tzinfo=UTC))
    soon_customer = make(conn, "customer")
    privacy_ops.open_privacy_request(
        conn,
        actor=ACTOR,
        customer_id=rid(soon_customer),
        kind="access",
        at=datetime(2027, 2, 10, tzinfo=UTC),
    )
    report = privacy_ops.overdue_privacy_requests(conn, date(2027, 3, 8))
    assert report["overdue_count"] == 1
    assert report["overdue"][0]["request_id"] == rid(old)
    assert report["overdue"][0]["days_overdue"] == 32
    assert report["overdue"][0]["awaiting_identity"] is True
    assert report["due_soon_count"] == 1
    assert report["due_within_7_days"][0]["days_overdue"] == 0


def test_privacy_report_and_customer_summary(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _grant(conn, network, purpose="analytics")
    request = _open(conn, network)
    privacy_ops.verify_request_identity(
        conn, rid(request), actor=ACTOR, method="signed_form", at=T0 + timedelta(days=1)
    )
    privacy_ops.complete_privacy_request(
        conn,
        rid(request),
        actor=ACTOR,
        summary="export delivered",
        export_reference="EXP-9",
        at=T0 + timedelta(days=11),
    )
    _open(conn, network, kind="restriction", at=T0 + timedelta(days=2))
    report = privacy_ops.privacy_report(conn, date(2027, 2, 1), date(2027, 2, 28))
    assert report["received"] == 2
    assert report["by_kind"]["access"] == 1
    assert report["by_kind"]["restriction"] == 1
    assert report["completed"] == 1
    assert report["on_time_permille"] == 1000
    assert report["median_days_to_complete"] == 11
    summary = privacy_ops.customer_privacy_summary(
        conn, rid(network["customer"]), T0 + timedelta(days=12)
    )
    assert summary["consents"]["analytics"] == "granted"
    assert summary["consents"]["marketing"] == "never_asked"
    assert summary["open_requests"] == 1
    assert len(summary["requests"]) == 2


def test_privacy_cli_round_trip(db_path: Path) -> None:
    customer = cli_json(
        db_path, "customer", "create", "--name", "Omar", "--email", "omar@example.com"
    )
    granted = cli_json(
        db_path,
        "consent-record",
        "grant",
        "--customer-id",
        str(customer["id"]),
        "--purpose",
        "roaming_share",
        "--source",
        "app",
        "--at",
        "2027-02-01T10:00:00Z",
        "--expires-at",
        "2027-08-01T10:00:00Z",
    )
    assert granted["status"] == "granted"
    status = cli_json(
        db_path,
        "consent-record",
        "status",
        "--customer-id",
        str(customer["id"]),
        "--purpose",
        "roaming_share",
        "--at",
        "2027-09-01T10:00:00Z",
    )
    assert status["effective_status"] == "expired"
    request = cli_json(
        db_path,
        "privacy-request",
        "open",
        "--customer-id",
        str(customer["id"]),
        "--kind",
        "access",
        "--at",
        "2027-02-01T10:00:00Z",
    )
    assert request["due_on"] == "2027-03-03"
    cli_json(
        db_path,
        "privacy-request",
        "verify-identity",
        str(request["id"]),
        "--method",
        "account_login",
        "--at",
        "2027-02-02T10:00:00Z",
    )
    done = cli_json(
        db_path,
        "privacy-request",
        "complete",
        str(request["id"]),
        "--summary",
        "export delivered",
        "--export-reference",
        "EXP-CLI-1",
        "--at",
        "2027-02-12T10:00:00Z",
    )
    assert done["days_taken"] == 11
    overdue = cli_json(db_path, "privacy-request", "overdue", "--today", "2027-04-01")
    assert overdue["overdue_count"] == 0


def test_privacy_guard_paths(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as purpose:
        _grant(conn, network, purpose="telepathy")
    assert purpose.value.code == "bad_purpose"
    with pytest.raises(ValidationError) as expiry:
        _grant(conn, network, expires_at=T0 - timedelta(days=1))
    assert expiry.value.code == "expiry_before_grant"
    with pytest.raises(ValidationError) as kind:
        _open(conn, network, kind="forget_everything")
    assert kind.value.code == "bad_request_kind"
    request = _open(conn, network)
    with pytest.raises(ValidationError) as verify_early:
        privacy_ops.verify_request_identity(
            conn, rid(request), actor=ACTOR, method="document", at=T0 - timedelta(days=1)
        )
    assert verify_early.value.code == "verify_before_receipt"
    privacy_ops.verify_request_identity(
        conn, rid(request), actor=ACTOR, method="document", at=T0 + timedelta(days=1)
    )
    with pytest.raises(StateError) as verify_twice:
        privacy_ops.verify_request_identity(
            conn, rid(request), actor=ACTOR, method="document", at=T0 + timedelta(days=2)
        )
    assert verify_twice.value.code == "verify_too_late"
    with pytest.raises(ValidationError) as missing_export:
        privacy_ops.complete_privacy_request(
            conn, rid(request), actor=ACTOR, summary="Export prepared", at=T0 + timedelta(days=5)
        )
    assert missing_export.value.code == "missing_export_reference"
    completed = privacy_ops.complete_privacy_request(
        conn,
        rid(request),
        actor=ACTOR,
        summary="Export delivered",
        export_reference="EXPORT-2027-001",
        at=T0 + timedelta(days=5),
    )
    assert completed["request"]["status"] == "completed"
    assert completed["met_deadline"] is True
    with pytest.raises(StateError) as extend_closed:
        privacy_ops.extend_request_deadline(
            conn, rid(request), actor=ACTOR, reason="complex", today=date(2027, 2, 7)
        )
    assert extend_closed.value.code == "request_closed"
    with pytest.raises(StateError) as reject_closed:
        privacy_ops.reject_privacy_request(
            conn, rid(request), actor=ACTOR, reason="exempt", at=T0 + timedelta(days=6)
        )
    assert reject_closed.value.code == "request_closed"


def test_consent_overview_counts_live_answers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _grant(conn, network)
    _grant(conn, network, purpose="analytics", source="web")
    privacy_ops.withdraw_consent(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        purpose="analytics",
        at=T0 + timedelta(days=3),
    )
    overview = privacy_ops.consent_overview(conn, at=T0 + timedelta(days=4))
    assert overview["by_purpose"]["marketing"]["granted"] == 1
    assert overview["by_purpose"]["analytics"]["withdrawn"] == 1
    assert overview["granted_total"] == 1
    summary = privacy_ops.customer_privacy_summary(
        conn, rid(network["customer"]), at=T0 + timedelta(days=4)
    )
    assert summary["customer_id"] == rid(network["customer"])
    assert summary["consents"]["marketing"] == "granted"
    assert summary["consents"]["analytics"] == "withdrawn"
