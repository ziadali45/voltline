"""Charging specs: sessions, meter readings and reservations."""

from __future__ import annotations

from voltline.spec import Entity, Field, cents, enum, integer, ref, stamp, text

SESSION_STATUSES = ("active", "completed", "cancelled", "faulted")
RESERVATION_STATUSES = ("booked", "checked_in", "completed", "cancelled", "no_show", "expired")

SESSION = Entity(
    name="session",
    table="sessions",
    description="One charging session on a connector, priced at stop time.",
    domain_writes_only=True,
    fields=(
        ref("connector_id", "connector", required=True),
        ref("customer_id", "customer"),
        ref("vehicle_id", "vehicle"),
        ref("tariff_id", "tariff", required=True),
        ref("roaming_partner_id", "roaming_partner"),
        ref("reservation_id", "reservation"),
        ref("invoice_id", "invoice"),
        enum("status", SESSION_STATUSES, default="active", indexed=True),
        stamp("started_at", required=True, indexed=True),
        stamp("ended_at"),
        Field("start_meter_mwh", "mwh", required=True, minimum=0, protected=True),
        Field("end_meter_mwh", "mwh", minimum=0, protected=True),
        Field("energy_mwh", "mwh", default=0, minimum=0, protected=True),
        cents("amount_cents", default=0, minimum=0, protected=True),
        cents("tax_cents", default=0, minimum=0, protected=True),
        integer("idle_minutes", default=0, minimum=0, protected=True),
        text("external_id", unique=True, max_length=128),
    ),
)

METER_READING = Entity(
    name="meter_reading",
    table="meter_readings",
    description="A timestamped meter sample during a session.",
    domain_writes_only=True,
    fields=(
        ref("session_id", "session", required=True),
        stamp("recorded_at", required=True, indexed=True),
        Field("meter_mwh", "mwh", required=True, minimum=0),
        integer("power_kw_milli", minimum=0, maximum=2_000_000),
    ),
)

RESERVATION = Entity(
    name="reservation",
    table="reservations",
    description="A booked connector window for a customer.",
    domain_writes_only=True,
    fields=(
        ref("connector_id", "connector", required=True),
        ref("customer_id", "customer", required=True),
        stamp("starts_at", required=True, indexed=True),
        stamp("ends_at", required=True),
        enum("status", RESERVATION_STATUSES, default="booked", indexed=True),
        cents("hold_fee_cents", default=0, minimum=0),
        ref("session_id", "session"),
    ),
)

CHARGING_ENTITIES = (SESSION, METER_READING, RESERVATION)
