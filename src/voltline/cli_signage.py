"""Signage CLI verbs: signs, inspections and remediation."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    today_verb,
)
from voltline.domain import signage_ops
from voltline.specs_signage import SIGN_KINDS

SIGNAGE_VERBS: tuple[Verb, ...] = (
    Verb(
        "site-sign",
        "plan",
        "plan a sign",
        signage_ops.plan_sign,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=SIGN_KINDS),
            arg("--location", required=True),
        ),
    ),
    Verb(
        "site-sign",
        "install",
        "mark a sign installed",
        signage_ops.install_sign,
        with_id=True,
        args=(arg("--installed-on", date_arg, required=True),),
    ),
    Verb(
        "site-sign",
        "inspect",
        "inspect a sign",
        signage_ops.inspect_sign,
        with_id=True,
        args=(
            arg("--inspected-on", date_arg, required=True),
            arg("--inspector", required=True),
            arg("--score", int, required=True),
            arg("--defects"),
        ),
    ),
    Verb(
        "sign-remediation",
        "complete",
        "complete remediation",
        signage_ops.complete_remediation,
        with_id=True,
        args=(arg("--done-on", date_arg, required=True),),
    ),
    today_verb(
        "site-sign",
        "due-inspection",
        "signs due an inspection",
        signage_ops.signs_due_inspection,
        extra=(arg("--within-days", int, default=30),),
    ),
    period_verb(
        "sign-inspection",
        "report",
        "inspections and pass rate in a period",
        signage_ops.signage_report,
    ),
)
