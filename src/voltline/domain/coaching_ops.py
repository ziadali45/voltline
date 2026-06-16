"""Coaching operations: challenges, entries, trip scoring.

Entry score is the running mean of trip scores, maintained in
the same transaction as each scored trip.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    apply_many,
    as_int,
    checked_period,
    grouped_counts,
    insert,
    load,
    require_text,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    load_in_status,
    move_record,
    refuse_when,
    require_unique,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def plan_challenge(conn: sqlite3.Connection, *, actor: str, name: str, starts_on: date,
                   ends_on: date, target_permille: int = 800) -> Record:
    """Plan an eco-driving challenge."""
    refuse_when(ends_on < starts_on, "a challenge cannot end before start",
                code="challenge_ends_before_start", error=ValidationError)
    refuse_when(not 0 <= target_permille <= 1000, "target sits outside 0..1000",
                code="bad_target_permille", error=ValidationError)
    with transaction(conn):
        return insert(conn, "eco_challenge", actor, status="planned",
                      name=require_text(name, "a challenge carries its name",
                                        code="blank_challenge_name"),
                      starts_on=starts_on.isoformat(), ends_on=ends_on.isoformat(),
                      target_permille=target_permille)


def start_challenge(conn: sqlite3.Connection, challenge_id: int, *, actor: str) -> Record:
    """Start a planned challenge."""
    return move_record(conn, "eco_challenge", challenge_id, actor, ("planned",), "running",
                       f"cannot start eco_challenge {challenge_id} while it is"
                       " {status} (allowed: planned)", code="invalid_state")


def enter_challenge(conn: sqlite3.Connection, challenge_id: int, *, actor: str,
                    customer_id: int) -> Record:
    """Enter a customer in a running challenge."""
    with transaction(conn):
        load_in_status(conn, "eco_challenge", challenge_id, ("running",),
                       f"cannot enter eco_challenge {challenge_id} while it is"
                       " {status} (allowed: running)", code="invalid_state")
        entrant = load(conn, "customer", customer_id)
        require_unique(conn, "challenge_entry", "customer already entered",
                       code="already_entered", eco_challenge_id=challenge_id,
                       customer_id=customer_id)
        return create_child(conn, actor, "challenge_entry", "eco_challenge", challenge_id,
                            "eco_challenge_id", customer_id=as_int(entrant, "id"),
                            status="entered")


def score_trip(conn: sqlite3.Connection, entry_id: int, *, actor: str,
               score_permille: int) -> Record:
    """Score a trip, updating the entry's running mean."""
    refuse_when(not 0 <= score_permille <= 1000, "score sits outside 0..1000",
                code="bad_trip_score", error=ValidationError)
    with transaction(conn):
        entry = load_in_status(conn, "challenge_entry", entry_id, ("entered",),
                               f"cannot score trips for challenge_entry {entry_id} while it is"
                               " {status} (allowed: entered)", code="invalid_state")
        trips = as_int(entry, "trips")
        mean = as_int(entry, "score_permille")
        return apply(conn, "challenge_entry", entry_id, actor, trips=trips + 1,
                     score_permille=round_ratio(mean * trips + score_permille, trips + 1))


def end_challenge(conn: sqlite3.Connection, challenge_id: int, *, actor: str) -> Record:
    """End a challenge, completing its entries."""
    with transaction(conn):
        load_in_status(conn, "eco_challenge", challenge_id, ("running",),
                       f"cannot end eco_challenge {challenge_id} while it is"
                       " {status} (allowed: running)", code="invalid_state")
        entries = conn.execute("SELECT id FROM challenge_entries WHERE eco_challenge_id = ?"
                               " AND status = 'entered'", (challenge_id,)).fetchall()
        apply_many(conn, "challenge_entry", [int(row["id"]) for row in entries], actor,
                   status="completed")
        return apply(conn, "eco_challenge", challenge_id, actor, status="ended")


def leaderboard(conn: sqlite3.Connection, challenge_id: int) -> Record:
    """Entries ranked by score, with target attainment."""
    challenge = load(conn, "eco_challenge", challenge_id)
    rows = conn.execute("SELECT * FROM challenge_entries WHERE eco_challenge_id = ?"
                        " ORDER BY score_permille DESC, trips DESC",
                        (challenge_id,)).fetchall()
    target = as_int(challenge, "target_permille")
    return {"challenge_id": challenge_id, "target_permille": target, "entry_count": len(rows),
            "at_target": sum(1 for row in rows if int(row["score_permille"]) >= target),
            "entries": [dict(row) for row in rows]}


def coaching_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Challenges and entries in a period."""
    coaching_period = checked_period(start, end)
    challenges = grouped_rows(conn, "eco_challenge", "status", date_field="starts_on",
                              period=coaching_period)
    entries = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(trips), 0) AS trips"
                           " FROM challenge_entries").fetchone()
    return {"period": coaching_period, "challenge_count": rows_total(challenges),
            "challenges_by_status": grouped_counts(challenges),
            "entry_count": int(entries["n"]), "trips_scored": int(entries["trips"])}
