"""Pest CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import pest_ops
from voltline.specs_pest import PEST_KINDS

PEST_VERBS: tuple[Verb, ...] = (
    Verb(
        "pest-visit",
        "schedule",
        "schedule a pest visit",
        pest_ops.schedule_visit,
        args=(
            SITE_ID_ARG,
            arg("--provider", required=True),
            arg("--visit-on", date_arg, required=True),
        ),
    ),
    Verb(
        "pest-visit",
        "complete",
        "complete a pest visit",
        pest_ops.complete_visit,
        with_id=True,
        args=(arg("--stations-checked", int, required=True),),
    ),
    Verb(
        "pest-finding",
        "log",
        "log a pest finding",
        pest_ops.log_finding,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=PEST_KINDS),
            arg("--found-on", date_arg, required=True),
        ),
    ),
    Verb(
        "pest-finding",
        "clear",
        "clear a finding",
        pest_ops.clear_finding,
        with_id=True,
        args=(arg("--cleared-on", date_arg, required=True),),
    ),
    period_verb("pest-visit", "report", "pest work in a period", pest_ops.pest_report),
)
