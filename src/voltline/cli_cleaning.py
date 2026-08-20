"""Cleaning CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import cleaning_ops
from voltline.specs_cleaning import FREQUENCIES

CLEANING_VERBS: tuple[Verb, ...] = (
    Verb(
        "cleaning-contract",
        "start",
        "start a cleaning contract",
        cleaning_ops.start_contract,
        args=(
            SITE_ID_ARG,
            arg("--provider", required=True),
            arg("--frequency", required=True, choices=FREQUENCIES),
            arg("--monthly-cents", int, required=True),
            arg("--starts-on", date_arg, required=True),
            arg("--ends-on", date_arg, required=True),
        ),
    ),
    Verb(
        "cleaning-visit",
        "log",
        "log a cleaning visit",
        cleaning_ops.log_visit,
        with_id=True,
        args=(
            arg("--visit-on", date_arg, required=True),
            arg("--quality-score", int, required=True),
        ),
    ),
    period_verb(
        "cleaning-visit", "report", "cleaning visits in a period", cleaning_ops.cleaning_report
    ),
    period_verb(
        "cleaning-visit", "trend", "cleaning trend vs previous period", cleaning_ops.cleaning_trend
    ),
)
