"""Grant CLI verbs: programmes, claims, tranches."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    today_verb,
)
from voltline.domain import grant_ops

GRANT_VERBS: tuple[Verb, ...] = (
    Verb(
        "grant-programme",
        "open-programme",
        "create a grant programme",
        grant_ops.create_programme,
        args=(
            arg("--name", required=True),
            arg("--funder", required=True),
            arg("--budget-cents", int, required=True),
            arg("--share-bps", int, required=True),
            arg("--cap-cents", int, required=True),
            arg("--opens-on", date_arg, required=True),
            arg("--closes-on", date_arg, required=True),
        ),
    ),
    Verb(
        "grant-programme",
        "set-status",
        "open or close a programme",
        grant_ops.set_programme_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("open", "closed")),),
    ),
    Verb(
        "grant-programme",
        "claim",
        "submit a claim for a site",
        grant_ops.submit_claim,
        with_id=True,
        args=(
            SITE_ID_ARG,
            arg("--eligible-cents", int, required=True),
            arg("--submitted-on", date_arg, required=True),
        ),
    ),
    Verb(
        "grant-claim",
        "approve",
        "approve a claim against the programme budget",
        grant_ops.approve_claim,
        with_id=True,
    ),
    reason_verb("grant-claim", "reject", "reject a claim with grounds", grant_ops.reject_claim),
    Verb(
        "grant-claim",
        "add-tranche",
        "schedule a milestone tranche",
        grant_ops.add_tranche,
        with_id=True,
        args=(
            arg("--milestone", required=True),
            arg("--share-bps", int, required=True),
            arg("--due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "grant-tranche",
        "release",
        "release a tranche payment",
        grant_ops.release_tranche,
        with_id=True,
        args=(arg("--released-on", date_arg, required=True),),
    ),
    Verb(
        "grant-programme",
        "summary",
        "budget committed, paid and remaining",
        grant_ops.programme_summary,
        with_id=True,
        actor=False,
    ),
    today_verb(
        "grant-tranche",
        "due",
        "tranches due in the horizon",
        grant_ops.tranches_due,
        extra=(arg("--within-days", int, default=30),),
    ),
    period_verb(
        "grant-claim", "report", "claims and grants committed in a period", grant_ops.grant_report
    ),
    period_verb("grant-claim", "trend", "grant trend vs previous period", grant_ops.grant_trend),
)
