"""Coaching operations: challenges, entries, trip scoring.

Entry score is the running mean of trip scores, maintained in
the same transaction as each scored trip.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    count_by,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def plan_challenge(conn: sqlite3.Connection, *, actor: str, name: str,
                   starts_on: date, ends_on: date,
                   target_permille: int = 800) -> Record:
    """Plan an eco-driving challenge."""
    if ends_on < starts_on:
        raise ValidationError("a challenge cannot end before start",
                              code="challenge_ends_before_start")
    if not 0 <= target_permille <= 1000:
        raise ValidationError("target sits outside 0..1000",
                              code="bad_target_permille")
    challenge_name = require_text(name,
                                  "a challenge carries its name",
                                  code="blank_challenge_name")
    with transaction(conn):
        return insert(conn, "eco_challenge", actor, status="planned",
                      name=challenge_name,
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat(),
                      target_permille=target_permille)


def start_challenge(conn: sqlite3.Connection, challenge_id: int, *,
                    actor: str) -> Record:
    """Start a planned challenge."""
    return transition(conn, "eco_challenge", challenge_id, actor=actor,
                      allowed=("planned",), target="running",
                      verb="start")


def enter_challenge(conn: sqlite3.Connection, challenge_id: int, *,
                    actor: str, customer_id: int) -> Record:
    """Enter a customer in a running challenge."""
    with transaction(conn):
        challenge = load(conn, "eco_challenge", challenge_id)
        require_status(challenge, "eco_challenge", ("running",),
                       "enter")
        entrant = load(conn, "customer", customer_id)
        clash = conn.execute(
            "SELECT id FROM challenge_entries"
            " WHERE eco_challenge_id = ? AND customer_id = ?",
            (challenge_id, customer_id)).fetchone()
        if clash is not None:
            raise StateError("customer already entered",
                             code="already_entered")
        return insert(conn, "challenge_entry", actor,
                      eco_challenge_id=challenge_id,
                      customer_id=as_int(entrant, "id"),
                      status="entered")


def score_trip(conn: sqlite3.Connection, entry_id: int, *,
               actor: str, score_permille: int) -> Record:
    """Score a trip, updating the entry's running mean."""
    if not 0 <= score_permille <= 1000:
        raise ValidationError("score sits outside 0..1000",
                              code="bad_trip_score")
    with transaction(conn):
        entry = load(conn, "challenge_entry", entry_id)
        require_status(entry, "challenge_entry", ("entered",),
                       "score trips for")
        trips = as_int(entry, "trips")
        mean = as_int(entry, "score_permille")
        new_mean = round((mean * trips + score_permille)
                         / (trips + 1))
        return apply(conn, "challenge_entry", entry_id, actor,
                     trips=trips + 1, score_permille=new_mean)


def end_challenge(conn: sqlite3.Connection, challenge_id: int, *,
                  actor: str) -> Record:
    """End a challenge, completing its entries."""
    with transaction(conn):
        challenge = load(conn, "eco_challenge", challenge_id)
        require_status(challenge, "eco_challenge", ("running",),
                       "end")
        entries = conn.execute(
            "SELECT id FROM challenge_entries"
            " WHERE eco_challenge_id = ? AND status = 'entered'",
            (challenge_id,)).fetchall()
        for row in entries:
            apply(conn, "challenge_entry", int(row["id"]), actor,
                  status="completed")
        return apply(conn, "eco_challenge", challenge_id, actor,
                     status="ended")


def leaderboard(conn: sqlite3.Connection, challenge_id: int) -> Record:
    """Entries ranked by score, with target attainment."""
    challenge = load(conn, "eco_challenge", challenge_id)
    rows = conn.execute(
        "SELECT * FROM challenge_entries WHERE eco_challenge_id = ?"
        " ORDER BY score_permille DESC, trips DESC",
        (challenge_id,)).fetchall()
    target = as_int(challenge, "target_permille")
    return {"challenge_id": challenge_id, "target_permille": target,
            "entry_count": len(rows),
            "at_target": sum(1 for row in rows
                             if int(row["score_permille"]) >= target),
            "entries": [dict(row) for row in rows]}


def coaching_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Challenges and entries in a period."""
    coaching_period = checked_period(start, end)
    challenges = conn.execute(
        "SELECT status FROM eco_challenges WHERE starts_on >= ?"
        " AND starts_on <= ?",
        (coaching_period[0], coaching_period[1])).fetchall()
    entries = conn.execute(
        "SELECT status, trips FROM challenge_entries").fetchall()
    return {"period": coaching_period,
            "challenge_count": len(challenges),
            "challenges_by_status": count_by(row["status"]
                                             for row in challenges),
            "entry_count": len(entries),
            "trips_scored": sum(int(row["trips"]) for row in entries)}
