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
    permille_of,
    require_text,
    rows_share,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    grouped_sum,
    load_in_status,
    move_record,
    refuse_when,
    require_unique,
)
from voltline.errors import ValidationError
from voltline.queries import count_rows, grouped_rows
from voltline.store import Record, transaction


def pair_mentor(conn: sqlite3.Connection, *, actor: str, mentor: str, mentee: str,
                started_on: date) -> Record:
    """Pair a mentor with a mentee."""
    named_mentor = require_text(mentor, "a pairing names its mentor", code="blank_mentor")
    named_mentee = require_text(mentee, "a pairing names its mentee", code="blank_mentee")
    refuse_when(named_mentor == named_mentee, "mentor and mentee differ",
                code="mentor_is_mentee", error=ValidationError)
    with transaction(conn):
        require_unique(conn, "mentor_pairing", "mentee already has an active mentor",
                       code="mentee_already_paired", mentee=named_mentee, status="active")
        return insert(conn, "mentor_pairing", actor, status="active", mentor=named_mentor,
                      mentee=named_mentee, started_on=started_on.isoformat())


def schedule_session(conn: sqlite3.Connection, pairing_id: int, *, actor: str,
                     session_on: date) -> Record:
    """Schedule a mentoring session."""
    with transaction(conn):
        load_in_status(conn, "mentor_pairing", pairing_id, ("active",),
                       f"cannot schedule sessions for mentor_pairing {pairing_id} while it is"
                       " {status} (allowed: active)", code="invalid_state")
        return create_child(conn, actor, "mentor_session", "mentor_pairing", pairing_id,
                            "mentor_pairing_id", status="scheduled",
                            session_on=session_on.isoformat())


def hold_session(conn: sqlite3.Connection, session_id: int, *, actor: str, minutes: int,
                 notes: str) -> Record:
    """Record a held mentoring session."""
    refuse_when(minutes < 1, "a session lasts at least a minute", code="bad_session_minutes",
                error=ValidationError)
    return move_record(conn, "mentor_session", session_id, actor, ("scheduled",), "held",
                       f"cannot hold mentor_session {session_id} while it is"
                       " {status} (allowed: scheduled)", code="invalid_state",
                       minutes=minutes,
                       notes=require_text(notes, "a session records its notes",
                                          code="blank_session_notes"))


def set_goal(conn: sqlite3.Connection, pairing_id: int, *, actor: str, description: str,
             due_on: date) -> Record:
    """Set a development goal for a mentee."""
    with transaction(conn):
        load_in_status(conn, "mentor_pairing", pairing_id, ("active",),
                       f"cannot set goals for mentor_pairing {pairing_id} while it is"
                       " {status} (allowed: active)", code="invalid_state")
        return create_child(conn, actor, "mentor_goal", "mentor_pairing", pairing_id,
                            "mentor_pairing_id", status="open",
                            description=require_text(description, "a goal states its aim",
                                                     code="blank_goal"),
                            due_on=due_on.isoformat())


def achieve_goal(conn: sqlite3.Connection, goal_id: int, *, actor: str,
                 achieved_on: date) -> Record:
    """Mark a goal achieved."""
    return move_record(conn, "mentor_goal", goal_id, actor, ("open",), "achieved",
                       f"cannot achieve mentor_goal {goal_id} while it is"
                       " {status} (allowed: open)", code="invalid_state",
                       achieved_on=achieved_on.isoformat())


def complete_pairing(conn: sqlite3.Connection, pairing_id: int, *, actor: str,
                     ended_on: date) -> Record:
    """Complete a pairing once no goals remain open."""
    with transaction(conn):
        load_in_status(conn, "mentor_pairing", pairing_id, ("active",),
                       f"cannot complete mentor_pairing {pairing_id} while it is"
                       " {status} (allowed: active)", code="invalid_state")
        open_goals = count_rows(conn, "mentor_goal", mentor_pairing_id=pairing_id,
                                status="open")
        refuse_when(bool(open_goals), f"{open_goals} goals still open", code="goals_still_open")
        return apply(conn, "mentor_pairing", pairing_id, actor, status="completed",
                     ended_on=ended_on.isoformat())


def mentoring_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions held and goals achieved in a period."""
    mentoring_period = checked_period(start, end)
    sessions = grouped_rows(conn, "mentor_session", "status", date_field="session_on",
                            period=mentoring_period, sums=("minutes",))
    goals = grouped_rows(conn, "mentor_goal", "status", date_field="due_on",
                         period=mentoring_period)
    goal_count = rows_total(goals)
    return {"period": mentoring_period, "session_count": rows_total(sessions),
            "session_minutes": grouped_sum(sessions, "status", "held", "minutes"),
            "goal_count": goal_count,
            "achievement_permille": permille_of(rows_share(goals, "status", "achieved"),
                                                goal_count)}
