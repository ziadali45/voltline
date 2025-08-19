"""Recruitment operations: pipeline, interviews, offers.

A vacancy fills when hires reach headcount; candidates move
through stages and cannot be offered twice.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def open_vacancy(conn: sqlite3.Connection, *, actor: str, title: str,
                 team: str, headcount: int, opened_on: date,
                 salary_cents: int = 0) -> Record:
    """Open a vacancy for a team."""
    if headcount < 1:
        raise ValidationError("headcount is at least one",
                              code="bad_headcount")
    if salary_cents < 0:
        raise ValidationError("salary must not be negative",
                              code="bad_salary")
    vacancy_title = require_text(title, "a vacancy carries its title",
                                 code="blank_vacancy_title")
    named_team = require_text(team, "a vacancy names its team",
                              code="blank_team")
    with transaction(conn):
        return insert(conn, "vacancy", actor, status="open",
                      title=vacancy_title, team=named_team,
                      headcount=headcount,
                      opened_on=opened_on.isoformat(),
                      salary_cents=salary_cents)


def apply_candidate(conn: sqlite3.Connection, vacancy_id: int, *,
                    actor: str, name: str, email: str,
                    applied_on: date) -> Record:
    """Record a candidate application to an open vacancy."""
    candidate_name = require_text(name, "a candidate carries a name",
                                  code="blank_candidate_name")
    candidate_email = require_text(
        email, "a candidate carries an email",
        code="blank_candidate_email").lower()
    if "@" not in candidate_email:
        raise ValidationError("email must contain @",
                              code="bad_candidate_email")
    with transaction(conn):
        vacancy = load(conn, "vacancy", vacancy_id)
        require_status(vacancy, "vacancy", ("open",), "apply to")
        clash = conn.execute(
            "SELECT id FROM candidates WHERE vacancy_id = ?"
            " AND email = ?", (vacancy_id, candidate_email)).fetchone()
        if clash is not None:
            raise StateError("candidate already applied",
                             code="candidate_already_applied")
        return insert(conn, "candidate", actor, vacancy_id=vacancy_id,
                      status="applied", name=candidate_name,
                      email=candidate_email,
                      applied_on=applied_on.isoformat())


def schedule_interview(conn: sqlite3.Connection, candidate_id: int, *,
                       actor: str, interviewer: str,
                       interview_on: date) -> Record:
    """Schedule an interview, moving the candidate forward."""
    named_interviewer = require_text(
        interviewer, "an interview names its interviewer",
        code="blank_interviewer")
    with transaction(conn):
        candidate = load(conn, "candidate", candidate_id)
        require_status(candidate, "candidate",
                       ("applied", "screening", "interviewing"),
                       "interview")
        apply(conn, "candidate", candidate_id, actor,
              status="interviewing")
        return insert(conn, "interview", actor,
                      candidate_id=candidate_id, status="scheduled",
                      interviewer=named_interviewer,
                      interview_on=interview_on.isoformat())
