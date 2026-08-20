"""Staff operations: rosters, appraisals, exit themes."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    insert,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record, refuse_when, require_unique
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.specs_staff import EXIT_THEMES, RATINGS, SHIFT_KINDS
from voltline.store import Record, transaction


def roster_shift(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    staff_name: str,
    kind: str,
    shift_on: date,
    hours: int,
) -> Record:
    """Roster a staff shift, refusing double-booking."""
    require_choice(kind, SHIFT_KINDS, "shift kind", code="bad_shift_kind")
    refuse_when(
        not 1 <= hours <= 16,
        "shift hours must be 1 to 16",
        code="bad_shift_hours",
        error=ValidationError,
    )
    named_staff = require_text(
        staff_name, "a shift names its staff member", code="blank_staff_name"
    )
    with transaction(conn):
        load(conn, "site", site_id)
        require_unique(
            conn,
            "shift",
            "staff member already rostered that day",
            code="shift_clash",
            staff_name=named_staff,
            shift_on=shift_on.isoformat(),
            status="rostered",
        )
        return create_child(
            conn,
            actor,
            "shift",
            "site",
            site_id,
            "site_id",
            staff_name=named_staff,
            kind=kind,
            status="rostered",
            shift_on=shift_on.isoformat(),
            hours=hours,
        )


def record_shift_outcome(
    conn: sqlite3.Connection, shift_id: int, *, actor: str, outcome: str
) -> Record:
    """Mark a shift worked or absent."""
    require_choice(outcome, ("worked", "absent"), "outcome", code="bad_shift_outcome")
    return move_record(
        conn,
        "shift",
        shift_id,
        actor,
        ("rostered",),
        outcome,
        f"cannot record shift {shift_id} while it is {{status}} (allowed: rostered)",
        code="invalid_state",
    )


def hold_appraisal(
    conn: sqlite3.Connection,
    *,
    actor: str,
    staff_name: str,
    reviewer: str,
    rating: str,
    scheduled_on: date,
    held_on: date,
) -> Record:
    """Record a held appraisal with its rating."""
    require_choice(rating, RATINGS, "rating", code="bad_rating")
    with transaction(conn):
        return insert(
            conn,
            "appraisal",
            actor,
            staff_name=require_text(
                staff_name, "an appraisal names staff", code="blank_staff_name"
            ),
            reviewer=require_text(
                reviewer, "an appraisal names its reviewer", code="blank_reviewer"
            ),
            status="held",
            rating=rating,
            scheduled_on=scheduled_on.isoformat(),
            held_on=held_on.isoformat(),
        )


def record_exit(
    conn: sqlite3.Connection,
    *,
    actor: str,
    staff_name: str,
    theme: str,
    interviewed_on: date,
    would_return: bool = False,
) -> Record:
    """Record an exit interview theme."""
    require_choice(theme, EXIT_THEMES, "exit theme", code="bad_exit_theme")
    with transaction(conn):
        return insert(
            conn,
            "exit_interview",
            actor,
            staff_name=require_text(
                staff_name, "an exit interview names staff", code="blank_staff_name"
            ),
            theme=theme,
            interviewed_on=interviewed_on.isoformat(),
            would_return=1 if would_return else 0,
        )


def staff_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Shift attendance, ratings and exit themes in a period."""
    period = checked_period(start, end)
    shifts = grouped_rows(
        conn, "shift", "status", date_field="shift_on", period=period, sums=("hours",)
    )
    exits = grouped_rows(
        conn,
        "exit_interview",
        "theme",
        date_field="interviewed_on",
        period=period,
        sums=("would_return",),
    )
    worked = rows_share(shifts, "status", "worked")
    decided = worked + rows_share(shifts, "status", "absent")
    exit_count = rows_total(exits)
    return {
        "period": period,
        "shift_count": rows_total(shifts),
        "attendance_permille": permille_of(worked, decided),
        "exit_count": exit_count,
        "would_return_permille": permille_of(rows_sum(exits, "would_return"), exit_count),
    }
