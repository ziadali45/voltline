"""Recruitment specs: vacancies, candidates and interviews.

Hiring runs from vacancy to offer; interview scores are kept
so decisions can be audited.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

VACANCY_STATUSES = ("open", "filled", "frozen", "closed")
CANDIDATE_STATUSES = (
    "applied",
    "screening",
    "interviewing",
    "offered",
    "hired",
    "rejected",
    "withdrawn",
)
INTERVIEW_STATUSES = ("scheduled", "held", "cancelled")

VACANCY = entity(
    "vacancy",
    "vacancies",
    "An open role to fill.",
    status(VACANCY_STATUSES, "open"),
    text("title", required=True, max_length=200),
    text("team", required=True, max_length=120, indexed=True),
    integer("headcount", required=True, minimum=1),
    day("opened_on", required=True, indexed=True),
    cents("salary_cents", default=0, minimum=0),
)

CANDIDATE = entity(
    "candidate",
    "candidates",
    "A person applying for a vacancy.",
    ref_to("vacancy"),
    status(CANDIDATE_STATUSES, "applied"),
    text("name", required=True, max_length=200),
    text("email", required=True, max_length=254, indexed=True),
    day("applied_on", required=True, indexed=True),
)

INTERVIEW = entity(
    "interview",
    "interviews",
    "An interview with a candidate.",
    ref_to("candidate"),
    status(INTERVIEW_STATUSES, "scheduled"),
    text("interviewer", required=True, max_length=120),
    day("interview_on", required=True, indexed=True),
    integer("score", protected=True),
)

RECRUITMENT_ENTITIES = (VACANCY, CANDIDATE, INTERVIEW)
