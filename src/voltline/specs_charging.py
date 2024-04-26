"""Charging specs: sessions, meter readings and reservations."""

from __future__ import annotations

from voltline.spec import cents, entity, integer, mwh, ref_to, stamp, status, text

SESSION_STATUSES = ("active", "completed", "cancelled", "faulted")
RESERVATION_STATUSES = ("booked", "checked_in", "completed", "cancelled", "no_show", "expired")

SESSION = entity("session", "sessions", "One charging session on a connector, priced at stop time.",
    ref_to("connector"),
    ref_to("customer", required=False),
    ref_to("vehicle", required=False),
    ref_to("tariff"),
    ref_to("roaming_partner", required=False),
    ref_to("reservation", required=False),
    ref_to("invoice", required=False),
    status(SESSION_STATUSES, "active"),
    stamp("started_at", required=True, indexed=True),
    stamp("ended_at"),
    mwh("start_meter_mwh", required=True, minimum=0, protected=True),
    mwh("end_meter_mwh", minimum=0, protected=True),
    mwh("energy_mwh", default=0, minimum=0, protected=True),
    cents("amount_cents", default=0, minimum=0, protected=True),
    cents("tax_cents", default=0, minimum=0, protected=True),
    integer("idle_minutes", default=0, minimum=0, protected=True),
    text("external_id", unique=True, max_length=128), domain_writes_only=True)

METER_READING = entity("meter_reading", "meter_readings",
    "A timestamped meter sample during a session.",
    ref_to("session"),
    stamp("recorded_at", required=True, indexed=True),
    mwh("meter_mwh", required=True, minimum=0),
    integer("power_kw_milli", minimum=0, maximum=2_000_000), domain_writes_only=True)

RESERVATION = entity("reservation", "reservations", "A booked connector window for a customer.",
    ref_to("connector"),
    ref_to("customer"),
    stamp("starts_at", required=True, indexed=True),
    stamp("ends_at", required=True),
    status(RESERVATION_STATUSES, "booked"),
    cents("hold_fee_cents", default=0, minimum=0),
    ref_to("session", required=False), domain_writes_only=True)

CHARGING_ENTITIES = (SESSION, METER_READING, RESERVATION)
