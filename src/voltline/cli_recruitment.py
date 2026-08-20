"""Recruitment CLI verbs: vacancies, candidates, interviews."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import recruitment_ops

RECRUITMENT_VERBS: tuple[Verb, ...] = (
    Verb(
        "vacancy",
        "open",
        "open a vacancy",
        recruitment_ops.open_vacancy,
        args=(
            arg("--title", required=True),
            arg("--team", required=True),
            arg("--headcount", int, required=True),
            arg("--opened-on", date_arg, required=True),
            arg("--salary-cents", int, default=0),
        ),
    ),
    Verb(
        "vacancy",
        "apply",
        "record an application",
        recruitment_ops.apply_candidate,
        with_id=True,
        args=(
            arg("--name", required=True),
            arg("--email", required=True),
            arg("--applied-on", date_arg, required=True),
        ),
    ),
    Verb(
        "candidate",
        "interview",
        "schedule an interview",
        recruitment_ops.schedule_interview,
        with_id=True,
        args=(arg("--interviewer", required=True), arg("--interview-on", date_arg, required=True)),
    ),
    Verb(
        "interview",
        "score",
        "score an interview",
        recruitment_ops.score_interview,
        with_id=True,
        args=(arg("--score", int, required=True),),
    ),
    Verb(
        "candidate",
        "decide",
        "offer, hire or reject",
        recruitment_ops.decide_candidate,
        with_id=True,
        args=(arg("--outcome", required=True, choices=("offered", "hired", "rejected")),),
    ),
    period_verb("candidate", "report", "hiring in a period", recruitment_ops.recruitment_report),
)
