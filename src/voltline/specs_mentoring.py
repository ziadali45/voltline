"""Mentoring specs: pairings, sessions and goals.

New technicians are paired with experienced mentors; sessions
and goals track progress to sign-off.
"""

from __future__ import annotations

from voltline.spec import day, entity, integer, ref_to, status, text

PAIRING_STATUSES = ("active", "completed", "ended")
SESSION_STATUSES = ("scheduled", "held", "missed")
GOAL_STATUSES = ("open", "achieved", "dropped")

MENTOR_PAIRING = entity(
    "mentor_pairing",
    "mentor_pairings",
    "A mentor paired with a mentee.",
    status(PAIRING_STATUSES, "active"),
    text("mentor", required=True, max_length=120, indexed=True),
    text("mentee", required=True, max_length=120, indexed=True),
    day("started_on", required=True, indexed=True),
    day("ended_on", protected=True),
)

MENTOR_SESSION = entity(
    "mentor_session",
    "mentor_sessions",
    "A mentoring session.",
    ref_to("mentor_pairing"),
    status(SESSION_STATUSES, "scheduled"),
    day("session_on", required=True, indexed=True),
    integer("minutes", default=0, minimum=0, protected=True),
    text("notes", max_length=1000, protected=True),
)

MENTOR_GOAL = entity(
    "mentor_goal",
    "mentor_goals",
    "A development goal for a mentee.",
    ref_to("mentor_pairing"),
    status(GOAL_STATUSES, "open"),
    text("description", required=True, max_length=500),
    day("due_on", required=True, indexed=True),
    day("achieved_on", protected=True),
)

MENTORING_ENTITIES = (MENTOR_PAIRING, MENTOR_SESSION, MENTOR_GOAL)
