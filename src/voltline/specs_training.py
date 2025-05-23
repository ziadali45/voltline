"""Training specs: courses, enrolments and assessments.

Staff competency is built through courses with dated sessions.
Enrolments track attendance, assessments record pass marks, and
a passed assessment is the evidence certification relies on.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

COURSE_STATUSES = ("draft", "published", "retired")
COURSE_LEVELS = ("foundation", "intermediate", "advanced")
ENROLMENT_STATUSES = ("enrolled", "attended", "no_show", "cancelled",
                      "completed")
ASSESSMENT_STATUSES = ("passed", "failed", "void")

TRAINING_COURSE = entity(
    "training_course", "training_courses",
    "A staff training course with a pass mark.",
    status(COURSE_STATUSES, "draft"),
    text("title", required=True, max_length=160),
    enum("level", COURSE_LEVELS, required=True, indexed=True),
    integer("duration_hours", required=True, minimum=1),
    integer("pass_mark", default=70, minimum=1, maximum=100),
    integer("capacity", default=20, minimum=1))

COURSE_SESSION = entity(
    "course_session", "course_sessions",
    "One scheduled running of a training course.",
    ref_to("training_course"), status(("scheduled", "held",
                                       "cancelled"), "scheduled"),
    day("session_on", required=True, indexed=True),
    text("location", required=True, max_length=160),
    text("trainer", required=True, max_length=120))

TRAINING_ENROLMENT = entity(
    "training_enrolment", "training_enrolments",
    "One person's place on a course session.",
    ref_to("course_session"), status(ENROLMENT_STATUSES, "enrolled"),
    text("learner_name", required=True, max_length=160),
    text("learner_email", required=True, max_length=200),
    day("enrolled_on", required=True))

ASSESSMENT_RESULT = entity(
    "assessment_result", "assessment_results",
    "A scored assessment attempt for an enrolment.",
    ref_to("training_enrolment"), status(ASSESSMENT_STATUSES, "passed"),
    integer("score", required=True, minimum=0, maximum=100),
    day("assessed_on", required=True, indexed=True),
    text("assessor", required=True, max_length=120))

TRAINING_ENTITIES = (TRAINING_COURSE, COURSE_SESSION,
                     TRAINING_ENROLMENT, ASSESSMENT_RESULT)
