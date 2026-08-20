"""People specs: shift rosters, appraisals, exit interviews.

Site teams work rostered shifts; staff get appraisals and
leavers give exit interviews with tracked themes.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

SHIFT_KINDS = ("early", "late", "night", "on_call")
SHIFT_STATUSES = ("rostered", "worked", "swapped", "absent")
APPRAISAL_STATUSES = ("scheduled", "held", "signed_off")
RATINGS = ("exceeds", "meets", "developing", "below")
EXIT_THEMES = ("pay", "management", "workload", "career", "relocation", "other")

SHIFT = entity(
    "shift",
    "shifts",
    "A rostered staff shift at a site.",
    ref_to("site"),
    text("staff_name", required=True, max_length=200, indexed=True),
    enum("kind", SHIFT_KINDS, required=True, indexed=True),
    status(SHIFT_STATUSES, "rostered"),
    day("shift_on", required=True, indexed=True),
    integer("hours", required=True, minimum=1),
)

APPRAISAL = entity(
    "appraisal",
    "appraisals",
    "A staff appraisal.",
    text("staff_name", required=True, max_length=200, indexed=True),
    text("reviewer", required=True, max_length=200),
    status(APPRAISAL_STATUSES, "scheduled"),
    enum("rating", RATINGS, indexed=True),
    day("scheduled_on", required=True, indexed=True),
    day("held_on", protected=True),
)

EXIT_INTERVIEW = entity(
    "exit_interview",
    "exit_interviews",
    "An exit interview with a leaver.",
    text("staff_name", required=True, max_length=200),
    enum("theme", EXIT_THEMES, required=True, indexed=True),
    day("interviewed_on", required=True, indexed=True),
    integer("would_return", default=0, minimum=0),
)

STAFF_ENTITIES = (SHIFT, APPRAISAL, EXIT_INTERVIEW)
