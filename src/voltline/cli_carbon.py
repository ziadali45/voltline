"""Carbon CLI verbs: factors, emissions, offset projects."""

from __future__ import annotations

from voltline.cli_common import STARTS_ON_ARG, Verb, arg, date_arg, period_verb, reason_verb
from voltline.domain import carbon_ops
from voltline.specs_carbon import FACTOR_SOURCES, PROJECT_TYPES

CARBON_VERBS: tuple[Verb, ...] = (
    Verb(
        "emission-factor",
        "register",
        "register a dated emission factor",
        carbon_ops.register_factor,
        args=(
            arg("--country-code", required=True),
            arg("--source", required=True, choices=FACTOR_SOURCES),
            arg("--grams-co2e-per-kwh", int, required=True),
            STARTS_ON_ARG,
            arg("--ends-on", date_arg),
            arg("--reference"),
        ),
    ),
    Verb(
        "emission-factor",
        "end",
        "end a factor window",
        carbon_ops.end_factor,
        with_id=True,
        args=(arg("--ends-on", date_arg, required=True),),
    ),
    Verb(
        "emission-factor",
        "for",
        "factor in force on a date",
        carbon_ops.factor_for,
        actor=False,
        args=(
            arg("--country-code", required=True),
            arg("--source", required=True, choices=FACTOR_SOURCES),
            arg("--on", date_arg, required=True),
        ),
    ),
    Verb(
        "session",
        "emissions",
        "emissions of one completed session",
        carbon_ops.session_emissions,
        with_id=True,
        actor=False,
        args=(arg("--source", default="grid_average", choices=FACTOR_SOURCES),),
    ),
    Verb(
        "emission-factor",
        "period-emissions",
        "emissions of sessions in a country and period",
        carbon_ops.period_emissions,
        actor=False,
        args=(
            arg("--country-code", required=True),
            arg("--source", required=True, choices=FACTOR_SOURCES),
            arg("--start", date_arg, required=True),
            arg("--end", date_arg, required=True),
        ),
    ),
    Verb(
        "offset-project",
        "register",
        "register an offset project",
        carbon_ops.register_project,
        args=(
            arg("--name", required=True),
            arg("--registry", required=True),
            arg("--project-type", required=True, choices=PROJECT_TYPES),
            arg("--country-code", required=True),
            arg("--vintage-year", int, required=True),
            arg("--price-cents-per-tonne", int, default=0),
        ),
    ),
    Verb(
        "offset-project",
        "verify",
        "verify a proposed offset project",
        carbon_ops.verify_project,
        with_id=True,
        args=(arg("--verification-ref", required=True),),
    ),
    Verb(
        "offset-project",
        "set-status",
        "suspend, reinstate or close a project",
        carbon_ops.set_project_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("verified", "suspended", "closed")),),
    ),
    Verb(
        "offset-project",
        "purchase",
        "add purchased kilograms",
        carbon_ops.purchase_offsets,
        with_id=True,
        args=(arg("--kg-co2e", int, required=True),),
    ),
    Verb(
        "offset-project",
        "retire",
        "retire kilograms for a period",
        carbon_ops.retire_offsets,
        with_id=True,
        args=(
            arg("--period-start", date_arg, required=True),
            arg("--period-end", date_arg, required=True),
            arg("--kg-co2e", int, required=True),
            arg("--retired-on", date_arg, required=True),
            arg("--beneficiary", required=True),
            arg("--certificate-ref"),
        ),
    ),
    reason_verb(
        "offset-retirement",
        "reverse",
        "reverse a retirement with grounds",
        carbon_ops.reverse_retirement,
    ),
    Verb(
        "offset-project",
        "summary",
        "project balance and spend",
        carbon_ops.project_summary,
        with_id=True,
        actor=False,
    ),
    period_verb(
        "offset-retirement",
        "report",
        "retirements and project balances in range",
        carbon_ops.carbon_report,
    ),
    period_verb(
        "offset-retirement", "trend", "carbon trend vs previous period", carbon_ops.carbon_trend
    ),
)
