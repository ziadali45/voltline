"""Fraud: signal scoring, holds, expiry sweep, risk view."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, make, run_json
from voltline.domain import fraud_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _case(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    case_values: dict[str, object] = {
        "actor": ACTOR,
        "customer_id": rid(network["customer"]),
        "summary": "Card testing pattern on rapid sessions",
        "opened_on": date(2026, 12, 10),
        "exposure_cents": 25_000,
        **kw,
    }
    return fraud_ops.open_case(conn, **case_values)  # type: ignore[arg-type]


def _signal(conn: sqlite3.Connection, case: Record, **kw: object) -> Record:
    signal_values: dict[str, object] = {
        "actor": ACTOR,
        "kind": "velocity",
        "source": "rule_engine",
        "score": 300,
        "observed_at": datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
        "detail": "14 sessions started in one hour",
        **kw,
    }
    return fraud_ops.add_signal(conn, rid(case), **signal_values)  # type: ignore[arg-type]


def test_open_case_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    assert case["status"] == "open" and case["risk_score"] == 0
    with pytest.raises(StateError) as duplicate:
        _case(conn, network)
    assert duplicate.value.code == "case_already_open"
    assigned = fraud_ops.assign_case(conn, rid(case), actor=ACTOR, assigned_to="investigator-7")
    assert assigned["status"] == "investigating"
    second_case_customer = make(conn, "customer")
    second = _case(conn, network, customer_id=rid(second_case_customer))
    assert second["customer_id"] == rid(second_case_customer)


def test_signal_scoring(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    first = _signal(conn, case)
    assert first["case_risk_score"] == 300
    second = _signal(
        conn,
        case,
        kind="chargeback",
        source="payment_provider",
        score=800,
        detail="Two chargebacks in a week",
    )
    # Scores sum but cap at 1000.
    assert second["case_risk_score"] == 1000
    dismissed = fraud_ops.dismiss_signal(
        conn, rid(second), actor=ACTOR, reason="chargebacks traced to a bank error"
    )
    assert dismissed["case_risk_score"] == 300
    with pytest.raises(StateError) as again:
        fraud_ops.dismiss_signal(conn, rid(second), actor=ACTOR, reason="again")
    assert again.value.code == "signal_dismissed"
    with pytest.raises(ValidationError) as kind:
        _signal(conn, case, kind="vibes")
    assert kind.value.code == "bad_signal_kind"


def test_close_case(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    with pytest.raises(ValidationError) as early:
        fraud_ops.close_case(
            conn,
            rid(case),
            actor=ACTOR,
            outcome="confirmed",
            closed_on=date(2026, 12, 1),
            outcome_note="too early",
        )
    assert early.value.code == "closed_before_opened"
    closed = fraud_ops.close_case(
        conn,
        rid(case),
        actor=ACTOR,
        outcome="confirmed",
        closed_on=date(2026, 12, 20),
        outcome_note="Stolen card confirmed by issuer",
    )
    assert closed["status"] == "confirmed"
    with pytest.raises(StateError, match="add signals"):
        _signal(conn, case)
    reopened = _case(conn, network)
    assert reopened["status"] == "open"


def _hold(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    hold_values: dict[str, object] = {
        "actor": ACTOR,
        "customer_id": rid(network["customer"]),
        "kind": "charging",
        "reason": "velocity investigation",
        "placed_on": date(2026, 12, 10),
        "expires_on": date(2026, 12, 24),
        **kw,
    }
    return fraud_ops.place_hold(conn, **hold_values)  # type: ignore[arg-type]


def test_holds(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    hold = _hold(conn, network, fraud_case_id=rid(case))
    assert hold["status"] == "active"
    with pytest.raises(StateError) as duplicate:
        _hold(conn, network)
    assert duplicate.value.code == "hold_already_active"
    payments = _hold(conn, network, kind="payments")
    assert payments["kind"] == "payments"
    released = fraud_ops.release_hold(
        conn,
        rid(hold),
        actor=ACTOR,
        released_on=date(2026, 12, 15),
        reason="customer verified identity",
    )
    assert released["status"] == "released"
    held_customer = make(conn, "customer")
    with pytest.raises(StateError) as mismatch:
        _hold(
            conn,
            network,
            customer_id=rid(held_customer),
            kind="full_account",
            fraud_case_id=rid(case),
        )
    assert mismatch.value.code == "case_customer_mismatch"


def test_hold_sweep_and_expiring(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _hold(conn, network)
    expiring = fraud_ops.holds_expiring(conn, date(2026, 12, 20), within_days=14)
    assert expiring["hold_count"] == 1
    swept = fraud_ops.sweep_holds(conn, actor=ACTOR, today=date(2026, 12, 25))
    assert swept["expired"] == 1
    again = fraud_ops.sweep_holds(conn, actor=ACTOR, today=date(2026, 12, 26))
    assert again["expired"] == 0


def test_customer_risk_and_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    _signal(conn, case)
    _hold(conn, network, fraud_case_id=rid(case))
    risk = fraud_ops.customer_risk(conn, rid(network["customer"]), date(2026, 12, 12))
    assert risk["live_risk_score"] == 300
    assert risk["active_holds"] == ["charging"]
    assert risk["signals_by_kind"] == {"velocity": 1}
    fraud_ops.close_case(
        conn,
        rid(case),
        actor=ACTOR,
        outcome="cleared",
        closed_on=date(2026, 12, 20),
        outcome_note="Legitimate fleet use",
    )
    report = fraud_ops.fraud_report(conn, *DECEMBER)
    assert report["cases"] == 1
    assert report["confirmed_permille"] == 0
    assert report["signals_by_source"] == {"rule_engine": 1}


def test_fraud_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    case = cli_json(
        db_path,
        "fraud-case",
        "open",
        "--customer-id",
        "1",
        "--summary",
        "Velocity pattern",
        "--opened-on",
        "2026-12-10",
        "--exposure-cents",
        "25000",
    )
    case_id = str(case["id"])
    signal = cli_json(
        db_path,
        "fraud-case",
        "add-signal",
        case_id,
        "--kind",
        "velocity",
        "--source",
        "rule_engine",
        "--score",
        "300",
        "--observed-at",
        "2026-12-10T09:00:00Z",
        "--detail",
        "14 sessions in an hour",
    )
    assert signal["case_risk_score"] == 300
    hold = cli_json(
        db_path,
        "account-hold",
        "place",
        "--customer-id",
        "1",
        "--kind",
        "charging",
        "--reason",
        "investigation",
        "--placed-on",
        "2026-12-10",
        "--expires-on",
        "2026-12-24",
        "--fraud-case-id",
        case_id,
    )
    assert hold["status"] == "active"
    risk = cli_json(db_path, "customer", "fraud-risk", "1", "--today", "2026-12-12")
    assert risk["live_risk_score"] == 300


def test_fraud_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as exposure:
        _case(conn, network, exposure_cents=-1)
    assert exposure.value.code == "bad_exposure"
    case = _case(conn, network)
    with pytest.raises(ValidationError) as source:
        _signal(conn, case, source="rumour")
    assert source.value.code == "bad_signal_source"
    with pytest.raises(ValidationError) as score:
        _signal(conn, case, score=1001)
    assert score.value.code == "bad_signal_score"
    with pytest.raises(ValidationError) as outcome:
        fraud_ops.close_case(
            conn,
            rid(case),
            actor=ACTOR,
            outcome="guilty",
            outcome_note="sure",
            closed_on=date(2026, 12, 11),
        )
    assert outcome.value.code == "bad_outcome"


def test_fraud_trend_empty_estate(conn: sqlite3.Connection) -> None:
    fraud_trend = fraud_ops.fraud_trend(conn, *DECEMBER)
    assert fraud_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert fraud_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert fraud_trend["period_days"] == 31
    assert fraud_trend["cases_current"] == 0
    assert fraud_trend["cases_delta"] == 0
    assert fraud_trend["exposure_cents_current"] == 0
    assert fraud_trend["exposure_cents_delta"] == 0
    assert fraud_trend["signals_current"] == 0
    assert fraud_trend["signals_delta"] == 0
    assert fraud_trend["metrics_up"] == 0
    assert fraud_trend["metrics_down"] == 0
    assert fraud_trend["metrics_flat"] == 3


def test_fraud_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as fraud_trend_refusal:
        fraud_ops.fraud_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert fraud_trend_refusal.value.code == "bad_period"


def test_fraud_trend_cli(db_path: Path) -> None:
    fraud_trend_code, fraud_trend_payload, fraud_trend_err = run_json(
        db_path, "fraud-case", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert fraud_trend_code == 0, fraud_trend_err
    assert isinstance(fraud_trend_payload, dict)
    assert fraud_trend_payload["period_days"] == 31
    assert fraud_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert fraud_trend_payload["metrics_flat"] == 3
