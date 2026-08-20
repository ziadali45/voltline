"""Asbestos CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import asbestos_ops
from voltline.specs_asbestos import RISK_RATINGS, SURVEY_KINDS

ASBESTOS_VERBS: tuple[Verb, ...] = (
    Verb(
        "asbestos-entry",
        "register",
        "register a material",
        asbestos_ops.register_entry,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--material", required=True),
            arg("--risk", required=True, choices=RISK_RATINGS),
            arg("--identified-on", date_arg, required=True),
        ),
    ),
    Verb(
        "asbestos-entry", "remove", "mark material removed", asbestos_ops.remove_entry, with_id=True
    ),
    Verb(
        "asbestos-survey",
        "record",
        "record a survey",
        asbestos_ops.record_survey,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=SURVEY_KINDS),
            arg("--surveyor", required=True),
            arg("--surveyed-on", date_arg, required=True),
            arg("--samples", int, required=True),
        ),
    ),
    period_verb(
        "asbestos-entry", "report", "asbestos register in a period", asbestos_ops.asbestos_report
    ),
    period_verb(
        "asbestos-entry", "trend", "asbestos trend vs previous period", asbestos_ops.asbestos_trend
    ),
)
