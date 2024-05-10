"""Energy specs: storage units, dispatches and renewable certificates.

Batteries shave the peaks load events cap, and certificates prove
the energy sold as renewable; both need records the session ledger
can be checked against.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, mwh, ref_to, stamp, status, text

STORAGE_CHEMISTRIES = ("lfp", "nmc", "lead_acid", "flow")
STORAGE_STATUSES = ("commissioning", "online", "offline", "decommissioned")
DISPATCH_DIRECTIONS = ("charge", "discharge")
DISPATCH_REASONS = ("peak_shaving", "arbitrage", "backup", "grid_support")
DISPATCH_STATUSES = ("scheduled", "running", "completed", "cancelled", "failed")
CERTIFICATE_SOURCES = ("solar", "wind", "hydro", "geothermal")
CERTIFICATE_STATUSES = ("issued", "retired", "transferred", "expired")

STORAGE_UNIT = entity("storage_unit", "storage_units",
    "A battery installed at a site, dispatched against grid peaks.",
    ref_to("site"), text("name", required=True, max_length=120),
    enum("chemistry", STORAGE_CHEMISTRIES, required=True, indexed=True),
    integer("capacity_kwh", required=True, minimum=1, maximum=100_000),
    integer("max_discharge_kw", required=True, minimum=1, maximum=100_000),
    status(STORAGE_STATUSES, "commissioning"),
    integer("state_of_charge_pct", default=50, minimum=0, maximum=100,
            protected=True),
    day("installed_on"), text("serial", unique=True, max_length=64),
    domain_writes_only=True)

STORAGE_DISPATCH = entity("storage_dispatch", "storage_dispatches",
    "One planned charge or discharge window for a storage unit.",
    ref_to("storage_unit"),
    enum("direction", DISPATCH_DIRECTIONS, required=True, indexed=True),
    enum("reason", DISPATCH_REASONS, required=True),
    stamp("starts_at", required=True, indexed=True),
    stamp("ends_at", required=True), status(DISPATCH_STATUSES, "scheduled"),
    mwh("planned_energy_mwh", required=True, minimum=1),
    mwh("delivered_energy_mwh", default=0, minimum=0, protected=True),
    cents("revenue_cents", default=0, minimum=0, protected=True),
    domain_writes_only=True)

RENEWABLE_CERTIFICATE = entity("renewable_certificate",
    "renewable_certificates",
    "A renewable energy certificate held against a site's sales.",
    ref_to("site"),
    enum("source", CERTIFICATE_SOURCES, required=True, indexed=True),
    text("serial", required=True, unique=True, max_length=64),
    text("registry", max_length=80),
    day("period_start", required=True), day("period_end", required=True),
    mwh("energy_mwh", required=True, minimum=1),
    status(CERTIFICATE_STATUSES, "issued"),
    day("retired_on", protected=True), text("transferred_to", max_length=160),
    domain_writes_only=True)

ENERGY_ENTITIES = (STORAGE_UNIT, STORAGE_DISPATCH, RENEWABLE_CERTIFICATE)
