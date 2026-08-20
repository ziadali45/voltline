"""Winter operations: treatment runs and salt use."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    permille_of,
    require_choice,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record, refuse_when
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.specs_winter import RUN_KINDS
from voltline.store import Record


def schedule_run(
    conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, run_on: date
) -> Record:
    """Schedule a winter treatment run."""
    require_choice(kind, RUN_KINDS, "run kind", code="bad_run_kind")
    return create_child(
        conn,
        actor,
        "winter_run",
        "site",
        site_id,
        "site_id",
        kind=kind,
        status="scheduled",
        run_on=run_on.isoformat(),
        salt_kg=0,
        areas_treated=0,
    )


def complete_run(
    conn: sqlite3.Connection, run_id: int, *, actor: str, salt_kg: int, areas_treated: int
) -> Record:
    """Complete a run with salt use and areas treated."""
    refuse_when(
        salt_kg < 0 or areas_treated < 0,
        "run quantities must not be negative",
        code="bad_run_quantity",
        error=ValidationError,
    )
    return move_record(
        conn,
        "winter_run",
        run_id,
        actor,
        ("scheduled",),
        "done",
        f"cannot complete winter_run {run_id} while it is {{status}} (allowed: scheduled)",
        code="invalid_state",
        salt_kg=salt_kg,
        areas_treated=areas_treated,
    )


def winter_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Runs, salt use and completion in a period."""
    winter_period = checked_period(start, end)
    runs = grouped_rows(
        conn,
        "winter_run",
        "status",
        date_field="run_on",
        period=winter_period,
        sums=("salt_kg", "areas_treated"),
    )
    done = [row for row in runs if row["status"] == "done"]
    areas = rows_sum(done, "areas_treated")
    salt = rows_sum(done, "salt_kg")
    return {
        "period": winter_period,
        "run_count": rows_total(runs),
        "completion_permille": permille_of(rows_share(runs, "status", "done"), rows_total(runs)),
        "salt_kg": salt,
        "salt_per_area_kg": round_ratio(salt, areas) if areas else 0,
    }
