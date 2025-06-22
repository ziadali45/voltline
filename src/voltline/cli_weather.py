"""Weather CLI verbs: alerts, plans and closures."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    sweep_verb,
)
from voltline.domain import weather_ops

WEATHER_VERBS: tuple[Verb, ...] = (
    Verb("weather-alert", "issue", "issue a weather alert",
         weather_ops.issue_alert, args=(
             arg("--kind", required=True,
                 choices=("heat", "storm", "flood", "snow",
                          "high_wind", "fog")),
             arg("--severity", required=True,
                 choices=("watch", "warning", "emergency")),
             arg("--region", required=True),
             arg("--starts-on", date_arg, required=True),
             arg("--ends-on", date_arg, required=True),
             arg("--guidance"))),
    sweep_verb("weather-alert", "sweep-expired",
               "expire alerts past their end",
               weather_ops.sweep_alerts),
    Verb("contingency-plan", "approve-plan", "record a plan",
         weather_ops.approve_plan, args=(
             SITE_ID_ARG,
             arg("--kind", required=True,
                 choices=("heat", "storm", "flood", "snow",
                          "high_wind", "fog")),
             arg("--actions", required=True),
             arg("--reviewed-on", date_arg, required=True),
             arg("--derate-percent", int, default=0))),
    Verb("site-closure", "close-site", "close a site",
         weather_ops.close_site, args=(
             SITE_ID_ARG, arg("--reason", required=True),
             arg("--closed-on", date_arg, required=True),
             arg("--weather-alert-id", int))),
    Verb("site-closure", "reopen", "reopen a site",
         weather_ops.reopen_site, with_id=True, args=(
             arg("--reopened-on", date_arg, required=True),)),
    period_verb("weather-alert", "report",
                "alerts and downtime in a period",
                weather_ops.weather_report),
)
