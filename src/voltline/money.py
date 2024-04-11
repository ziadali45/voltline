"""Exact money and energy arithmetic.

Money is integer cents, energy is integer milli-watt-hours (mWh), power
is integer milli-kilowatts where fractional kilowatts matter, and
percentages are basis points. Every division rounds half-up on the exact
integer ratio, so pricing is reproducible to the cent and never passes
through a float. Callers pass already-parsed integers; fractional cents
never enter the system because every amount flag is integer cents.
"""

from __future__ import annotations

from voltline.errors import ValidationError

MWH_PER_KWH = 1_000_000
BPS_DENOMINATOR = 10_000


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


def average_milli_or_zero(total: int, count: int) -> int:
    """Average milli for seeded report rows: an empty slice averages 0.

    Band/weekday/hour rows are seeded at zero so every label appears;
    their derived average is defined as 0 rather than refused, the
    same convention permille_of uses for shares. A negative count is
    still a programming error and refuses loudly via average_milli.
    """
    if count == 0:
        return 0
    return average_milli(total, count)


def average_or_zero(total: int, count: int) -> int:
    """Exact rounded average for seeded report rows; empty slice is 0.

    The unscaled sibling of average_milli_or_zero, for per-vehicle /
    per-connector figures reported in whole units. Negative counts
    refuse loudly, as in average_milli.
    """
    if count < 0:
        raise ValidationError("cannot average over a negative count",
                              code="empty_average")
    return round_ratio(total, count) if count else 0
