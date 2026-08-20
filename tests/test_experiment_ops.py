"""Pricing experiments: deterministic assignment, lift, decisions."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, charge_customer, cli_json, make, run_json
from voltline.domain import experiment_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid

START = date(2026, 12, 1)
END = date(2026, 12, 31)


def _experiment(conn: sqlite3.Connection, name: str = "offpeak-10", **kw: object) -> Record:
    return experiment_ops.draft_experiment(
        conn,
        **{
            "actor": ACTOR,
            "name": name,
            "hypothesis": "10% off-peak discount lifts revenue per driver",
            "treatment_discount_bps": 1_000,
            "allocation_permille": 500,
            "starts_on": START,
            "ends_on": END,
            **kw,
        },
    )  # type: ignore[arg-type]


def _running(conn: sqlite3.Connection, name: str = "offpeak-10", **kw: object) -> Record:
    experiment = _experiment(conn, name, **kw)
    return experiment_ops.start_experiment(conn, rid(experiment), actor=ACTOR, today=START)


def test_draft_validation_and_window(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as hypothesis:
        _experiment(conn, hypothesis="  ")
    assert hypothesis.value.code == "blank_hypothesis"
    with pytest.raises(ValidationError) as allocation:
        _experiment(conn, allocation_permille=1000)
    assert allocation.value.code == "bad_allocation"
    experiment = _experiment(conn)
    with pytest.raises(StateError) as duplicate:
        _experiment(conn)
    assert duplicate.value.code == "experiment_taken"
    with pytest.raises(StateError) as late:
        experiment_ops.start_experiment(conn, rid(experiment), actor=ACTOR, today=date(2027, 1, 15))
    assert late.value.code == "experiment_window_passed"


def test_assignment_is_deterministic_and_idempotent(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    experiment = _running(conn)
    first = experiment_ops.assign_customer(
        conn, rid(experiment), actor=ACTOR, customer_id=customer_id, on=START
    )
    second = experiment_ops.assign_customer(
        conn, rid(experiment), actor=ACTOR, customer_id=customer_id, on=date(2026, 12, 20)
    )
    assert rid(second) == rid(first)
    assert second["variant"] == first["variant"]
    assert first["bucket"] == experiment_ops.bucket_for(rid(experiment), customer_id)
    expected_variant = "treatment" if int(first["bucket"]) < 500 else "control"  # type: ignore[arg-type]
    assert first["variant"] == expected_variant
    view = experiment_ops.customer_variant(conn, rid(experiment), customer_id)
    assert view["variant"] == expected_variant
    assert view["discount_bps"] == (1_000 if expected_variant == "treatment" else 0)
    stranger = make(conn, "customer")
    unassigned = experiment_ops.customer_variant(conn, rid(experiment), rid(stranger))
    assert unassigned["variant"] is None
    assert unassigned["discount_bps"] == 0


def test_assignment_requires_running_experiment(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    draft = _experiment(conn, "not-started")
    with pytest.raises(StateError) as refused:
        experiment_ops.assign_customer(
            conn, rid(draft), actor=ACTOR, customer_id=rid(network["customer"]), on=START
        )
    assert refused.value.code == "experiment_not_running"
    running = _running(conn, "paused-one")
    experiment_ops.pause_experiment(conn, rid(running), actor=ACTOR)
    with pytest.raises(StateError):
        experiment_ops.assign_customer(
            conn, rid(running), actor=ACTOR, customer_id=rid(network["customer"]), on=START
        )
    experiment_ops.resume_experiment(conn, rid(running), actor=ACTOR, today=date(2026, 12, 10))
    assigned = experiment_ops.assign_customer(
        conn, rid(running), actor=ACTOR, customer_id=rid(network["customer"]), on=date(2026, 12, 10)
    )
    assert assigned["assigned_on"] == "2026-12-10"
    with pytest.raises(ValidationError) as outside:
        experiment_ops.assign_customer(
            conn,
            rid(running),
            actor=ACTOR,
            customer_id=rid(make(conn, "customer")),
            on=date(2027, 1, 5),
        )
    assert outside.value.code == "assign_outside_window"


def test_results_lift_from_revenue_per_assigned_driver(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    experiment = _running(conn, "lift-test")
    assignments = []
    for _seat in range(40):
        customer = make(conn, "customer")
        assignments.append(
            experiment_ops.assign_customer(
                conn, rid(experiment), actor=ACTOR, customer_id=rid(customer), on=START
            )
        )
    treatment = [a for a in assignments if a["variant"] == "treatment"]
    control = [a for a in assignments if a["variant"] == "control"]
    assert treatment and control
    hour = 0
    for assignment in control:
        charge_customer(
            conn,
            network,
            int(assignment["customer_id"]),  # type: ignore[arg-type]
            datetime(2026, 12, 2, tzinfo=UTC) + timedelta(hours=hour),
            end_meter=21_000_000,
        )
        hour += 2
    for assignment in treatment:
        for _repeat in range(2):
            charge_customer(
                conn,
                network,
                int(assignment["customer_id"]),  # type: ignore[arg-type]
                datetime(2026, 12, 2, tzinfo=UTC) + timedelta(hours=hour),
                end_meter=21_000_000,
            )
            hour += 2
    results = experiment_ops.experiment_results(conn, rid(experiment))
    assert results["control"]["assigned_customers"] == len(control)
    assert results["treatment"]["assigned_customers"] == len(treatment)
    assert results["control"]["revenue_per_assigned_cents"] == 950
    assert results["treatment"]["revenue_per_assigned_cents"] == 1_900
    assert results["lift_permille"] == 1000
    assert results["control"]["activation_permille"] == 1000
    assert results["declared_allocation_permille"] == 500
    assert results["actual_allocation_permille"] == len(treatment) * 25
    assert results["warnings"] == [] or all(
        "under the 30 minimum" in warning for warning in results["warnings"]
    )


def test_small_sample_warning_is_named(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    experiment = _running(conn, "tiny-test")
    experiment_ops.assign_customer(
        conn, rid(experiment), actor=ACTOR, customer_id=rid(network["customer"]), on=START
    )
    results = experiment_ops.experiment_results(conn, rid(experiment))
    assert len(results["warnings"]) == 2
    assert results["lift_permille"] is None
    empty_side = "control" if results["treatment"]["assigned_customers"] else "treatment"
    assert results[empty_side]["revenue_per_assigned_cents"] is None


def test_conclude_records_decision_with_results(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    experiment = _running(conn, "decide-me")
    experiment_ops.assign_customer(
        conn, rid(experiment), actor=ACTOR, customer_id=rid(network["customer"]), on=START
    )
    with pytest.raises(ValidationError) as decision:
        experiment_ops.conclude_experiment(
            conn,
            rid(experiment),
            actor=ACTOR,
            decision="ship-it",
            summary="looks good",
            on=date(2026, 12, 31),
        )
    assert decision.value.code == "bad_decision"
    concluded = experiment_ops.conclude_experiment(
        conn,
        rid(experiment),
        actor=ACTOR,
        decision="inconclusive",
        summary="one driver is not evidence either way",
        on=date(2026, 12, 31),
    )
    assert concluded["experiment"]["status"] == "concluded"
    assert concluded["experiment"]["decision"] == "inconclusive"
    assert concluded["results"]["warnings"]
    view = experiment_ops.customer_variant(conn, rid(experiment), rid(network["customer"]))
    assert view["discount_bps"] == 0
    with pytest.raises(StateError):
        experiment_ops.conclude_experiment(
            conn,
            rid(experiment),
            actor=ACTOR,
            decision="adopt",
            summary="again",
            on=date(2027, 1, 2),
        )


def test_experiment_report_by_status_and_decision(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    running = _running(conn, "report-running")
    experiment_ops.assign_customer(
        conn, rid(running), actor=ACTOR, customer_id=rid(network["customer"]), on=START
    )
    _experiment(conn, "report-draft")
    report = experiment_ops.experiment_report(conn, START, END)
    assert report["by_status"] == {"running": 1, "draft": 1}
    assert report["total_assigned"] == 1
    assert [e["name"] for e in report["experiments"]] == ["report-running", "report-draft"]


def test_experiment_cli_round_trip(db_path: Path) -> None:
    customer = cli_json(
        db_path, "customer", "create", "--name", "Lena", "--email", "lena@example.com"
    )
    experiment = cli_json(
        db_path,
        "pricing-experiment",
        "draft",
        "--name",
        "cli-offpeak",
        "--hypothesis",
        "discount lifts off-peak use",
        "--treatment-discount-bps",
        "1000",
        "--allocation-permille",
        "500",
        "--starts-on",
        "2026-12-01",
        "--ends-on",
        "2026-12-31",
    )
    cli_json(db_path, "pricing-experiment", "start", str(experiment["id"]), "--today", "2026-12-01")
    assigned = cli_json(
        db_path,
        "pricing-experiment",
        "assign",
        str(experiment["id"]),
        "--customer-id",
        str(customer["id"]),
        "--on",
        "2026-12-01",
    )
    assert assigned["variant"] in ("control", "treatment")
    view = cli_json(
        db_path,
        "pricing-experiment",
        "variant",
        str(experiment["id"]),
        "--customer-id",
        str(customer["id"]),
    )
    assert view["variant"] == assigned["variant"]
    results = cli_json(db_path, "pricing-experiment", "results", str(experiment["id"]))
    assert results["declared_allocation_permille"] == 500
    concluded = cli_json(
        db_path,
        "pricing-experiment",
        "conclude",
        str(experiment["id"]),
        "--decision",
        "inconclusive",
        "--summary",
        "sample too small",
        "--on",
        "2026-12-31",
    )
    assert concluded["experiment"]["decision"] == "inconclusive"


def test_experiment_lifecycle_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as window:
        _experiment(conn, "backwards", ends_on=START)
    assert window.value.code == "bad_experiment_window"
    with pytest.raises(ValidationError) as discount:
        _experiment(conn, "too-deep", treatment_discount_bps=9_500)
    assert discount.value.code == "bad_discount"
    scoped = _experiment(conn, "tariff-scoped", tariff_id=rid(network["tariff"]))
    assert scoped["tariff_id"] == rid(network["tariff"])
    with pytest.raises(StateError) as pause_draft:
        experiment_ops.pause_experiment(conn, rid(scoped), actor=ACTOR)
    assert pause_draft.value.code == "experiment_not_running"
    with pytest.raises(StateError) as resume_draft:
        experiment_ops.resume_experiment(conn, rid(scoped), actor=ACTOR, today=START)
    assert resume_draft.value.code == "experiment_not_paused"
    experiment_ops.start_experiment(conn, rid(scoped), actor=ACTOR, today=START)
    with pytest.raises(StateError) as restart:
        experiment_ops.start_experiment(conn, rid(scoped), actor=ACTOR, today=START)
    assert restart.value.code == "experiment_not_draft"
    suspended = make(
        conn, "customer", name="Suspended Driver", email="suspended@example.com", status="suspended"
    )
    with pytest.raises(StateError) as inactive:
        experiment_ops.assign_customer(
            conn, rid(scoped), actor=ACTOR, customer_id=rid(suspended), on=START
        )
    assert inactive.value.code == "customer_not_active"
    experiment_ops.pause_experiment(conn, rid(scoped), actor=ACTOR)
    with pytest.raises(StateError) as late_resume:
        experiment_ops.resume_experiment(conn, rid(scoped), actor=ACTOR, today=date(2027, 1, 15))
    assert late_resume.value.code == "experiment_window_passed"
    with pytest.raises(ValidationError) as report_period:
        experiment_ops.experiment_report(conn, date(2027, 2, 1), date(2027, 1, 1))
    assert report_period.value.code == "bad_period"


def test_experiment_trend_empty_estate(conn: sqlite3.Connection) -> None:
    experiment_trend = experiment_ops.experiment_trend(conn, *DECEMBER)
    assert experiment_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert experiment_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert experiment_trend["period_days"] == 31
    assert experiment_trend["total_assigned_current"] == 0
    assert experiment_trend["total_assigned_delta"] == 0
    assert experiment_trend["metrics_up"] == 0
    assert experiment_trend["metrics_down"] == 0
    assert experiment_trend["metrics_flat"] == 1


def test_experiment_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as experiment_trend_refusal:
        experiment_ops.experiment_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert experiment_trend_refusal.value.code == "bad_period"


def test_experiment_trend_cli(db_path: Path) -> None:
    experiment_trend_code, experiment_trend_payload, experiment_trend_err = run_json(
        db_path, "pricing-experiment", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert experiment_trend_code == 0, experiment_trend_err
    assert isinstance(experiment_trend_payload, dict)
    assert experiment_trend_payload["period_days"] == 31
    assert experiment_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert experiment_trend_payload["metrics_flat"] == 1
