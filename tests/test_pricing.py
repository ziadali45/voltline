"""Pricing: bands, idle grace, minimum charge, tax, overlap refusal."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest
from conftest import ACTOR, make

from voltline.domain.pricing import quote, select_band
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import create_record

MORNING = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)  # Friday
NIGHT = datetime(2026, 12, 25, 23, 30, tzinfo=UTC)


def _band(conn: sqlite3.Connection, tariff_id: int, **overrides: object) -> None:
    values: dict[str, object] = {
        "tariff_id": tariff_id, "label": "band", "start_minute": 0,
        "end_minute": 0, "rate_cents_per_kwh": 30,
    }
    values.update(overrides)
    create_record(conn, get_entity("tariff_band"), values, actor=ACTOR)


def test_flat_quote_exact(conn: sqlite3.Connection) -> None:
    tariff = make(conn, "tariff", energy_rate_cents_per_kwh=45, session_fee_cents=50)
    price = quote(conn, int(tariff["id"]), energy_mwh=20_000_000,  # type: ignore[arg-type]
                  idle_minutes=0, started_at=MORNING)
    assert price.energy_cents == 900
    assert price.subtotal_cents == 950
    assert price.total_cents == 950
    assert price.band_label is None


def test_idle_fee_after_grace(conn: sqlite3.Connection) -> None:
    tariff = make(conn, "tariff", idle_fee_cents_per_min=10, idle_grace_min=5)
    price = quote(conn, int(tariff["id"]), energy_mwh=0, idle_minutes=15,  # type: ignore[arg-type]
                  started_at=MORNING)
    assert price.idle_billable_minutes == 10
    assert price.idle_cents == 100
    within = quote(conn, int(tariff["id"]), energy_mwh=0, idle_minutes=5,  # type: ignore[arg-type]
                   started_at=MORNING)
    assert within.idle_cents == 0


def test_minimum_charge_and_tax(conn: sqlite3.Connection) -> None:
    tariff = make(conn, "tariff", energy_rate_cents_per_kwh=10, session_fee_cents=0,
                  min_charge_cents=200, tax_bps=1000)
    price = quote(conn, int(tariff["id"]), energy_mwh=1_000_000,  # type: ignore[arg-type]
                  idle_minutes=0, started_at=MORNING)
    assert price.energy_cents == 10
    assert price.subtotal_cents == 200
    assert price.tax_cents == 20
    assert price.total_cents == 220


def test_band_rate_by_time_of_day(conn: sqlite3.Connection) -> None:
    tariff = make(conn, "tariff", energy_rate_cents_per_kwh=45)
    _band(conn, int(tariff["id"]), label="night", start_minute=22 * 60,  # type: ignore[arg-type]
          end_minute=6 * 60, rate_cents_per_kwh=25)
    rate, label = select_band(conn, int(tariff["id"]), NIGHT)  # type: ignore[arg-type]
    assert (rate, label) == (25, "night")
    rate, label = select_band(conn, int(tariff["id"]), MORNING)  # type: ignore[arg-type]
    assert (rate, label) == (45, None)


def test_band_weekday_mask(conn: sqlite3.Connection) -> None:
    tariff = make(conn, "tariff", energy_rate_cents_per_kwh=45)
    friday_bit = 1 << 4
    _band(conn, int(tariff["id"]), label="friday", days_mask=friday_bit,  # type: ignore[arg-type]
          rate_cents_per_kwh=60)
    assert MORNING.weekday() == 4
    rate, label = select_band(conn, int(tariff["id"]), MORNING)  # type: ignore[arg-type]
    assert (rate, label) == (60, "friday")
    saturday = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
    rate, label = select_band(conn, int(tariff["id"]), saturday)  # type: ignore[arg-type]
    assert (rate, label) == (45, None)


def test_overlapping_bands_refused_loudly(conn: sqlite3.Connection) -> None:
    tariff = make(conn, "tariff")
    _band(conn, int(tariff["id"]), label="a", rate_cents_per_kwh=30)  # type: ignore[arg-type]
    _band(conn, int(tariff["id"]), label="b", rate_cents_per_kwh=31)  # type: ignore[arg-type]
    with pytest.raises(StateError) as excinfo:
        select_band(conn, int(tariff["id"]), MORNING)  # type: ignore[arg-type]
    assert excinfo.value.code == "overlapping_bands"


def test_quote_refuses_negatives(conn: sqlite3.Connection) -> None:
    tariff = make(conn, "tariff")
    with pytest.raises(ValidationError):
        quote(conn, int(tariff["id"]), energy_mwh=-1, idle_minutes=0,  # type: ignore[arg-type]
              started_at=MORNING)
    with pytest.raises(ValidationError):
        quote(conn, int(tariff["id"]), energy_mwh=0, idle_minutes=-1,  # type: ignore[arg-type]
              started_at=MORNING)


def test_quote_breakdown_dict(conn: sqlite3.Connection) -> None:
    tariff = make(conn, "tariff", tax_bps=500)
    price = quote(conn, int(tariff["id"]), energy_mwh=10_000_000,  # type: ignore[arg-type]
                  idle_minutes=0, started_at=MORNING)
    data = price.as_dict()
    assert data["energy_cents"] == 450
    assert data["subtotal_cents"] == 500
    assert data["tax_cents"] == 25
    assert data["total_cents"] == 525
