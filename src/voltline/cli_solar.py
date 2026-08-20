"""Solar CLI verbs: arrays, readings and export settlements."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import solar_ops
from voltline.specs_solar import MOUNTINGS

SOLAR_VERBS: tuple[Verb, ...] = (
    Verb(
        "solar-array",
        "register",
        "register a solar array",
        solar_ops.register_array,
        args=(
            SITE_ID_ARG,
            arg("--name", required=True),
            arg("--mounting", required=True, choices=MOUNTINGS),
            arg("--capacity-kw", int, required=True),
            arg("--panel-count", int, required=True),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "solar-array",
        "set-status",
        "activate or degrade an array",
        solar_ops.set_array_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("active", "degraded", "decommissioned")),),
    ),
    Verb(
        "solar-array",
        "record-reading",
        "record a day's generation",
        solar_ops.record_reading,
        with_id=True,
        args=(
            arg("--reading-on", date_arg, required=True),
            arg("--generated-mwh", int, required=True),
            arg("--exported-mwh", int, required=True),
        ),
    ),
    Verb(
        "generation-reading",
        "correct",
        "correct a reading",
        solar_ops.correct_reading,
        with_id=True,
        args=(
            arg("--generated-mwh", int, required=True),
            arg("--exported-mwh", int, required=True),
        ),
    ),
    Verb(
        "solar-array",
        "draft-settlement",
        "price a period's exported energy",
        solar_ops.draft_settlement,
        with_id=True,
        args=(
            arg("--period-start", date_arg, required=True),
            arg("--period-end", date_arg, required=True),
            arg("--rate-cents-per-kwh", int, required=True),
        ),
    ),
    Verb(
        "export-settlement", "issue", "issue a settlement", solar_ops.issue_settlement, with_id=True
    ),
    Verb(
        "export-settlement",
        "pay",
        "mark a settlement paid",
        solar_ops.pay_settlement,
        with_id=True,
        args=(arg("--paid-on", date_arg, required=True),),
    ),
    Verb(
        "export-settlement",
        "dispute",
        "dispute a settlement",
        solar_ops.dispute_settlement,
        with_id=True,
    ),
    Verb(
        "solar-array",
        "summary",
        "lifetime generation and export",
        solar_ops.array_summary,
        with_id=True,
        actor=False,
    ),
    period_verb(
        "generation-reading",
        "report",
        "generation and settlements in a period",
        solar_ops.solar_report,
    ),
)
