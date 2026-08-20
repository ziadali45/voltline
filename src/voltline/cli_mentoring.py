"""Mentoring CLI verbs: pairings, sessions, goals."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import mentoring_ops

MENTORING_VERBS: tuple[Verb, ...] = (
    Verb(
        "mentor-pairing",
        "pair",
        "pair mentor and mentee",
        mentoring_ops.pair_mentor,
        args=(
            arg("--mentor", required=True),
            arg("--mentee", required=True),
            arg("--started-on", date_arg, required=True),
        ),
    ),
    Verb(
        "mentor-pairing",
        "schedule",
        "schedule a session",
        mentoring_ops.schedule_session,
        with_id=True,
        args=(arg("--session-on", date_arg, required=True),),
    ),
    Verb(
        "mentor-session",
        "hold",
        "record a held session",
        mentoring_ops.hold_session,
        with_id=True,
        args=(arg("--minutes", int, required=True), arg("--notes", required=True)),
    ),
    Verb(
        "mentor-pairing",
        "set-goal",
        "set a goal",
        mentoring_ops.set_goal,
        with_id=True,
        args=(arg("--description", required=True), arg("--due-on", date_arg, required=True)),
    ),
    Verb(
        "mentor-goal",
        "achieve",
        "achieve a goal",
        mentoring_ops.achieve_goal,
        with_id=True,
        args=(arg("--achieved-on", date_arg, required=True),),
    ),
    Verb(
        "mentor-pairing",
        "complete",
        "complete a pairing",
        mentoring_ops.complete_pairing,
        with_id=True,
        args=(arg("--ended-on", date_arg, required=True),),
    ),
    period_verb(
        "mentor-session", "report", "mentoring in a period", mentoring_ops.mentoring_report
    ),
)
