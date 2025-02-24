"""Fraud: signal scoring, holds, expiry sweep, risk view."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, make
from voltline.domain import fraud_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _case(conn: sqlite3.Connection, network: dict[str, Record],
          **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "customer_id": rid(network["customer"]),
        "summary": "Card testing pattern on rapid sessions",
        "opened_on": date(2026, 12, 10), "exposure_cents": 25_000, **kw}
    return fraud_ops.open_case(conn, **values)  # type: ignore[arg-type]


def _signal(conn: sqlite3.Connection, case: Record, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "kind": "velocity", "source": "rule_engine",
        "score": 300,
        "observed_at": datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
        "detail": "14 sessions started in one hour", **kw}
    return fraud_ops.add_signal(conn, rid(case), **values)  # type: ignore[arg-type]


def test_open_case_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    assert case["status"] == "open" and case["risk_score"] == 0
    with pytest.raises(StateError) as duplicate:
        _case(conn, network)
    assert duplicate.value.code == "case_already_open"
    assigned = fraud_ops.assign_case(
        conn, rid(case), actor=ACTOR, assigned_to="investigator-7")
    assert assigned["status"] == "investigating"
    other = make(conn, "customer")
    second = _case(conn, network, customer_id=rid(other))
    assert second["customer_id"] == rid(other)


def test_signal_scoring(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    first = _signal(conn, case)
    assert first["case_risk_score"] == 300
    second = _signal(conn, case, kind="chargeback",
                     source="payment_provider", score=800,
                     detail="Two chargebacks in a week")
    # Scores sum but cap at 1000.
    assert second["case_risk_score"] == 1000
    dismissed = fraud_ops.dismiss_signal(
        conn, rid(second), actor=ACTOR,
        reason="chargebacks traced to a bank error")
    assert dismissed["case_risk_score"] == 300
    with pytest.raises(StateError) as again:
        fraud_ops.dismiss_signal(conn, rid(second), actor=ACTOR,
                                 reason="again")
    assert again.value.code == "signal_dismissed"
    with pytest.raises(ValidationError) as kind:
        _signal(conn, case, kind="vibes")
    assert kind.value.code == "bad_signal_kind"


def test_close_case(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    with pytest.raises(ValidationError) as early:
        fraud_ops.close_case(
            conn, rid(case), actor=ACTOR, outcome="confirmed",
            closed_on=date(2026, 12, 1), outcome_note="too early")
    assert early.value.code == "closed_before_opened"
    closed = fraud_ops.close_case(
        conn, rid(case), actor=ACTOR, outcome="confirmed",
        closed_on=date(2026, 12, 20),
        outcome_note="Stolen card confirmed by issuer")
    assert closed["status"] == "confirmed"
    with pytest.raises(StateError, match="add signals"):
        _signal(conn, case)
    reopened = _case(conn, network)
    assert reopened["status"] == "open"

