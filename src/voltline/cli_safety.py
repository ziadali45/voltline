"""Safety CLI verbs: incidents, notification, corrective actions."""

from __future__ import annotations

from voltline.cli_common import (
    AT_ARG,
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    sweep_verb,
    today_verb,
    ts_arg,
)
from voltline.domain import safety_ops
from voltline.specs_safety import INCIDENT_KINDS, SEVERITIES

SAFETY_VERBS: tuple[Verb, ...] = (
    Verb(
        "safety-incident",
        "log",
        "report an incident or near miss",
        safety_ops.report_incident,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=INCIDENT_KINDS),
            arg("--severity", required=True, choices=SEVERITIES),
            arg("--occurred-at", ts_arg, required=True),
            arg("--description", required=True),
            arg("--reported-by", required=True),
            arg("--charge-point-id", int),
            arg("--injured-party"),
            arg("--immediate-action"),
            AT_ARG,
        ),
    ),
    Verb(
        "safety-incident",
        "notify-regulator",
        "record regulator notification against its deadline",
        safety_ops.notify_regulator,
        with_id=True,
        args=(AT_ARG,),
    ),
    Verb(
        "safety-incident",
        "investigate",
        "open the investigation under a named investigator",
        safety_ops.start_investigation,
        with_id=True,
        args=(arg("--investigator", required=True),),
    ),
    Verb(
        "safety-incident",
        "root-cause",
        "record the root cause and open corrective actions",
        safety_ops.record_root_cause,
        with_id=True,
        args=(arg("--root-cause", required=True),),
    ),
    Verb(
        "safety-incident",
        "add-action",
        "add a corrective action with owner and due date",
        safety_ops.add_action,
        with_id=True,
        args=(
            arg("--action", required=True),
            arg("--owner", required=True),
            arg("--due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "corrective-action",
        "complete",
        "mark an action done with its evidence",
        safety_ops.complete_action,
        with_id=True,
        args=(arg("--done-on", date_arg, required=True), arg("--evidence", required=True)),
    ),
    Verb(
        "corrective-action",
        "verify",
        "verify completed work; never your own",
        safety_ops.verify_action,
        with_id=True,
        args=(arg("--verified-by", required=True), arg("--verified-on", date_arg, required=True)),
    ),
    sweep_verb(
        "corrective-action",
        "sweep-overdue",
        "flag open actions past their due date",
        safety_ops.sweep_overdue_actions,
    ),
    Verb(
        "safety-incident",
        "close",
        "close once every action is verified",
        safety_ops.close_incident,
        with_id=True,
        args=(arg("--closed-on", date_arg, required=True),),
    ),
    today_verb(
        "safety-incident",
        "summary",
        "notification clock and action ages for one incident",
        safety_ops.incident_summary,
        with_id=True,
    ),
    period_verb(
        "safety-incident",
        "report",
        "severity mix, late notifications, action discipline",
        safety_ops.safety_report,
    ),
)
