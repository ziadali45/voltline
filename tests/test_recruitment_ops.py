"""Recruitment: hires fill the vacancy at headcount."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import recruitment_ops
from voltline.store import rid


def test_hiring_fills_vacancy(conn: sqlite3.Connection) -> None:
    vacancy = recruitment_ops.open_vacancy(
        conn,
        actor=ACTOR,
        title="Field technician",
        team="Ops",
        headcount=1,
        opened_on=date(2026, 12, 1),
    )
    candidate = recruitment_ops.apply_candidate(
        conn,
        rid(vacancy),
        actor=ACTOR,
        name="Mona",
        email="mona@example.com",
        applied_on=date(2026, 12, 3),
    )
    interview = recruitment_ops.schedule_interview(
        conn, rid(candidate), actor=ACTOR, interviewer="Lead", interview_on=date(2026, 12, 8)
    )
    recruitment_ops.score_interview(conn, rid(interview), actor=ACTOR, score=88)
    recruitment_ops.decide_candidate(conn, rid(candidate), actor=ACTOR, outcome="offered")
    recruitment_ops.decide_candidate(conn, rid(candidate), actor=ACTOR, outcome="hired")
    status = conn.execute("SELECT status FROM vacancies WHERE id = ?", (rid(vacancy),)).fetchone()[
        "status"
    ]
    assert status == "filled"
    report = recruitment_ops.recruitment_report(conn, *DECEMBER)
    assert report["hire_permille"] == 1000
    assert report["mean_interview_score"] == 88
    assert report["candidate_count"] == 1
    assert (
        refusal_code(
            lambda: recruitment_ops.apply_candidate(
                conn,
                rid(vacancy),
                actor=ACTOR,
                name="Mona Again",
                email="mona@example.com",
                applied_on=date(2026, 12, 4),
            )
        )
        == "invalid_state"
    )
    assert (
        refusal_code(
            lambda: recruitment_ops.open_vacancy(
                conn,
                actor=ACTOR,
                title="Ghost role",
                team="Ops",
                headcount=0,
                opened_on=date(2026, 12, 5),
            )
        )
        == "bad_headcount"
    )


def test_recruitment_cli(db_path: Path) -> None:
    vacancy = cli_json(
        db_path,
        "vacancy",
        "open",
        "--title",
        "Technician",
        "--team",
        "Ops",
        "--headcount",
        "2",
        "--opened-on",
        "2026-12-01",
    )
    assert vacancy["status"] == "open"
