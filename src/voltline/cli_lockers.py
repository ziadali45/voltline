"""Locker CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import lockers_ops
from voltline.specs_lockers import AUDIT_RESULTS

LOCKERS_VERBS: tuple[Verb, ...] = (
    Verb(
        "staff-locker",
        "register",
        "register a staff locker",
        lockers_ops.register_locker,
        args=(SITE_ID_ARG, arg("--label", required=True), arg("--team")),
    ),
    Verb(
        "staff-locker",
        "allocate",
        "allocate a locker",
        lockers_ops.allocate_locker,
        with_id=True,
        args=(arg("--holder", required=True), arg("--allocated-on", date_arg, required=True)),
    ),
    Verb(
        "staff-locker",
        "audit",
        "audit a locker",
        lockers_ops.audit_locker,
        with_id=True,
        args=(
            arg("--result", required=True, choices=AUDIT_RESULTS),
            arg("--auditor", required=True),
            arg("--audited-on", date_arg, required=True),
        ),
    ),
    period_verb("staff-locker", "report", "locker audits in a period", lockers_ops.lockers_report),
)
