"""Pricing experiment CLI verbs: draft, assign, results, conclude."""

from __future__ import annotations

from voltline.cli_common import CUSTOMER_ID_ARG, STARTS_ON_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import experiment_ops
from voltline.specs_experiment import EXPERIMENT_DECISIONS

EXPERIMENT_VERBS: tuple[Verb, ...] = (
    Verb(
        "pricing-experiment",
        "draft",
        "draft a price test with its hypothesis stated up front",
        experiment_ops.draft_experiment,
        args=(
            arg("--name", required=True),
            arg("--hypothesis", required=True),
            arg("--treatment-discount-bps", int, required=True),
            arg("--allocation-permille", int, required=True),
            STARTS_ON_ARG,
            arg("--ends-on", date_arg, required=True),
            arg("--tariff-id", int),
        ),
    ),
    Verb(
        "pricing-experiment",
        "start",
        "start a drafted experiment",
        experiment_ops.start_experiment,
        with_id=True,
        args=(arg("--today", date_arg, required=True),),
    ),
    Verb(
        "pricing-experiment",
        "pause",
        "pause new assignment",
        experiment_ops.pause_experiment,
        with_id=True,
    ),
    Verb(
        "pricing-experiment",
        "resume",
        "resume a paused experiment",
        experiment_ops.resume_experiment,
        with_id=True,
        args=(arg("--today", date_arg, required=True),),
    ),
    Verb(
        "pricing-experiment",
        "assign",
        "assign a customer to their deterministic variant",
        experiment_ops.assign_customer,
        with_id=True,
        args=(CUSTOMER_ID_ARG, arg("--on", date_arg, required=True)),
    ),
    Verb(
        "pricing-experiment",
        "variant",
        "the variant and discount a customer should see",
        experiment_ops.customer_variant,
        actor=False,
        with_id=True,
        args=(arg("--customer-id", int, required=True, positional=True),),
    ),
    Verb(
        "pricing-experiment",
        "results",
        "variant outcomes, lift and sample warnings",
        experiment_ops.experiment_results,
        actor=False,
        with_id=True,
    ),
    Verb(
        "pricing-experiment",
        "conclude",
        "conclude with a decision and the results behind it",
        experiment_ops.conclude_experiment,
        with_id=True,
        args=(
            arg("--decision", required=True, choices=EXPERIMENT_DECISIONS),
            arg("--summary", required=True),
            arg("--on", date_arg, required=True),
        ),
    ),
    period_verb(
        "pricing-experiment",
        "report",
        "experiments starting in a period, by status and decision",
        experiment_ops.experiment_report,
    ),
    period_verb(
        "pricing-experiment",
        "trend",
        "experiment trend vs previous period",
        experiment_ops.experiment_trend,
    ),
)
