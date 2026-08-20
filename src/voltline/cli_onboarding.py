"""Onboarding CLI verbs: partners, checks, go-live."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import onboarding_ops
from voltline.specs_onboarding import CHECK_KINDS

ONBOARDING_VERBS: tuple[Verb, ...] = (
    Verb(
        "partner-onboarding",
        "start",
        "start onboarding",
        onboarding_ops.start_onboarding,
        args=(
            arg("--partner-name", required=True),
            arg("--contact-email", required=True),
            arg("--started-on", date_arg, required=True),
        ),
    ),
    Verb(
        "partner-onboarding",
        "add-check",
        "add a check",
        onboarding_ops.add_check,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=CHECK_KINDS),
            arg("--owner", required=True),
            arg("--due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "onboarding-check",
        "decide",
        "decide a check",
        onboarding_ops.decide_check,
        with_id=True,
        args=(
            arg("--outcome", required=True, choices=("passed", "failed", "waived")),
            arg("--decided-on", date_arg, required=True),
        ),
    ),
    Verb(
        "partner-onboarding",
        "go-live",
        "take partner live",
        onboarding_ops.go_live,
        with_id=True,
        args=(arg("--live-on", date_arg, required=True),),
    ),
    period_verb(
        "partner-onboarding", "report", "onboarding in a period", onboarding_ops.onboarding_report
    ),
)
