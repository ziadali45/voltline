"""Surveys: detractors raise follow-ups, NPS arithmetic holds."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import survey_ops
from voltline.errors import ValidationError
from voltline.store import Record, rid


def _campaign(conn: sqlite3.Connection) -> Record:
    campaign = survey_ops.create_campaign(
        conn,
        actor=ACTOR,
        title="December NPS",
        kind="nps",
        opens_on=date(2026, 12, 1),
        closes_on=date(2026, 12, 31),
        target_responses=4,
    )
    return survey_ops.set_campaign_status(conn, rid(campaign), actor=ACTOR, status="open")


def test_detractor_followup_and_nps(conn: sqlite3.Connection) -> None:
    campaign = _campaign(conn)
    for score in (10, 9, 7, 4):
        survey_ops.record_response(
            conn, rid(campaign), actor=ACTOR, score=score, responded_on=date(2026, 12, 15)
        )
    summary = survey_ops.campaign_summary(conn, rid(campaign))
    assert summary["promoters"] == 2
    assert summary["detractors"] == 1
    assert summary["nps"] == 25
    followups = conn.execute("SELECT id, due_on FROM survey_followups").fetchall()
    assert len(followups) == 1
    assert followups[0]["due_on"] == "2026-12-18"
    resolved = survey_ops.resolve_followup(
        conn,
        int(followups[0]["id"]),
        actor=ACTOR,
        resolved_on=date(2026, 12, 17),
        resolution_note="Called; refund issued",
    )
    assert resolved["status"] == "resolved"


def test_survey_guards(conn: sqlite3.Connection) -> None:
    campaign = _campaign(conn)
    with pytest.raises(ValidationError) as score:
        survey_ops.record_response(
            conn, rid(campaign), actor=ACTOR, score=11, responded_on=date(2026, 12, 15)
        )
    assert score.value.code == "bad_survey_score"
    with pytest.raises(ValidationError) as window:
        survey_ops.record_response(
            conn, rid(campaign), actor=ACTOR, score=8, responded_on=date(2027, 1, 5)
        )
    assert window.value.code == "response_outside_window"
    report = survey_ops.survey_report(conn, *DECEMBER)
    assert report["response_count"] == 0


def test_survey_cli(db_path: Path) -> None:
    campaign = cli_json(
        db_path,
        "survey-campaign",
        "create-campaign",
        "--title",
        "NPS",
        "--kind",
        "nps",
        "--opens-on",
        "2026-12-01",
        "--closes-on",
        "2026-12-31",
    )
    cli_json(db_path, "survey-campaign", "set-status", str(campaign["id"]), "--status", "open")
    response = cli_json(
        db_path,
        "survey-campaign",
        "record-response",
        str(campaign["id"]),
        "--score",
        "10",
        "--responded-on",
        "2026-12-15",
    )
    assert response["status"] == "recorded"
