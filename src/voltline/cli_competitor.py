"""Competitor CLI verbs: rivals, observations, market position."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import competitor_ops
from voltline.specs_competitor import OBSERVATION_SOURCES

COMPETITOR_VERBS: tuple[Verb, ...] = (
    Verb(
        "competitor",
        "track",
        "track a rival network",
        competitor_ops.track_competitor,
        args=(
            arg("--name", required=True),
            arg("--region", required=True),
            arg("--site-count", int, default=0),
        ),
    ),
    Verb(
        "competitor",
        "ignore",
        "stop tracking a rival",
        competitor_ops.ignore_competitor,
        with_id=True,
    ),
    Verb(
        "competitor",
        "observe-price",
        "record an observed price",
        competitor_ops.observe_price,
        with_id=True,
        args=(
            arg("--source", required=True, choices=OBSERVATION_SOURCES),
            arg("--connector-class", required=True),
            arg("--price-cents-per-kwh", int, required=True),
            arg("--observed-on", date_arg, required=True),
            arg("--session-fee-cents", int, default=0),
            arg("--location"),
        ),
    ),
    Verb(
        "price-observation",
        "void",
        "void an observation",
        competitor_ops.void_observation,
        with_id=True,
    ),
    Verb(
        "market-survey",
        "open-survey",
        "open a market survey",
        competitor_ops.open_survey,
        args=(
            arg("--region", required=True),
            arg("--starts-on", date_arg, required=True),
            arg("--ends-on", date_arg, required=True),
            arg("--owner", required=True),
        ),
    ),
    Verb(
        "market-survey", "close", "close a market survey", competitor_ops.close_survey, with_id=True
    ),
    Verb(
        "competitor",
        "market-position",
        "rival spread against a reference price",
        competitor_ops.market_position,
        actor=False,
        args=(
            arg("--region", required=True),
            arg("--reference-cents-per-kwh", int, required=True),
            arg("--since", date_arg, required=True),
        ),
    ),
    period_verb(
        "price-observation",
        "report",
        "observations by source and region",
        competitor_ops.competitor_report,
    ),
    period_verb(
        "price-observation",
        "trend",
        "competitor trend vs previous period",
        competitor_ops.competitor_trend,
    ),
)
