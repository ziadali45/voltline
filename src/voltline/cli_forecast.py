"""Forecast CLI verbs: drafting, publishing and accuracy."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import forecast_ops
from voltline.specs_forecast import SCENARIOS

FORECAST_VERBS: tuple[Verb, ...] = (
    Verb(
        "demand-forecast",
        "draft",
        "draft a forecast",
        forecast_ops.draft_forecast,
        args=(
            SITE_ID_ARG,
            arg("--scenario", required=True, choices=SCENARIOS),
            arg("--month", date_arg, required=True),
            arg("--forecast-sessions", int, required=True),
            arg("--forecast-kwh", int, required=True),
        ),
    ),
    Verb(
        "demand-forecast",
        "publish",
        "publish a forecast",
        forecast_ops.publish_forecast,
        with_id=True,
    ),
    Verb(
        "demand-forecast",
        "record-actuals",
        "record actuals",
        forecast_ops.record_actuals,
        with_id=True,
        args=(
            arg("--actual-sessions", int, required=True),
            arg("--actual-kwh", int, required=True),
        ),
    ),
    Verb(
        "demand-forecast",
        "assume",
        "record an assumption",
        forecast_ops.add_assumption,
        with_id=True,
        args=(arg("--description", required=True), arg("--impact-permille", int, default=0)),
    ),
    Verb("demand-forecast", "error", "forecast error", forecast_ops.forecast_error, with_id=True),
    period_verb(
        "demand-forecast", "report", "forecast accuracy in a period", forecast_ops.forecast_report
    ),
    period_verb(
        "demand-forecast", "trend", "forecast trend vs previous period", forecast_ops.forecast_trend
    ),
)
