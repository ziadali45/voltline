"""Pricing specs: tariffs and time-of-use bands."""

from __future__ import annotations

from voltline.spec import cents, entity, integer, ref_to, status, text

TARIFF_STATUSES = ("draft", "active", "retired")

TARIFF = entity(
    "tariff",
    "tariffs",
    "A price plan: energy rate, session and idle fees, tax.",
    text("name", required=True, unique=True, max_length=120),
    text("currency", default="USD", max_length=3),
    status(TARIFF_STATUSES, "draft"),
    cents("energy_rate_cents_per_kwh", required=True, minimum=0),
    cents("session_fee_cents", default=0, minimum=0),
    cents("idle_fee_cents_per_min", default=0, minimum=0),
    integer("idle_grace_min", default=0, minimum=0, maximum=1440),
    cents("min_charge_cents", default=0, minimum=0),
    integer("tax_bps", default=0, minimum=0, maximum=10_000),
    domain_writes_only=False,
)

TARIFF_BAND = entity(
    "tariff_band",
    "tariff_bands",
    "A time-of-use override rate for a tariff, by minute and weekday.",
    ref_to("tariff"),
    text("label", required=True, max_length=80),
    integer("start_minute", required=True, minimum=0, maximum=1439),
    integer("end_minute", required=True, minimum=0, maximum=1439),
    # Bit 0 = Monday ... bit 6 = Sunday; 127 means every day.
    integer("days_mask", default=127, minimum=1, maximum=127),
    cents("rate_cents_per_kwh", required=True, minimum=0),
    unique_together=(("tariff_id", "label"),),
    domain_writes_only=False,
)

PRICING_ENTITIES = (TARIFF, TARIFF_BAND)
