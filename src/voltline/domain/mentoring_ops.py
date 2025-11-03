"""Mentoring operations: pairings, sessions, goals, completion.

A pairing completes only when its goals are achieved or
dropped, so nobody is signed off with open goals.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def pair_mentor(conn: sqlite3.Connection, *, actor: str, mentor: str,
                mentee: str, started_on: date) -> Record:
    """Pair a mentor with a mentee."""
    named_mentor = require_text(mentor, "a pairing names its mentor",
                                code="blank_mentor")
    named_mentee = require_text(mentee, "a pairing names its mentee",
                                code="blank_mentee")
    if named_mentor == named_mentee:
        raise ValidationError("mentor and mentee differ",
                              code="mentor_is_mentee")
    with transaction(conn):
        live = conn.execute(
            "SELECT id FROM mentor_pairings WHERE mentee = ?"
            " AND status = 'active'", (named_mentee,)).fetchone()
        if live is not None:
            raise StateError("mentee already has an active mentor",
                             code="mentee_already_paired")
        return insert(conn, "mentor_pairing", actor, status="active",
                      mentor=named_mentor, mentee=named_mentee,
                      started_on=started_on.isoformat())


def schedule_session(conn: sqlite3.Connection, pairing_id: int, *,
                     actor: str, session_on: date) -> Record:
    """Schedule a mentoring session."""
    with transaction(conn):
        pairing = load(conn, "mentor_pairing", pairing_id)
        require_status(pairing, "mentor_pairing", ("active",), "schedule sessions for")
        return insert(conn, "mentor_session", actor,
                      mentor_pairing_id=pairing_id,
                      status="scheduled", session_on=session_on.isoformat())


def hold_session(conn: sqlite3.Connection, session_id: int, *,
                 actor: str, minutes: int, notes: str) -> Record:
    """Record a held mentoring session."""
    if minutes < 1:
        raise ValidationError("a session lasts at least a minute",
                              code="bad_session_minutes")
    stated_notes = require_text(notes, "a session records its notes",
                                code="blank_session_notes")
    with transaction(conn):
        session = load(conn, "mentor_session", session_id)
        require_status(session, "mentor_session", ("scheduled",),
                       "hold")
        return apply(conn, "mentor_session", session_id, actor,
                     status="held", minutes=minutes, notes=stated_notes)


def set_goal(conn: sqlite3.Connection, pairing_id: int, *,
             actor: str, description: str, due_on: date) -> Record:
    """Set a development goal for a mentee."""
    stated = require_text(description, "a goal states its aim",
                          code="blank_goal")
    with transaction(conn):
        pairing = load(conn, "mentor_pairing", pairing_id)
        require_status(pairing, "mentor_pairing", ("active",), "set goals for")
        return insert(conn, "mentor_goal", actor,
                      mentor_pairing_id=pairing_id, status="open",
                      description=stated, due_on=due_on.isoformat())


def achieve_goal(conn: sqlite3.Connection, goal_id: int, *,
                 actor: str, achieved_on: date) -> Record:
    """Mark a goal achieved."""
    with transaction(conn):
        goal = load(conn, "mentor_goal", goal_id)
        require_status(goal, "mentor_goal", ("open",), "achieve")
        return apply(conn, "mentor_goal", goal_id, actor,
                     status="achieved",
                     achieved_on=achieved_on.isoformat())


def complete_pairing(conn: sqlite3.Connection, pairing_id: int, *,
                     actor: str, ended_on: date) -> Record:
    """Complete a pairing once no goals remain open."""
    with transaction(conn):
        pairing = load(conn, "mentor_pairing", pairing_id)
        require_status(pairing, "mentor_pairing", ("active",), "complete")
        open_goals = conn.execute(
            "SELECT COUNT(*) AS n FROM mentor_goals"
            " WHERE mentor_pairing_id = ? AND status = 'open'",
            (pairing_id,)).fetchone()["n"]
        if open_goals:
            raise StateError(f"{open_goals} goals still open",
                             code="goals_still_open")
        return apply(conn, "mentor_pairing", pairing_id, actor,
                     status="completed", ended_on=ended_on.isoformat())


def mentoring_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions held and goals achieved in a period."""
    mentoring_period = checked_period(start, end)
    sessions = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(minutes) AS minutes"
        " FROM mentor_sessions WHERE session_on >= ?"
        " AND session_on <= ? GROUP BY status",
        (mentoring_period[0], mentoring_period[1])).fetchall()
    goals = conn.execute(
        "SELECT status, COUNT(*) AS n FROM mentor_goals"
        " WHERE due_on >= ? AND due_on <= ? GROUP BY status",
        (mentoring_period[0], mentoring_period[1])).fetchall()
    achieved = sum(int(row["n"]) for row in goals
                   if row["status"] == "achieved")
    goal_count = sum(int(row["n"]) for row in goals)
    return {"period": mentoring_period,
            "session_count": sum(int(row["n"]) for row in sessions),
            "session_minutes": sum(int(row["minutes"])
                                   for row in sessions
                                   if row["status"] == "held"),
            "goal_count": goal_count,
            "achievement_permille": permille_of(achieved, goal_count)}
