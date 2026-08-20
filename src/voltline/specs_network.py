"""Network asset specs: sites, charge points and connectors."""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, kw, ref_to, stamp, status, text

SITE_STATUSES = ("planned", "active", "maintenance", "decommissioned")
CHARGE_POINT_STATUSES = ("online", "offline", "faulted", "maintenance", "decommissioned")
CONNECTOR_STATUSES = ("available", "charging", "reserved", "faulted", "offline")
CONNECTOR_STANDARDS = ("ccs", "chademo", "type2", "type1", "nacs", "gbt")

SITE = entity(
    "site",
    "sites",
    "A physical charging location with a grid connection.",
    text("name", required=True, max_length=160),
    text("code", required=True, unique=True, max_length=32),
    text("address", max_length=300),
    text("city", max_length=120, indexed=True),
    text("country_code", max_length=2),
    text("timezone", default="UTC", max_length=64),
    status(SITE_STATUSES, "planned"),
    kw("grid_capacity_kw", required=True, minimum=1, maximum=100_000),
    text("contact_email", max_length=254),
    text("notes", max_length=1000),
    domain_writes_only=False,
)

CHARGE_POINT = entity(
    "charge_point",
    "charge_points",
    "A charging station installed at a site.",
    ref_to("site"),
    text("serial", required=True, unique=True, max_length=64),
    text("vendor", max_length=120),
    text("model", max_length=120),
    text("firmware_version", max_length=64),
    status(CHARGE_POINT_STATUSES, "offline"),
    kw("max_power_kw", required=True, minimum=1, maximum=2000),
    day("installed_on"),
    stamp("last_heartbeat_at"),
    domain_writes_only=False,
)

CONNECTOR = entity(
    "connector",
    "connectors",
    "One plug on a charge point; the unit drivers reserve and use.",
    ref_to("charge_point"),
    text("label", required=True, max_length=16),
    enum("standard", CONNECTOR_STANDARDS, required=True, indexed=True),
    kw("max_power_kw", required=True, minimum=1, maximum=2000),
    status(CONNECTOR_STATUSES, "available"),
    integer("cable_length_m", minimum=1, maximum=30),
    unique_together=(("charge_point_id", "label"),),
    domain_writes_only=False,
)

NETWORK_ENTITIES = (SITE, CHARGE_POINT, CONNECTOR)
