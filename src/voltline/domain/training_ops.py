"""Training operations: courses, sessions, enrolments, assessments.

Enrolment respects session capacity counted in the same
transaction, and an assessment passes only at or above the
course pass mark, completing the enrolment when it does.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

COURSE_LEVELS = ("foundation", "intermediate", "advanced")


def create_course(conn: sqlite3.Connection, *, actor: str, title: str,
                  level: str, duration_hours: int, pass_mark: int = 70,
                  capacity: int = 20) -> Record:
    """Create a draft training course."""
    if level not in COURSE_LEVELS:
        raise ValidationError(f"unknown course level {level!r}",
                              code="bad_course_level")
    if duration_hours < 1:
        raise ValidationError("duration must be positive",
                              code="bad_duration")
    if not 1 <= pass_mark <= 100:
        raise ValidationError("pass mark sits outside 1..100",
                              code="bad_pass_mark")
    if capacity < 1:
        raise ValidationError("capacity must be positive",
                              code="bad_capacity")
    course_title = require_text(title, "a course carries its title",
                                code="blank_course_title")
    with transaction(conn):
        return insert(conn, "training_course", actor, status="draft",
                      title=course_title, level=level,
                      duration_hours=duration_hours,
                      pass_mark=pass_mark, capacity=capacity)


def set_course_status(conn: sqlite3.Connection, course_id: int, *,
                      actor: str, status: str) -> Record:
    """Publish or retire a course."""
    if status not in ("published", "retired"):
        raise ValidationError(f"cannot move a course to {status!r}",
                              code="bad_course_status")
    allowed = ("draft",) if status == "published" else \
        ("draft", "published")
    return transition(conn, "training_course", course_id, actor=actor,
                      allowed=allowed, target=status, verb="move")


def schedule_session(conn: sqlite3.Connection, course_id: int, *,
                     actor: str, session_on: date, location: str,
                     trainer: str) -> Record:
    """Schedule a session of a published course."""
    session_location = require_text(
        location, "a session names its location",
        code="blank_location")
    session_trainer = require_text(trainer, "a session names its trainer",
                                   code="blank_trainer")
    with transaction(conn):
        course = load(conn, "training_course", course_id)
        require_status(course, "training_course", ("published",),
                       "schedule sessions for")
        return insert(conn, "course_session", actor,
                      training_course_id=course_id, status="scheduled",
                      session_on=session_on.isoformat(),
                      location=session_location, trainer=session_trainer)


def enrol_learner(conn: sqlite3.Connection, session_id: int, *,
                  actor: str, learner_name: str, learner_email: str,
                  enrolled_on: date) -> Record:
    """Enrol a learner while the session has capacity."""
    name = require_text(learner_name, "an enrolment names its learner",
                        code="blank_learner")
    email = require_text(learner_email, "an enrolment needs an email",
                         code="blank_learner_email")
    if "@" not in email:
        raise ValidationError("learner email needs an @",
                              code="bad_learner_email")
    with transaction(conn):
        session = load(conn, "course_session", session_id)
        require_status(session, "course_session", ("scheduled",),
                       "enrol on")
        course = load(conn, "training_course",
                      as_int(session, "training_course_id"))
        taken = conn.execute(
            "SELECT COUNT(*) AS n FROM training_enrolments"
            " WHERE course_session_id = ? AND status != 'cancelled'",
            (session_id,)).fetchone()["n"]
        if int(taken) >= as_int(course, "capacity"):
            raise StateError(f"session {session_id} is full",
                             code="session_full")
        duplicate = conn.execute(
            "SELECT id FROM training_enrolments"
            " WHERE course_session_id = ? AND learner_email = ?"
            " AND status != 'cancelled'",
            (session_id, email)).fetchone()
        if duplicate is not None:
            raise StateError(f"{email} is already enrolled",
                             code="already_enrolled")
        return insert(conn, "training_enrolment", actor,
                      course_session_id=session_id, status="enrolled",
                      learner_name=name, learner_email=email,
                      enrolled_on=enrolled_on.isoformat())
