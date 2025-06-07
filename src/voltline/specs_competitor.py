"""Competitor specs: rivals, price observations and market surveys.

Pricing decisions need evidence of the market. Observations
record rival prices at a place and date, and surveys summarise
a sweep of observations into a market position.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

COMPETITOR_STATUSES = ("tracked", "ignored")
OBSERVATION_SOURCES = ("site_visit", "app", "website", "customer_report")
SURVEY_STATUSES = ("open", "closed")

COMPETITOR = entity(
    "competitor", "competitors",
    "A rival charging network being tracked.",
    status(COMPETITOR_STATUSES, "tracked"),
    text("name", required=True, max_length=160, unique=True),
    text("region", required=True, max_length=120, indexed=True),
    integer("site_count", default=0, minimum=0))

PRICE_OBSERVATION = entity(
    "price_observation", "price_observations",
    "One observed rival price for a connector class.",
    ref_to("competitor"), status(("recorded", "void"), "recorded"),
    enum("source", OBSERVATION_SOURCES, required=True, indexed=True),
    text("connector_class", required=True, max_length=60),
    cents("price_cents_per_kwh", required=True, minimum=0),
    cents("session_fee_cents", default=0, minimum=0),
    day("observed_on", required=True, indexed=True),
    text("location", max_length=200))

MARKET_SURVEY = entity(
    "market_survey", "market_surveys",
    "A dated sweep of competitor prices in a region.",
    status(SURVEY_STATUSES, "open"),
    text("region", required=True, max_length=120, indexed=True),
    day("starts_on", required=True), day("ends_on", required=True,
                                         indexed=True),
    text("owner", required=True, max_length=120))

COMPETITOR_ENTITIES = (COMPETITOR, PRICE_OBSERVATION, MARKET_SURVEY)
