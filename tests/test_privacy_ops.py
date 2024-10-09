"""Consent and privacy requests: clocks, identity gate, erasure."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta

import pytest

from conftest import ACTOR
from voltline.domain import privacy_ops
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid

T0 = datetime(2027, 2, 1, 10, 0, tzinfo=UTC)


def _grant(conn: sqlite3.Connection, network: dict[str, Record],
           **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "customer_id": rid(network["customer"]),
        "purpose": "marketing", "source": "app", "at": T0}
    values.update(kw)
    return privacy_ops.record_consent(conn, **values)  # type: ignore[arg-type]


def _open(conn: sqlite3.Connection, network: dict[str, Record],
          **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "customer_id": rid(network["customer"]),
        "kind": "access", "at": T0}
    values.update(kw)
    return privacy_ops.open_privacy_request(conn, **values)  # type: ignore[arg-type]


def test_grant_supersedes_previous_answer(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    first = _grant(conn, network, evidence="app toggle v3")
    second = _grant(conn, network, source="web", at=T0 + timedelta(days=9))
    first_now = get_record(conn, get_entity("consent_record"), rid(first))
    assert first_now["status"] == "superseded"
    status = privacy_ops.consent_status(
        conn, rid(network["customer"]), "marketing", T0 + timedelta(days=10))
    assert status["effective_status"] == "granted"
    assert status["consent_record_id"] == rid(second)
    assert status["source"] == "web"
    never = privacy_ops.consent_status(
        conn, rid(network["customer"]), "analytics", T0)
    assert never["effective_status"] == "never_asked"
    assert never["consent_record_id"] is None


def test_expiry_judged_at_read_time_without_a_sweep(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _grant(conn, network, purpose="location_history",
           expires_at=T0 + timedelta(days=30))
    before = privacy_ops.consent_status(
        conn, rid(network["customer"]), "location_history",
        T0 + timedelta(days=29))
    assert before["effective_status"] == "granted"
    after = privacy_ops.consent_status(
        conn, rid(network["customer"]), "location_history",
        T0 + timedelta(days=31))
    assert after["effective_status"] == "expired"
    overview = privacy_ops.consent_overview(conn, T0 + timedelta(days=31))
    assert overview["by_purpose"]["location_history"]["expired"] == 1
    assert overview["granted_total"] == 0
    with pytest.raises(ValidationError) as backwards:
        _grant(conn, network, purpose="analytics",
               expires_at=T0 - timedelta(days=1))
    assert backwards.value.code == "expiry_before_grant"


def test_withdrawal_stamps_and_refuses_when_nothing_live(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _grant(conn, network, purpose="partner_offers")
    withdrawn = privacy_ops.withdraw_consent(
        conn, actor=ACTOR, customer_id=rid(network["customer"]),
        purpose="partner_offers", at=T0 + timedelta(days=3))
    assert withdrawn["status"] == "withdrawn"
    assert withdrawn["withdrawn_at"] == "2027-02-04T10:00:00Z"
    with pytest.raises(StateError) as again:
        privacy_ops.withdraw_consent(
            conn, actor=ACTOR, customer_id=rid(network["customer"]),
            purpose="partner_offers", at=T0 + timedelta(days=4))
    assert again.value.code == "no_live_consent"
    status = privacy_ops.consent_status(
        conn, rid(network["customer"]), "partner_offers", T0 + timedelta(days=5))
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
            conn, rid(request), actor=ACTOR, summary="export sent",
            export_reference="EXP-1", at=T0 + timedelta(days=2))
    assert unverified.value.code == "not_in_progress"
    privacy_ops.request_identity(conn, rid(request), actor=ACTOR)
    verified = privacy_ops.verify_request_identity(
        conn, rid(request), actor=ACTOR, method="document",
        at=T0 + timedelta(days=4))
    assert verified["status"] == "in_progress"
    assert verified["identity_method"] == "document"
    with pytest.raises(ValidationError) as no_export:
        privacy_ops.complete_privacy_request(
            conn, rid(request), actor=ACTOR, summary="export sent",
            at=T0 + timedelta(days=5))
    assert no_export.value.code == "missing_export_reference"
    done = privacy_ops.complete_privacy_request(
        conn, rid(request), actor=ACTOR, summary="export sent",
        export_reference="EXP-2027-0042", at=T0 + timedelta(days=6))
    assert done["met_deadline"] is True
    assert done["days_taken"] == 6
    assert done["request"]["export_reference"] == "EXP-2027-0042"


def test_extension_once_and_never_after_the_due_date(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    request = _open(conn, network, kind="portability")
    extended = privacy_ops.extend_request_deadline(
        conn, rid(request), actor=ACTOR,
        reason="five years of roaming records to assemble",
        today=date(2027, 2, 20))
    assert extended["due_on"] == "2027-05-02"
    assert extended["deadline_extended"] == 1
    with pytest.raises(StateError) as twice:
        privacy_ops.extend_request_deadline(
            conn, rid(request), actor=ACTOR, reason="still hard",
            today=date(2027, 3, 1))
    assert twice.value.code == "already_extended"
    late = _open(conn, network, kind="restriction")
    with pytest.raises(StateError) as overdue:
        privacy_ops.extend_request_deadline(
            conn, rid(late), actor=ACTOR, reason="forgot",
            today=date(2027, 3, 10))
    assert overdue.value.code == "extend_overdue"


