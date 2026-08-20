"""Pricing experiment operations: assignment, results, decisions.

Assignment buckets hash the experiment and customer ids, so a
driver's variant is stable across visits, devices and
re-assignments, and the split lands near the declared
allocation without a random draw anyone has to trust.
Re-assigning an already-assigned customer returns the existing
assignment rather than re-rolling: a driver who saw the
treatment price yesterday is treatment for the whole test.

Results read completed sessions of assigned customers inside
the experiment window. Lift is revenue per assigned customer,
treatment against control — per-session revenue would reward a
variant that merely scares away small sessions — and the
report names its own sample weakness instead of dressing a
twelve-driver test in permille precision.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    checked_period,
    count_by,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_text,
)
from voltline.domain.family import period_trend, refuse_invalid
from voltline.errors import StateError
from voltline.money import round_ratio
from voltline.store import Record, transaction

_MIN_SAMPLE = 30


def bucket_for(experiment_id: int, customer_id: int) -> int:
    """Stable 0..999 bucket for one customer in one experiment."""
    digest = hashlib.sha256(f"voltline-exp:{experiment_id}:{customer_id}".encode())
    return int.from_bytes(digest.digest()[:4], "big") % 1000


def draft_experiment(
    conn: sqlite3.Connection,
    *,
    actor: str,
    name: str,
    hypothesis: str,
    treatment_discount_bps: int,
    allocation_permille: int,
    starts_on: date,
    ends_on: date,
    tariff_id: int | None = None,
) -> Record:
    """Draft a price test with its hypothesis stated before results exist."""
    name = require_text(name, "an experiment needs its name", code="blank_name")
    hypothesis = require_text(
        hypothesis,
        "an experiment without a hypothesis is a price change "
        "looking for a justification afterwards",
        code="blank_hypothesis",
    )
    refuse_invalid(
        ends_on <= starts_on,
        f"experiment ends {ends_on} no later than it starts {starts_on}",
        code="bad_experiment_window",
    )
    refuse_invalid(
        not (0 <= treatment_discount_bps <= 9000),
        "treatment discount must be 0..9000 bps",
        code="bad_discount",
    )
    refuse_invalid(
        not (1 <= allocation_permille <= 999),
        "allocation must leave both variants populated: 1..999 permille",
        code="bad_allocation",
    )
    with transaction(conn):
        if tariff_id is not None:
            load(conn, "tariff", tariff_id)
        refuse_if_exists(
            conn,
            "SELECT id FROM pricing_experiments WHERE name = ?",
            (name,),
            f"experiment name {name!r} already exists as experiment {{id}}",
            code="experiment_taken",
        )
        return insert(
            conn,
            "pricing_experiment",
            actor,
            tariff_id=tariff_id,
            name=name,
            hypothesis=hypothesis,
            status="draft",
            treatment_discount_bps=treatment_discount_bps,
            allocation_permille=allocation_permille,
            starts_on=starts_on.isoformat(),
            ends_on=ends_on.isoformat(),
        )


def _experiment(conn: sqlite3.Connection, experiment_id: int) -> Record:
    return load(conn, "pricing_experiment", experiment_id)


def start_experiment(
    conn: sqlite3.Connection, experiment_id: int, *, actor: str, today: date
) -> Record:
    """Start a drafted experiment inside its declared window."""
    with transaction(conn):
        starting = _experiment(conn, experiment_id)
        if as_str(starting, "status") != "draft":
            raise StateError(
                f"experiment {experiment_id} is {starting['status']}, not a draft",
                code="experiment_not_draft",
            )
        if today.isoformat() > as_str(starting, "ends_on"):
            raise StateError(
                f"experiment window ended {starting['ends_on']}; starting it now tests nothing",
                code="experiment_window_passed",
            )
        return apply(conn, "pricing_experiment", experiment_id, actor, status="running")


def pause_experiment(conn: sqlite3.Connection, experiment_id: int, *, actor: str) -> Record:
    """Pause assignment; existing variants keep their prices."""
    with transaction(conn):
        running = _experiment(conn, experiment_id)
        if as_str(running, "status") != "running":
            raise StateError(
                f"experiment {experiment_id} is {running['status']}, not running",
                code="experiment_not_running",
            )
        return apply(conn, "pricing_experiment", experiment_id, actor, status="paused")


def resume_experiment(
    conn: sqlite3.Connection, experiment_id: int, *, actor: str, today: date
) -> Record:
    """Resume a paused experiment still inside its window."""
    with transaction(conn):
        paused = _experiment(conn, experiment_id)
        if as_str(paused, "status") != "paused":
            raise StateError(
                f"experiment {experiment_id} is {paused['status']}, not paused",
                code="experiment_not_paused",
            )
        if today.isoformat() > as_str(paused, "ends_on"):
            raise StateError(
                f"experiment window ended {paused['ends_on']}; conclude it with what it measured",
                code="experiment_window_passed",
            )
        return apply(conn, "pricing_experiment", experiment_id, actor, status="running")


def assign_customer(
    conn: sqlite3.Connection, experiment_id: int, *, actor: str, customer_id: int, on: date
) -> Record:
    """Assign a customer to their deterministic variant, idempotently."""
    with transaction(conn):
        experiment = _experiment(conn, experiment_id)
        if as_str(experiment, "status") != "running":
            raise StateError(
                f"experiment {experiment_id} is "
                f"{experiment['status']}; assignment happens "
                "while it runs",
                code="experiment_not_running",
            )
        refuse_invalid(
            not (
                as_str(experiment, "starts_on") <= on.isoformat() <= as_str(experiment, "ends_on")
            ),
            f"assignment date {on} sits outside the experiment window",
            code="assign_outside_window",
        )
        assigned_customer = load(conn, "customer", customer_id)
        if as_str(assigned_customer, "status") != "active":
            raise StateError(
                f"customer {customer_id} is {assigned_customer['status']} "
                "and cannot join a price test",
                code="customer_not_active",
            )
        existing = conn.execute(
            "SELECT id FROM experiment_assignments"
            " WHERE pricing_experiment_id = ? AND customer_id = ?",
            (experiment_id, customer_id),
        ).fetchone()
        if existing is not None:
            return load(conn, "experiment_assignment", int(existing["id"]))
        bucket = bucket_for(experiment_id, customer_id)
        variant = "treatment" if bucket < as_int(experiment, "allocation_permille") else "control"
        return insert(
            conn,
            "experiment_assignment",
            actor,
            pricing_experiment_id=experiment_id,
            customer_id=customer_id,
            variant=variant,
            bucket=bucket,
            assigned_on=on.isoformat(),
        )


def customer_variant(conn: sqlite3.Connection, experiment_id: int, customer_id: int) -> Record:
    """The price a customer should see: variant and effective discount."""
    experiment = _experiment(conn, experiment_id)
    row = conn.execute(
        "SELECT variant, bucket, assigned_on FROM experiment_assignments"
        " WHERE pricing_experiment_id = ? AND customer_id = ?",
        (experiment_id, customer_id),
    ).fetchone()
    if row is None:
        return {
            "experiment_id": experiment_id,
            "customer_id": customer_id,
            "variant": None,
            "discount_bps": 0,
            "experiment_status": as_str(experiment, "status"),
        }
    discount = (
        as_int(experiment, "treatment_discount_bps")
        if row["variant"] == "treatment" and as_str(experiment, "status") == "running"
        else 0
    )
    return {
        "experiment_id": experiment_id,
        "customer_id": customer_id,
        "variant": str(row["variant"]),
        "bucket": int(row["bucket"]),
        "assigned_on": str(row["assigned_on"]),
        "discount_bps": discount,
        "experiment_status": as_str(experiment, "status"),
    }


def _variant_results(conn: sqlite3.Connection, experiment: Record, variant: str) -> Record:
    experiment_id = as_int(experiment, "id")
    assigned = conn.execute(
        "SELECT COUNT(*) AS n FROM experiment_assignments"
        " WHERE pricing_experiment_id = ? AND variant = ?",
        (experiment_id, variant),
    ).fetchone()
    window_end = date.fromisoformat(as_str(experiment, "ends_on")) + timedelta(days=1)
    activity = conn.execute(
        "SELECT COUNT(DISTINCT s.customer_id) AS active_customers,"
        " COUNT(*) AS sessions, COALESCE(SUM(s.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(s.amount_cents), 0) AS revenue_cents"
        " FROM sessions s JOIN experiment_assignments ea"
        " ON ea.customer_id = s.customer_id"
        " WHERE ea.pricing_experiment_id = ? AND ea.variant = ?"
        " AND s.status = 'completed' AND s.started_at >= ? AND s.started_at < ?",
        (
            experiment_id,
            variant,
            f"{experiment['starts_on']}T00:00:00Z",
            f"{window_end.isoformat()}T00:00:00Z",
        ),
    ).fetchone()
    assigned_count = int(assigned["n"])
    revenue = int(activity["revenue_cents"])
    return {
        "variant": variant,
        "assigned_customers": assigned_count,
        "active_customers": int(activity["active_customers"]),
        "activation_permille": permille_of(int(activity["active_customers"]), assigned_count)
        if assigned_count
        else None,
        "sessions": int(activity["sessions"]),
        "energy_mwh": int(activity["energy_mwh"]),
        "revenue_cents": revenue,
        "revenue_per_assigned_cents": round_ratio(revenue, assigned_count)
        if assigned_count
        else None,
    }


def experiment_results(conn: sqlite3.Connection, experiment_id: int) -> Record:
    """Variant outcomes and lift, with sample weakness named."""
    experiment = _experiment(conn, experiment_id)
    control = _variant_results(conn, experiment, "control")
    treatment = _variant_results(conn, experiment, "treatment")
    control_rate = control["revenue_per_assigned_cents"]
    treatment_rate = treatment["revenue_per_assigned_cents"]
    lift = None
    if isinstance(control_rate, int) and isinstance(treatment_rate, int) and control_rate > 0:
        lift = round_ratio((treatment_rate - control_rate) * 1000, control_rate)
    assigned_total = as_int(control, "assigned_customers") + as_int(treatment, "assigned_customers")
    warnings: list[str] = []
    for side in (control, treatment):
        if as_int(side, "assigned_customers") < _MIN_SAMPLE:
            warnings.append(
                f"{side['variant']} has {side['assigned_customers']} assigned "
                f"customers, under the {_MIN_SAMPLE} minimum for a readable lift"
            )
    actual_allocation = (
        permille_of(as_int(treatment, "assigned_customers"), assigned_total)
        if assigned_total
        else None
    )
    return {
        "experiment_id": experiment_id,
        "status": as_str(experiment, "status"),
        "control": control,
        "treatment": treatment,
        "lift_permille": lift,
        "declared_allocation_permille": as_int(experiment, "allocation_permille"),
        "actual_allocation_permille": actual_allocation,
        "warnings": warnings,
    }


def conclude_experiment(
    conn: sqlite3.Connection,
    experiment_id: int,
    *,
    actor: str,
    decision: str,
    summary: str,
    on: date,
) -> Record:
    """Conclude with a decision, returning the results it rests on."""
    summary = require_text(
        summary,
        "concluding needs the decision summary future readers will judge it by",
        code="blank_decision_summary",
    )
    refuse_invalid(
        decision not in ("adopt", "reject", "inconclusive"),
        f"decision must be adopt, reject or inconclusive, not {decision!r}",
        code="bad_decision",
    )
    with transaction(conn):
        concluding = _experiment(conn, experiment_id)
        if as_str(concluding, "status") not in ("running", "paused"):
            raise StateError(
                f"experiment {experiment_id} is {concluding['status']}; only a live test concludes",
                code="experiment_not_live",
            )
        results = experiment_results(conn, experiment_id)
        concluded = apply(
            conn,
            "pricing_experiment",
            experiment_id,
            actor,
            status="concluded",
            concluded_on=on.isoformat(),
            decision=decision,
            decision_summary=summary,
        )
        return {"experiment": concluded, "results": results}


def experiment_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Experiments starting in a period: status, decisions, enrolment."""
    rows = conn.execute(
        "SELECT pe.id, pe.name, pe.status, pe.decision,"
        " (SELECT COUNT(*) FROM experiment_assignments ea"
        "  WHERE ea.pricing_experiment_id = pe.id) AS assigned"
        " FROM pricing_experiments pe"
        " WHERE pe.starts_on >= ? AND pe.starts_on <= ? ORDER BY pe.id",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    by_status = count_by(row["status"] for row in rows)
    by_decision: dict[str, int] = {}
    experiments: list[Record] = []
    for row in rows:
        if row["decision"]:
            by_decision[str(row["decision"])] = by_decision.get(str(row["decision"]), 0) + 1
        experiments.append(
            {
                "experiment_id": int(row["id"]),
                "name": str(row["name"]),
                "status": str(row["status"]),
                "decision": row["decision"],
                "assigned_customers": int(row["assigned"]),
            }
        )
    return {
        "period": checked_period(start, end),
        "experiments": experiments,
        "by_status": by_status,
        "by_decision": by_decision,
        "total_assigned": sum(as_int(e, "assigned_customers") for e in experiments),
    }


def experiment_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Experiment trend against the previous equal period.

    The experiment metrics for ``start``..``end`` beside the equal
    window before it, one delta per experiment metric.
    """
    return period_trend(conn, start, end, experiment_report)
