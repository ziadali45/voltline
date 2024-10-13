"""Commissioning CLI verbs: projects, checks, readiness, acceptance."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, arg, date_arg, period_verb, register_verbs, ts_arg
from voltline.domain import commissioning_ops
from voltline.specs_commissioning import CHECK_KINDS

COMMISSIONING_VERBS: tuple[Verb, ...] = (
    Verb("commissioning-project", "open", "open an acceptance project",
         commissioning_ops.open_project, args=(
             arg("--site-id", int, required=True), arg("--contractor", required=True),
             arg("--planned-on", date_arg, required=True),
             arg("--charge-point-id", int), arg("--grid-connection-ref"))),
    Verb("commissioning-project", "schedule-check", "schedule a check attempt",
         commissioning_ops.schedule_check, with_id=True,
         args=(arg("--kind", required=True, choices=CHECK_KINDS),)),
    Verb("commissioning-check", "record", "record a pending check outcome",
         commissioning_ops.record_check_result, with_id=True, args=(
             arg("--result", required=True, choices=("passed", "failed", "waived")),
             arg("--checker", required=True), arg("--at", ts_arg),
             arg("--measured-value"), arg("--notes"))),
    Verb("commissioning-project", "readiness",
         "readiness from the latest attempt of each kind",
         commissioning_ops.project_readiness, actor=False, with_id=True),
    Verb("commissioning-project", "accept",
         "accept a ready project and bring its site live",
         commissioning_ops.accept_project, with_id=True,
         args=(arg("--on", date_arg, required=True),)),
    Verb("commissioning-project", "block", "block on a named dependency",
         commissioning_ops.block_project, with_id=True,
         args=(arg("--reason", required=True),)),
    Verb("commissioning-project", "unblock", "return a blocked project to work",
         commissioning_ops.unblock_project, with_id=True),
    Verb("commissioning-project", "reject", "reject acceptance with its grounds",
         commissioning_ops.reject_project, with_id=True,
         args=(arg("--reason", required=True),)),
    Verb("commissioning-project", "overdue",
         "open projects past planned date plus grace",
         commissioning_ops.overdue_projects, actor=False, args=(
             arg("--today", date_arg, required=True, positional=True),
             arg("--grace-days", int, default=14))),
    period_verb("commissioning-project", "report",
                "acceptance throughput and first-time pass rate",
                commissioning_ops.commissioning_report),
    Verb("site", "commissioning-history", "every acceptance project for a site",
         commissioning_ops.site_commissioning_history, actor=False, with_id=True),
)


def register_commissioning_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, COMMISSIONING_VERBS)
