"""Plumbing operations: jobs and meter readings."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.specs_plumbing import JOB_KINDS, JOB_PRIORITIES
from voltline.store import Record, transaction


def raise_job(conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str,
              priority: str, raised_on: date) -> Record:
    """Raise a plumbing job."""
    require_choice(kind, JOB_KINDS, "job kind", code="bad_job_kind")
    require_choice(priority, JOB_PRIORITIES, "priority", code="bad_priority")
    return create_child(conn, actor, "plumbing_job", "site", site_id, "site_id",
                        kind=kind, priority=priority, status="raised",
                        raised_on=raised_on.isoformat(), cost_cents=0)


def complete_job(conn: sqlite3.Connection, job_id: int, *, actor: str,
                 cost_cents: int) -> Record:
    """Complete a plumbing job with its cost."""
    return move_record(conn, "plumbing_job", job_id, actor, ("raised", "in_progress"),
                       "done", f"cannot complete plumbing_job {job_id} while it is"
                       " {status} (allowed: raised, in_progress)", code="invalid_state",
                       cost_cents=cost_cents)


def register_meter(conn: sqlite3.Connection, *, actor: str, site_id: int,
                   serial: str) -> Record:
    """Register a water meter."""
    return create_child(conn, actor, "water_meter", "site", site_id, "site_id",
                        serial=require_text(serial, "a meter carries a serial",
                                            code="blank_meter_serial"),
                        last_reading_litres=0)


def read_meter(conn: sqlite3.Connection, meter_id: int, *, actor: str,
               reading_litres: int, read_on: date) -> Record:
    """Record a meter reading; readings never go backwards."""
    with transaction(conn):
        meter = load(conn, "water_meter", meter_id)
        previous = as_int(meter, "last_reading_litres")
        if reading_litres < previous:
            raise ValidationError("a meter reading cannot go backwards",
                                  code="reading_backwards")
        updated = apply(conn, "water_meter", meter_id, actor,
                        last_reading_litres=reading_litres,
                        last_read_on=read_on.isoformat())
        return {**updated, "used_litres": reading_litres - previous}


def plumbing_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Jobs, emergencies and cost in a period."""
    period = checked_period(start, end)
    jobs = grouped_rows(conn, "plumbing_job", "status", date_field="raised_on",
                        period=period, sums=("cost_cents",))
    priorities = grouped_rows(conn, "plumbing_job", "priority", date_field="raised_on",
                              period=period)
    total = rows_total(jobs)
    return {"period": period, "job_count": total,
            "done_permille": permille_of(rows_share(jobs, "status", "done"), total),
            "emergency_count": rows_share(priorities, "priority", "emergency"),
            "cost_cents": rows_sum(jobs, "cost_cents")}
