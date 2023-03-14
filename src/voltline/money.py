"""Exact money and energy arithmetic.

Money is integer cents, energy is integer milli-watt-hours (mWh), power
is integer milli-kilowatts where fractional kilowatts matter, and
percentages are basis points. Every division rounds half-up on the exact
integer ratio, so pricing is reproducible to the cent and never passes
through a float. ``Decimal`` is used only at the parsing boundary, where
fractional cents are refused rather than rounded silently.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from voltline.errors import ValidationError

MWH_PER_KWH = 1_000_000
BPS_DENOMINATOR = 10_000


def parse_cents(text: str, *, field: str = "amount") -> int:
    """Parse a decimal amount into integer cents, refusing fractions of a cent."""
    stripped = text.strip()
    if not stripped:
        raise ValidationError(f"{field} must not be blank", code="blank_value")
    try:
        value = Decimal(stripped)
    except InvalidOperation:
        raise ValidationError(f"{field} is not a number: {text!r}", code="bad_number") from None
    if not value.is_finite():
        raise ValidationError(f"{field} must be finite", code="bad_number")
    cents = value * 100
    if cents != cents.to_integral_value():
        raise ValidationError(
            f"{field} has a fraction of a cent: {text!r}", code="fractional_cents"
        )
    return int(cents)


def format_cents(cents: int) -> str:
    """Render integer cents as a signed decimal string, e.g. ``-12.05``."""
    sign = "-" if cents < 0 else ""
    whole, fraction = divmod(abs(cents), 100)
    return f"{sign}{whole}.{fraction:02d}"


def parse_kwh_to_mwh(text: str, *, field: str = "energy") -> int:
    """Parse kilowatt-hours (up to 6 decimal places) into integer mWh."""
    stripped = text.strip()
    try:
        value = Decimal(stripped)
    except InvalidOperation:
        raise ValidationError(f"{field} is not a number: {text!r}", code="bad_number") from None
    if not value.is_finite():
        raise ValidationError(f"{field} must be finite", code="bad_number")
    mwh = value * MWH_PER_KWH
    if mwh != mwh.to_integral_value():
        raise ValidationError(
            f"{field} is finer than one milli-watt-hour: {text!r}", code="energy_precision"
        )
    return int(mwh)


def format_mwh(mwh: int) -> str:
    """Render mWh as kWh with exactly three decimals, rounding half-up."""
    sign = "-" if mwh < 0 else ""
    milli_kwh = divmod(abs(mwh) + 500, 1000)[0]
    whole, fraction = divmod(milli_kwh, 1000)
    return f"{sign}{whole}.{fraction:03d} kWh"


def round_ratio(numerator: int, denominator: int) -> int:
    """Round ``numerator / denominator`` half-up (away from zero on ties).

    The denominator must be positive; callers validate domain inputs so a
    zero denominator here is a programming error, not user input.
    """
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    if numerator >= 0:
        return (2 * numerator + denominator) // (2 * denominator)
    return -round_ratio(-numerator, denominator)


def energy_charge_cents(energy_mwh: int, rate_cents_per_kwh: int) -> int:
    """Charge for energy at a per-kWh rate, exact to the cent."""
    if energy_mwh < 0:
        raise ValidationError("energy must not be negative", code="negative_energy")
    if rate_cents_per_kwh < 0:
        raise ValidationError("rate must not be negative", code="negative_rate")
    return round_ratio(energy_mwh * rate_cents_per_kwh, MWH_PER_KWH)


def bps_of(amount_cents: int, bps: int) -> int:
    """Basis-point share of an amount (tax, commission), exact rounding."""
    if not 0 <= bps <= BPS_DENOMINATOR:
        raise ValidationError(f"basis points out of range: {bps}", code="bps_range")
    return round_ratio(amount_cents * bps, BPS_DENOMINATOR)


def split_evenly(total: int, parts: int) -> list[int]:
    """Split an integer total into ``parts`` shares differing by at most one.

    The remainder goes to the earliest shares, so the result is
    deterministic and sums exactly to ``total`` (curtailment plans rely
    on this: caps must add back up to the site limit).
    """
    if parts <= 0:
        raise ValidationError("parts must be positive", code="bad_parts")
    base, remainder = divmod(total, parts)
    return [base + 1 if index < remainder else base for index in range(parts)]


def average_milli(total: int, count: int) -> int:
    """Exact average scaled by 1000; refuses a zero count loudly."""
    if count <= 0:
        raise ValidationError("cannot average over zero items", code="empty_average")
    return round_ratio(total * 1000, count)
