"""Training CLI verbs: courses, sessions and assessments."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, bool_arg, date_arg, period_verb
from voltline.domain import training_ops
from voltline.specs_training import COURSE_LEVELS

TRAINING_VERBS: tuple[Verb, ...] = (
    Verb(
        "training-course",
        "create-course",
        "create a training course",
        training_ops.create_course,
        args=(
            arg("--title", required=True),
            arg("--level", required=True, choices=COURSE_LEVELS),
            arg("--duration-hours", int, required=True),
            arg("--pass-mark", int, default=70),
            arg("--capacity", int, default=20),
        ),
    ),
    Verb(
        "training-course",
        "set-status",
        "publish or retire a course",
        training_ops.set_course_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("published", "retired")),),
    ),
    Verb(
        "training-course",
        "schedule-session",
        "schedule a session",
        training_ops.schedule_session,
        with_id=True,
        args=(
            arg("--session-on", date_arg, required=True),
            arg("--location", required=True),
            arg("--trainer", required=True),
        ),
    ),
    Verb(
        "course-session",
        "enrol",
        "enrol a learner",
        training_ops.enrol_learner,
        with_id=True,
        args=(
            arg("--learner-name", required=True),
            arg("--learner-email", required=True),
            arg("--enrolled-on", date_arg, required=True),
        ),
    ),
    Verb(
        "training-enrolment",
        "mark-attendance",
        "mark attended or no-show",
        training_ops.mark_attendance,
        with_id=True,
        args=(arg("--attended", bool_arg, required=True),),
    ),
    Verb(
        "training-enrolment",
        "cancel",
        "cancel an enrolment",
        training_ops.cancel_enrolment,
        with_id=True,
    ),
    Verb(
        "training-enrolment",
        "assess",
        "score an assessment",
        training_ops.record_assessment,
        with_id=True,
        args=(
            arg("--score", int, required=True),
            arg("--assessed-on", date_arg, required=True),
            arg("--assessor", required=True),
        ),
    ),
    Verb(
        "course-session",
        "roster",
        "learners on a session",
        training_ops.session_roster,
        with_id=True,
        actor=False,
    ),
    period_verb(
        "training-enrolment",
        "report",
        "enrolments and pass rate in a period",
        training_ops.training_report,
    ),
)
