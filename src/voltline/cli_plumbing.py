"""Plumbing CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import plumbing_ops
from voltline.specs_plumbing import JOB_KINDS, JOB_PRIORITIES

PLUMBING_VERBS: tuple[Verb, ...] = (
    Verb(
        "plumbing-job",
        "raise",
        "raise a plumbing job",
        plumbing_ops.raise_job,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=JOB_KINDS),
            arg("--priority", required=True, choices=JOB_PRIORITIES),
            arg("--raised-on", date_arg, required=True),
        ),
    ),
    Verb(
        "plumbing-job",
        "complete",
        "complete a plumbing job",
        plumbing_ops.complete_job,
        with_id=True,
        args=(arg("--cost-cents", int, required=True),),
    ),
    Verb(
        "water-meter",
        "register",
        "register a water meter",
        plumbing_ops.register_meter,
        args=(SITE_ID_ARG, arg("--serial", required=True)),
    ),
    Verb(
        "water-meter",
        "read",
        "read a water meter",
        plumbing_ops.read_meter,
        with_id=True,
        args=(
            arg("--reading-litres", int, required=True),
            arg("--read-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "plumbing-job", "report", "plumbing jobs in a period", plumbing_ops.plumbing_report
    ),
)
