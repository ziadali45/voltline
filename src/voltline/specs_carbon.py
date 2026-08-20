"""Carbon specs: emission factors and offset retirements.

Charging emissions depend on where and when the energy was drawn,
so factors are dated rows per country and accounting source.
Offsets are bought into a project balance and retired against a
named period and beneficiary; a retirement can be reversed, but
the reversal is recorded rather than the row disappearing.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

FACTOR_SOURCES = ("grid_average", "marginal", "supplier_specific", "residual_mix")
FACTOR_STATUSES = ("active", "ended")
PROJECT_TYPES = (
    "reforestation",
    "renewable_energy",
    "methane_capture",
    "direct_air_capture",
    "clean_cookstoves",
)
PROJECT_STATUSES = ("proposed", "verified", "suspended", "closed")
RETIREMENT_STATUSES = ("recorded", "reversed")

EMISSION_FACTOR = entity(
    "emission_factor",
    "emission_factors",
    "Grams of CO2e per kWh for a country, source and dated window.",
    text("country_code", required=True, max_length=2, indexed=True),
    enum("source", FACTOR_SOURCES, required=True, indexed=True),
    status(FACTOR_STATUSES, "active"),
    integer("grams_co2e_per_kwh", required=True, minimum=0, maximum=5000),
    day("starts_on", required=True, indexed=True),
    day("ends_on", indexed=True),
    text("reference", max_length=200),
)

OFFSET_PROJECT = entity(
    "offset_project",
    "offset_projects",
    "A verified offset project holding purchased kilograms of CO2e.",
    text("name", required=True, max_length=200),
    text("registry", required=True, max_length=120),
    enum("project_type", PROJECT_TYPES, required=True, indexed=True),
    text("country_code", required=True, max_length=2),
    integer("vintage_year", required=True, minimum=2000, maximum=2100),
    status(PROJECT_STATUSES, "proposed"),
    cents("price_cents_per_tonne", default=0, minimum=0),
    integer("purchased_kg", default=0, minimum=0, protected=True),
    integer("retired_kg", default=0, minimum=0, protected=True),
    text("verification_ref", max_length=200, protected=True),
)

OFFSET_RETIREMENT = entity(
    "offset_retirement",
    "offset_retirements",
    "Kilograms retired from a project against a period.",
    ref_to("offset_project"),
    status(RETIREMENT_STATUSES, "recorded"),
    day("period_start", required=True, indexed=True),
    day("period_end", required=True),
    integer("kg_co2e", required=True, minimum=1),
    day("retired_on", required=True),
    text("beneficiary", required=True, max_length=200),
    text("certificate_ref", max_length=200),
    text("reversal_reason", max_length=500, protected=True),
)

CARBON_ENTITIES = (EMISSION_FACTOR, OFFSET_PROJECT, OFFSET_RETIREMENT)
