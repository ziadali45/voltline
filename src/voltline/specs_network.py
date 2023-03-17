"""Network asset specs: sites, charge points and connectors."""

from __future__ import annotations

from voltline.spec import Entity, Field, day, enum, integer, ref, stamp, text

SITE_STATUSES = ("planned", "active", "maintenance", "decommissioned")
CHARGE_POINT_STATUSES = ("online", "offline", "faulted", "maintenance", "decommissioned")
CONNECTOR_STATUSES = ("available", "charging", "reserved", "faulted", "offline")
CONNECTOR_STANDARDS = ("ccs", "chademo", "type2", "type1", "nacs", "gbt")

SITE = Entity(
    name="site",
    table="sites",
    description="A physical charging location with a grid connection.",
    fields=(
        text("name", required=True, max_length=160),
        text("code", required=True, unique=True, max_length=32),
        text("address", max_length=300),
        text("city", max_length=120, indexed=True),
        text("country_code", max_length=2),
        text("timezone", default="UTC", max_length=64),
        enum("status", SITE_STATUSES, default="planned", indexed=True),
        Field("grid_capacity_kw", "kw", required=True, minimum=1, maximum=100_000),
        text("contact_email", max_length=254),
        text("notes", max_length=1000),
    ),
)

CHARGE_POINT = Entity(
    name="charge_point",
    table="charge_points",
    description="A charging station installed at a site.",
    fields=(
        ref("site_id", "site", required=True),
        text("serial", required=True, unique=True, max_length=64),
        text("vendor", max_length=120),
        text("model", max_length=120),
        text("firmware_version", max_length=64),
        enum("status", CHARGE_POINT_STATUSES, default="offline", indexed=True),
        Field("max_power_kw", "kw", required=True, minimum=1, maximum=2000),
        day("installed_on"),
        stamp("last_heartbeat_at"),
    ),
)

CONNECTOR = Entity(
    name="connector",
    table="connectors",
    description="One plug on a charge point; the unit drivers reserve and use.",
    fields=(
        ref("charge_point_id", "charge_point", required=True),
        text("label", required=True, max_length=16),
        enum("standard", CONNECTOR_STANDARDS, required=True, indexed=True),
        Field("max_power_kw", "kw", required=True, minimum=1, maximum=2000),
        enum("status", CONNECTOR_STATUSES, default="available", indexed=True),
        integer("cable_length_m", minimum=1, maximum=30),
    ),
    unique_together=(("charge_point_id", "label"),),
)

NETWORK_ENTITIES = (SITE, CHARGE_POINT, CONNECTOR)
