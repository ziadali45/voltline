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
    grouped_counts,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
    rows_total,
)
from voltline.domain.family import grouped_sum, load_in_status, refuse_when, require_unique
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def open_vacancy(
    conn: sqlite3.Connection,
    *,
    actor: str,
    title: str,
    team: str,
    headcount: int,
    opened_on: date,
    salary_cents: int = 0,
) -> Record:
    """Open a vacancy for a team."""
    refuse_when(
        headcount < 1, "headcount is at least one", code="bad_headcount", error=ValidationError
    )
    refuse_when(
        salary_cents < 0, "salary must not be negative", code="bad_salary", error=ValidationError
    )
    vacancy_title = require_text(title, "a vacancy carries its title", code="blank_vacancy_title")
    named_team = require_text(team, "a vacancy names its team", code="blank_team")
    with transaction(conn):
        return insert(
            conn,
            "vacancy",
            actor,
            status="open",
            title=vacancy_title,
            team=named_team,
            headcount=headcount,
            opened_on=opened_on.isoformat(),
            salary_cents=salary_cents,
        )


def apply_candidate(
    conn: sqlite3.Connection,
    vacancy_id: int,
    *,
    actor: str,
    name: str,
    email: str,
    applied_on: date,
) -> Record:
    """Record a candidate application to an open vacancy."""
    candidate_name = require_text(name, "a candidate carries a name", code="blank_candidate_name")
    candidate_email = require_text(
        email, "a candidate carries an email", code="blank_candidate_email"
    ).lower()
    refuse_when(
        "@" not in candidate_email,
        "email must contain @",
        code="bad_candidate_email",
        error=ValidationError,
    )
    with transaction(conn):
        load_in_status(
            conn,
            "vacancy",
            vacancy_id,
            ("open",),
            f"cannot apply to vacancy {vacancy_id} while it is {{status}} (allowed: open)",
            code="invalid_state",
        )
        require_unique(
            conn,
            "candidate",
            "candidate already applied",
            code="candidate_already_applied",
            vacancy_id=vacancy_id,
            email=candidate_email,
        )
        return insert(
            conn,
            "candidate",
            actor,
            vacancy_id=vacancy_id,
            status="applied",
            name=candidate_name,
            email=candidate_email,
            applied_on=applied_on.isoformat(),
        )


def schedule_interview(
    conn: sqlite3.Connection, candidate_id: int, *, actor: str, interviewer: str, interview_on: date
) -> Record:
    """Schedule an interview, moving the candidate forward."""
    named_interviewer = require_text(
        interviewer, "an interview names its interviewer", code="blank_interviewer"
    )
    with transaction(conn):
        load_in_status(
            conn,
            "candidate",
            candidate_id,
            ("applied", "screening", "interviewing"),
            f"cannot interview candidate {candidate_id} while it is"
            " {status} (allowed:"
            " applied, screening, interviewing)",
            code="invalid_state",
        )
        apply(conn, "candidate", candidate_id, actor, status="interviewing")
        return insert(
            conn,
            "interview",
            actor,
            candidate_id=candidate_id,
            status="scheduled",
            interviewer=named_interviewer,
            interview_on=interview_on.isoformat(),
        )


def score_interview(
    conn: sqlite3.Connection, interview_id: int, *, actor: str, score: int
) -> Record:
    """Record an interview score out of 100."""
    refuse_when(
        not (0 <= score <= 100),
        "score sits outside 0..100",
        code="bad_interview_score",
        error=ValidationError,
    )
    with transaction(conn):
        load_in_status(
            conn,
            "interview",
            interview_id,
            ("scheduled",),
            f"cannot score interview {interview_id} while it is {{status}} (allowed: scheduled)",
            code="invalid_state",
        )
        return apply(conn, "interview", interview_id, actor, status="held", score=score)


def decide_candidate(
    conn: sqlite3.Connection, candidate_id: int, *, actor: str, outcome: str
) -> Record:
    """Offer, hire or reject a candidate; hires fill vacancies."""
    refuse_when(
        outcome not in ("offered", "hired", "rejected"),
        f"unknown outcome {outcome!r}",
        code="bad_candidate_outcome",
        error=ValidationError,
    )
    with transaction(conn):
        candidate = load(conn, "candidate", candidate_id)
        allowed = (
            ("interviewing",)
            if outcome == "offered"
            else (
                ("offered",)
                if outcome == "hired"
                else ("applied", "screening", "interviewing", "offered")
            )
        )
        require_status(candidate, "candidate", allowed, "decide")
        decided = apply(conn, "candidate", candidate_id, actor, status=outcome)
        if outcome == "hired":
            vacancy_id = as_int(candidate, "vacancy_id")
            vacancy = load(conn, "vacancy", vacancy_id)
            hires = conn.execute(
                "SELECT COUNT(*) AS n FROM candidates WHERE vacancy_id = ? AND status = 'hired'",
                (vacancy_id,),
            ).fetchone()["n"]
            if hires >= as_int(vacancy, "headcount"):
                apply(conn, "vacancy", vacancy_id, actor, status="filled")
        return decided


def recruitment_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Applications, hires and conversion in a period."""
    hiring_period = checked_period(start, end)
    candidates = grouped_rows(
        conn, "candidate", "status", date_field="applied_on", period=hiring_period
    )
    interviews = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(score), 0) AS score"
        " FROM interviews WHERE interview_on >= ?"
        " AND interview_on <= ? AND status = 'held'",
        (hiring_period[0], hiring_period[1]),
    ).fetchone()
    hired = grouped_sum(candidates, "status", "hired", "n")
    candidate_count = rows_total(candidates)
    return {
        "period": hiring_period,
        "candidate_count": candidate_count,
        "candidates_by_status": grouped_counts(candidates),
        "hire_permille": permille_of(hired, candidate_count),
        "mean_interview_score": round_ratio(int(interviews["score"]), int(interviews["n"]))
        if int(interviews["n"])
        else 0,
    }
