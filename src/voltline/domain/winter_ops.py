"""Winter operations: treatment runs and salt use."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_winter import RUN_KINDS
from voltline.store import Record, transaction


def schedule_run(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, kind: str, run_on: date) -> Record:
    """Schedule a winter treatment run."""
    if kind not in RUN_KINDS:
        raise ValidationError(f"unknown run kind {kind!r}",
                              code="bad_run_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "winter_run", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      status="scheduled", run_on=run_on.isoformat(),
                      salt_kg=0, areas_treated=0)


def complete_run(conn: sqlite3.Connection, run_id: int, *,
                 actor: str, salt_kg: int,
                 areas_treated: int) -> Record:
    """Complete a run with salt use and areas treated."""
    if salt_kg < 0 or areas_treated < 0:
        raise ValidationError("run quantities must not be negative",
                              code="bad_run_quantity")
    with transaction(conn):
        run = load(conn, "winter_run", run_id)
        require_status(run, "winter_run", ("scheduled",), "complete")
        return apply(conn, "winter_run", run_id, actor,
                     status="done", salt_kg=salt_kg,
                     areas_treated=areas_treated)


def winter_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Runs, salt use and completion in a period."""
    winter_period = checked_period(start, end)
    runs = conn.execute(
        "SELECT kind, status, COUNT(*) AS n, SUM(salt_kg) AS salt,"
        " SUM(areas_treated) AS areas FROM winter_runs"
        " WHERE run_on >= ? AND run_on <= ? GROUP BY kind, status",
        (winter_period[0], winter_period[1])).fetchall()
    total = sum(int(row["n"]) for row in runs)
    done = [row for row in runs if row["status"] == "done"]
    areas = sum(int(row["areas"]) for row in done)
    return {"period": winter_period, "run_count": total,
            "completion_permille": permille_of(
                sum(int(row["n"]) for row in done), total),
            "salt_kg": sum(int(row["salt"]) for row in done),
            "salt_per_area_kg": round_ratio(
                sum(int(row["salt"]) for row in done), areas)
            if areas else 0}
