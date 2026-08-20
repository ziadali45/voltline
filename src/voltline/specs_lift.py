"""Lift specs: passenger lifts and examinations.

Lifts are examined twice a year; entrapments are
logged with rescue times.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

LIFT_STATUSES = ("in_service", "out_of_service", "modernising")
EXAM_RESULTS = ("pass", "pass_with_defects", "fail")

PASSENGER_LIFT = entity(
    "passenger_lift",
    "passenger_lifts",
    "A passenger lift.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    status(LIFT_STATUSES, "in_service"),
    integer("capacity_persons", required=True, minimum=1),
    day("next_exam_on", required=True, indexed=True),
)

LIFT_EXAM = entity(
    "lift_exam",
    "lift_exams",
    "A lift examination.",
    ref_to("passenger_lift"),
    enum("result", EXAM_RESULTS, required=True),
    text("examiner", required=True, max_length=200),
    day("examined_on", required=True, indexed=True),
)

LIFT_ENTITIES = (PASSENGER_LIFT, LIFT_EXAM)
