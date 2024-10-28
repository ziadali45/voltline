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
from datetime import date

from voltline.domain.common import apply, as_str, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

_MIN_SAMPLE = 30


def bucket_for(experiment_id: int, customer_id: int) -> int:
    """Stable 0..999 bucket for one customer in one experiment."""
    digest = hashlib.sha256(f"voltline-exp:{experiment_id}:{customer_id}".encode())
    return int.from_bytes(digest.digest()[:4], "big") % 1000


def draft_experiment(conn: sqlite3.Connection, *, actor: str, name: str,
                     hypothesis: str, treatment_discount_bps: int,
                     allocation_permille: int, starts_on: date, ends_on: date,
                     tariff_id: int | None = None) -> Record:
    """Draft a price test with its hypothesis stated before results exist."""
    name = require_text(name, "an experiment needs its name", code="blank_name")
    hypothesis = require_text(
        hypothesis, "an experiment without a hypothesis is a price change "
        "looking for a justification afterwards", code="blank_hypothesis")
    if ends_on <= starts_on:
        raise ValidationError(f"experiment ends {ends_on} no later than it "
                              f"starts {starts_on}", code="bad_experiment_window")
    if not 0 <= treatment_discount_bps <= 9_000:
        raise ValidationError("treatment discount must be 0..9000 bps",
                              code="bad_discount")
    if not 1 <= allocation_permille <= 999:
        raise ValidationError("allocation must leave both variants populated: "
                              "1..999 permille", code="bad_allocation")
    with transaction(conn):
        if tariff_id is not None:
            load(conn, "tariff", tariff_id)
        clash = conn.execute(
            "SELECT id FROM pricing_experiments WHERE name = ?", (name,)).fetchone()
        if clash is not None:
            raise StateError(f"experiment name {name!r} already exists as "
                             f"experiment {clash['id']}", code="experiment_taken")
        return insert(conn, "pricing_experiment", actor, tariff_id=tariff_id,
                      name=name, hypothesis=hypothesis, status="draft",
                      treatment_discount_bps=treatment_discount_bps,
                      allocation_permille=allocation_permille,
                      starts_on=starts_on.isoformat(), ends_on=ends_on.isoformat())


def _experiment(conn: sqlite3.Connection, experiment_id: int) -> Record:
    return load(conn, "pricing_experiment", experiment_id)


def start_experiment(conn: sqlite3.Connection, experiment_id: int, *,
                     actor: str, today: date) -> Record:
    """Start a drafted experiment inside its declared window."""
    with transaction(conn):
        starting = _experiment(conn, experiment_id)
        if as_str(starting, "status") != "draft":
            raise StateError(f"experiment {experiment_id} is "
                             f"{starting['status']}, not a draft",
                             code="experiment_not_draft")
        if today.isoformat() > as_str(starting, "ends_on"):
            raise StateError(f"experiment window ended {starting['ends_on']}; "
                             "starting it now tests nothing",
                             code="experiment_window_passed")
        return apply(conn, "pricing_experiment", experiment_id, actor,
                     status="running")


def pause_experiment(conn: sqlite3.Connection, experiment_id: int, *,
                     actor: str) -> Record:
    """Pause assignment; existing variants keep their prices."""
    with transaction(conn):
        running = _experiment(conn, experiment_id)
        if as_str(running, "status") != "running":
            raise StateError(f"experiment {experiment_id} is "
                             f"{running['status']}, not running",
                             code="experiment_not_running")
        return apply(conn, "pricing_experiment", experiment_id, actor,
                     status="paused")


def resume_experiment(conn: sqlite3.Connection, experiment_id: int, *,
                      actor: str, today: date) -> Record:
    """Resume a paused experiment still inside its window."""
    with transaction(conn):
        paused = _experiment(conn, experiment_id)
        if as_str(paused, "status") != "paused":
            raise StateError(f"experiment {experiment_id} is {paused['status']}, "
                             "not paused", code="experiment_not_paused")
        if today.isoformat() > as_str(paused, "ends_on"):
            raise StateError(f"experiment window ended {paused['ends_on']}; "
                             "conclude it with what it measured",
                             code="experiment_window_passed")
        return apply(conn, "pricing_experiment", experiment_id, actor,
                     status="running")


