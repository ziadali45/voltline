"""Session pricing: bands, idle fees, minimum charge and tax, exactly.

The price of a session is decided by the tariff and the band covering
the session's start minute (bands are not pro-rated across a boundary;
that is the documented commercial rule, chosen so a driver can be quoted
a rate before plugging in). All arithmetic is integer cents.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from voltline.domain.common import as_int, load
from voltline.errors import StateError, ValidationError
from voltline.money import bps_of, energy_charge_cents
from voltline.store import Record
from voltline.timeutil import band_contains, day_mask_bit, minute_of_day


@dataclass(frozen=True)
class PriceBreakdown:
    energy_mwh: int
    rate_cents_per_kwh: int
    band_label: str | None
    energy_cents: int
    session_fee_cents: int
    idle_cents: int
    idle_billable_minutes: int
    subtotal_cents: int
    tax_cents: int
    total_cents: int

    def as_dict(self) -> dict[str, object]:
        return {
            "energy_mwh": self.energy_mwh,
            "rate_cents_per_kwh": self.rate_cents_per_kwh,
            "band_label": self.band_label,
            "energy_cents": self.energy_cents,
            "session_fee_cents": self.session_fee_cents,
            "idle_cents": self.idle_cents,
            "idle_billable_minutes": self.idle_billable_minutes,
            "subtotal_cents": self.subtotal_cents,
            "tax_cents": self.tax_cents,
            "total_cents": self.total_cents,
        }


def tariff_bands(conn: sqlite3.Connection, tariff_id: int) -> list[Record]:
    """All bands for one tariff, loaded once for report loops."""
    band_rows = conn.execute(
        "SELECT * FROM tariff_bands WHERE tariff_id = ? ORDER BY id LIMIT 1000",
        (tariff_id,)).fetchall()
    return [dict(band_row) for band_row in band_rows]


def select_band_from(tariff: Record, bands: list[Record],
                     moment: datetime) -> tuple[int, str | None]:
    """Rate and band label from a loaded tariff and its bands.

    Overlapping bands are a configuration error surfaced loudly when
    they would both apply, rather than silently picking one. Report
    loops preload tariff and bands once and call this per session,
    so pricing a period is two queries, not two per row.
    """
    tariff_id = as_int(tariff, "id")
    minute = minute_of_day(moment)
    bit = day_mask_bit(moment)
    matches = [
        band
        for band in bands
        if as_int(band, "days_mask") & bit
        and band_contains(as_int(band, "start_minute"), as_int(band, "end_minute"), minute)
    ]
    if len(matches) > 1:
        labels = ", ".join(str(band["label"]) for band in matches)
        raise StateError(
            f"tariff {tariff_id} has overlapping bands at {moment.isoformat()}: {labels}",
            code="overlapping_bands",
        )
    if matches:
        return as_int(matches[0], "rate_cents_per_kwh"), str(matches[0]["label"])
    return as_int(tariff, "energy_rate_cents_per_kwh"), None


def select_band(
    conn: sqlite3.Connection, tariff_id: int, moment: datetime
) -> tuple[int, str | None]:
    """Rate and band label for a moment, loading tariff and bands."""
    return select_band_from(
        load(conn, "tariff", tariff_id), tariff_bands(conn, tariff_id), moment)


def quote(
    conn: sqlite3.Connection,
    tariff_id: int,
    *,
    energy_mwh: int,
    idle_minutes: int,
    started_at: datetime,
) -> PriceBreakdown:
    if energy_mwh < 0:
        raise ValidationError("energy must not be negative", code="negative_energy")
    if idle_minutes < 0:
        raise ValidationError("idle minutes must not be negative", code="negative_idle")
    quoted_tariff = load(conn, "tariff", tariff_id)
    rate, band_label = select_band(conn, tariff_id, started_at)
    return price_for(quoted_tariff, rate, band_label, energy_mwh=energy_mwh,
                     idle_minutes=idle_minutes)


def price_for(
    tariff: Record, rate: int, band_label: str | None, *,
    energy_mwh: int, idle_minutes: int,
) -> PriceBreakdown:
    """Price one charge from a loaded tariff and chosen rate, exactly.

    This is the arithmetic ``quote`` performs after band selection,
    split out so curves, break-even scans and simulations can price
    many energies against one loaded tariff without re-querying.
    """
    if idle_minutes < 0:
        raise ValidationError("idle minutes must not be negative", code="negative_idle")
    energy_cents = energy_charge_cents(energy_mwh, rate)
    grace = as_int(tariff, "idle_grace_min")
    billable_idle = max(0, idle_minutes - grace)
    idle_cents = billable_idle * as_int(tariff, "idle_fee_cents_per_min")
    session_fee = as_int(tariff, "session_fee_cents")
    subtotal = energy_cents + session_fee + idle_cents
    minimum = as_int(tariff, "min_charge_cents")
    if subtotal < minimum:
        subtotal = minimum
    tax = bps_of(subtotal, as_int(tariff, "tax_bps"))
    return PriceBreakdown(
        energy_mwh=energy_mwh,
        rate_cents_per_kwh=rate,
        band_label=band_label,
        energy_cents=energy_cents,
        session_fee_cents=session_fee,
        idle_cents=idle_cents,
        idle_billable_minutes=billable_idle,
        subtotal_cents=subtotal,
        tax_cents=tax,
        total_cents=subtotal + tax,
    )
