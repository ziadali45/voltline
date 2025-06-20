"""Weather specs: alerts, contingency plans and site closures.

Severe weather closes sites and derates chargers. Alerts record
the forecast, plans state the response, and closures log the
actual shutdown with its reason.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

ALERT_STATUSES = ("active", "expired", "cancelled")
ALERT_KINDS = ("heat", "storm", "flood", "snow", "high_wind", "fog")
SEVERITIES = ("watch", "warning", "emergency")
CLOSURE_STATUSES = ("closed", "reopened")

WEATHER_ALERT = entity(
    "weather_alert", "weather_alerts",
    "A severe-weather alert for a region.",
    status(ALERT_STATUSES, "active"),
    enum("kind", ALERT_KINDS, required=True, indexed=True),
    enum("severity", SEVERITIES, required=True, indexed=True),
    text("region", required=True, max_length=120, indexed=True),
    day("starts_on", required=True), day("ends_on", required=True,
                                         indexed=True),
    text("guidance", max_length=500))

CONTINGENCY_PLAN = entity(
    "contingency_plan", "contingency_plans",
    "A site's response plan for an alert kind.",
    ref_to("site"), status(("draft", "approved", "retired"), "draft"),
    enum("kind", ALERT_KINDS, required=True, indexed=True),
    text("actions", required=True, max_length=1000),
    integer("derate_percent", default=0, minimum=0, maximum=100),
    day("reviewed_on", required=True))

SITE_CLOSURE = entity(
    "site_closure", "site_closures",
    "A weather closure of a site with its reopening.",
    ref_to("site"), ref_to("weather_alert", required=False),
    status(CLOSURE_STATUSES, "closed"),
    text("reason", required=True, max_length=500),
    day("closed_on", required=True, indexed=True),
    day("reopened_on", protected=True))

WEATHER_ENTITIES = (WEATHER_ALERT, CONTINGENCY_PLAN, SITE_CLOSURE)
