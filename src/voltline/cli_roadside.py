"""Roadside CLI verbs: cases, dispatch, resolution."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import roadside_ops
from voltline.specs_roadside import ISSUE_KINDS

ROADSIDE_VERBS: tuple[Verb, ...] = (
    Verb(
        "assistance-case",
        "open",
        "open an assistance case",
        roadside_ops.open_case,
        args=(
            CUSTOMER_ID_ARG,
            arg("--issue", required=True, choices=ISSUE_KINDS),
            arg("--opened-on", date_arg, required=True),
            arg("--site-id", int),
        ),
    ),
    Verb(
        "assistance-case",
        "dispatch",
        "dispatch a provider",
        roadside_ops.dispatch_provider,
        with_id=True,
        args=(arg("--provider", required=True), arg("--dispatched-on", date_arg, required=True)),
    ),
    Verb(
        "assistance-case",
        "resolve",
        "resolve a case",
        roadside_ops.resolve_case,
        with_id=True,
        args=(
            arg("--resolved-on", date_arg, required=True),
            arg("--response-minutes", int, required=True),
            arg("--cost-cents", int, default=0),
        ),
    ),
    period_verb(
        "assistance-case", "report", "roadside cases in a period", roadside_ops.roadside_report
    ),
)
