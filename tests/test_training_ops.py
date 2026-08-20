"""Training: capacity, attendance and pass-mark completion."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json
from voltline.domain import training_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _session(conn: sqlite3.Connection, **kw: object) -> Record:
    course_values: dict[str, object] = {
        "actor": ACTOR,
        "title": "High-voltage safety",
        "level": "advanced",
        "duration_hours": 16,
        "pass_mark": 70,
        "capacity": 2,
        **kw,
    }
    course = training_ops.create_course(conn, **course_values)  # type: ignore[arg-type]
    training_ops.set_course_status(conn, rid(course), actor=ACTOR, status="published")
    return training_ops.schedule_session(
        conn,
        rid(course),
        actor=ACTOR,
        session_on=date(2027, 1, 10),
        location="Depot",
        trainer="Mina",
    )


def _enrol(conn: sqlite3.Connection, session: Record, email: str) -> Record:
    return training_ops.enrol_learner(
        conn,
        rid(session),
        actor=ACTOR,
        learner_name="Learner",
        learner_email=email,
        enrolled_on=date(2026, 12, 20),
    )


def test_capacity_and_duplicate_enrolment(conn: sqlite3.Connection) -> None:
    session = _session(conn)
    _enrol(conn, session, "a@example.com")
    with pytest.raises(StateError) as duplicate:
        _enrol(conn, session, "a@example.com")
    assert duplicate.value.code == "already_enrolled"
    _enrol(conn, session, "b@example.com")
    with pytest.raises(StateError) as full:
        _enrol(conn, session, "c@example.com")
    assert full.value.code == "session_full"
    roster = training_ops.session_roster(conn, rid(session))
    assert roster["learner_count"] == 2


def test_assessment_pass_completes(conn: sqlite3.Connection) -> None:
    session = _session(conn)
    learner = _enrol(conn, session, "a@example.com")
    with pytest.raises(Exception) as early:
        training_ops.record_assessment(
            conn,
            rid(learner),
            actor=ACTOR,
            score=90,
            assessed_on=date(2027, 1, 10),
            assessor="Mina",
        )
    assert getattr(early.value, "code", "") != ""
    training_ops.mark_attendance(conn, rid(learner), actor=ACTOR, attended=True)
    failed = training_ops.record_assessment(
        conn, rid(learner), actor=ACTOR, score=60, assessed_on=date(2027, 1, 10), assessor="Mina"
    )
    assert failed["status"] == "failed"
    passed = training_ops.record_assessment(
        conn, rid(learner), actor=ACTOR, score=85, assessed_on=date(2027, 1, 17), assessor="Mina"
    )
    assert passed["status"] == "passed"
    report = training_ops.training_report(conn, date(2026, 12, 1), date(2027, 1, 31))
    assert report["pass_permille"] == 500


def test_training_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as level:
        _session(conn, level="expert")
    assert level.value.code == "bad_course_level"
    session = _session(conn)
    with pytest.raises(ValidationError) as email:
        _enrol(conn, session, "not-an-email")
    assert email.value.code == "bad_learner_email"


def test_training_cli(db_path: Path) -> None:
    course = cli_json(
        db_path,
        "training-course",
        "create-course",
        "--title",
        "First aid",
        "--level",
        "foundation",
        "--duration-hours",
        "4",
    )
    assert course["status"] == "draft"
    cli_json(db_path, "training-course", "set-status", str(course["id"]), "--status", "published")
    session = cli_json(
        db_path,
        "training-course",
        "schedule-session",
        str(course["id"]),
        "--session-on",
        "2027-01-10",
        "--location",
        "Depot",
        "--trainer",
        "Mina",
    )
    enrolment = cli_json(
        db_path,
        "course-session",
        "enrol",
        str(session["id"]),
        "--learner-name",
        "Sam",
        "--learner-email",
        "sam@example.com",
        "--enrolled-on",
        "2026-12-20",
    )
    assert enrolment["status"] == "enrolled"
