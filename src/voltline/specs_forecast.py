"""Forecast specs: demand forecasts, scenarios and accuracy reviews.

Planning forecasts session demand per site and month under
scenarios; actuals are compared so error is measured, not
assumed.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

FORECAST_STATUSES = ("draft", "published", "superseded")
SCENARIOS = ("base", "high", "low")

DEMAND_FORECAST = entity(
    "demand_forecast",
    "demand_forecasts",
    "A monthly demand forecast for a site.",
    ref_to("site"),
    status(FORECAST_STATUSES, "draft"),
    enum("scenario", SCENARIOS, required=True, indexed=True),
    day("month", required=True, indexed=True),
    integer("forecast_sessions", required=True, minimum=0),
    integer("forecast_kwh", required=True, minimum=0),
    integer("actual_sessions", protected=True),
    integer("actual_kwh", protected=True),
)

FORECAST_ASSUMPTION = entity(
    "forecast_assumption",
    "forecast_assumptions",
    "An assumption behind a forecast.",
    ref_to("demand_forecast"),
    text("description", required=True, max_length=500),
    integer("impact_permille", default=0, minimum=-1000, maximum=1000),
)

FORECAST_ENTITIES = (DEMAND_FORECAST, FORECAST_ASSUMPTION)
