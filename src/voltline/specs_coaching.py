"""Coaching specs: eco-driving programmes and challenges.

Drivers join efficiency challenges; trips are scored and
leaderboards reward smooth, efficient driving.
"""

from __future__ import annotations

from voltline.spec import day, entity, integer, ref_to, status, text

CHALLENGE_STATUSES = ("planned", "running", "ended")
ENTRY_STATUSES = ("entered", "completed", "withdrawn")

ECO_CHALLENGE = entity(
    "eco_challenge", "eco_challenges",
    "An eco-driving challenge for customers.",
    status(CHALLENGE_STATUSES, "planned"),
    text("name", required=True, max_length=200),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True, indexed=True),
    integer("target_permille", default=800, minimum=0,
            maximum=1000))

CHALLENGE_ENTRY = entity(
    "challenge_entry", "challenge_entries",
    "A customer entered in a challenge.",
    ref_to("eco_challenge"), ref_to("customer"),
    status(ENTRY_STATUSES, "entered"),
    integer("trips", default=0, minimum=0, protected=True),
    integer("score_permille", default=0, minimum=0, maximum=1000,
            protected=True))

COACHING_ENTITIES = (ECO_CHALLENGE, CHALLENGE_ENTRY)
