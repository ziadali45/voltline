"""Recruitment operations: pipeline, interviews, offers.

A vacancy fills when hires reach headcount; candidates move
through stages and cannot be offered twice.
"""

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
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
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
        raise ValidationError("email must contain @", code="bad_candidate_email")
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


def score_interview(conn: sqlite3.Connection, interview_id: int, *,
                    actor: str, score: int) -> Record:
    """Record an interview score out of 100."""
    if not 0 <= score <= 100:
        raise ValidationError("score sits outside 0..100", code="bad_interview_score")
    with transaction(conn):
        interview = load(conn, "interview", interview_id)
        require_status(interview, "interview", ("scheduled",),
                       "score")
        return apply(conn, "interview", interview_id, actor,
                     status="held", score=score)


def decide_candidate(conn: sqlite3.Connection, candidate_id: int, *,
                     actor: str, outcome: str) -> Record:
    """Offer, hire or reject a candidate; hires fill vacancies."""
    if outcome not in ("offered", "hired", "rejected"):
        raise ValidationError(f"unknown outcome {outcome!r}", code="bad_candidate_outcome")
    with transaction(conn):
        candidate = load(conn, "candidate", candidate_id)
        allowed = ("interviewing",) if outcome == "offered" else (
            ("offered",) if outcome == "hired" else
            ("applied", "screening", "interviewing", "offered"))
        require_status(candidate, "candidate", allowed, "decide")
        decided = apply(conn, "candidate", candidate_id, actor,
                        status=outcome)
        if outcome == "hired":
            vacancy_id = as_int(candidate, "vacancy_id")
            vacancy = load(conn, "vacancy", vacancy_id)
            hires = conn.execute(
                "SELECT COUNT(*) AS n FROM candidates"
                " WHERE vacancy_id = ? AND status = 'hired'",
                (vacancy_id,)).fetchone()["n"]
            if hires >= as_int(vacancy, "headcount"):
                apply(conn, "vacancy", vacancy_id, actor,
                      status="filled")
        return decided


def recruitment_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Applications, hires and conversion in a period."""
    hiring_period = checked_period(start, end)
    candidates = conn.execute(
        "SELECT status, COUNT(*) AS n FROM candidates"
        " WHERE applied_on >= ? AND applied_on <= ? GROUP BY status",
        (hiring_period[0], hiring_period[1])).fetchall()
    interviews = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(score), 0) AS score"
        " FROM interviews WHERE interview_on >= ?"
        " AND interview_on <= ? AND status = 'held'",
        (hiring_period[0], hiring_period[1])).fetchone()
    hired = sum(int(row["n"]) for row in candidates
                if row["status"] == "hired")
    candidate_count = sum(int(row["n"]) for row in candidates)
    return {"period": hiring_period,
            "candidate_count": candidate_count,
            "candidates_by_status": {row["status"]: int(row["n"])
                                     for row in candidates},
            "hire_permille": permille_of(hired, candidate_count),
            "mean_interview_score": round_ratio(
                int(interviews["score"]), int(interviews["n"]))
            if int(interviews["n"]) else 0}
