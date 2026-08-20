"""Exact money/energy arithmetic: parsing, rounding, splitting."""

from __future__ import annotations

import pytest

from voltline.errors import ValidationError
from voltline.money import (
    average_milli,
    average_milli_or_zero,
    average_or_zero,
    bps_of,
    energy_charge_cents,
    round_ratio,
    split_evenly,
)


@pytest.mark.parametrize(
    ("num", "den", "expected"),
    [
        (1, 2, 1),
        (3, 2, 2),
        (5, 2, 3),
        (-1, 2, -1),
        (-3, 2, -2),
        (10, 3, 3),
        (11, 3, 4),
        (0, 7, 0),
        (100, 100, 1),
    ],
)
def test_round_ratio_half_up(num: int, den: int, expected: int) -> None:
    assert round_ratio(num, den) == expected


def test_round_ratio_rejects_bad_denominator() -> None:
    with pytest.raises(ValueError, match="denominator"):
        round_ratio(1, 0)


@pytest.mark.parametrize(
    ("mwh", "rate", "cents"),
    [
        (20_000_000, 45, 900),
        (1_000_000, 45, 45),
        (500_000, 45, 23),
        (1, 45, 0),
        (11_112, 45, 1),
        (0, 45, 0),
        (33_333_333, 30, 1000),
    ],
)
def test_energy_charge(mwh: int, rate: int, cents: int) -> None:
    assert energy_charge_cents(mwh, rate) == cents


def test_energy_charge_refuses_negatives() -> None:
    with pytest.raises(ValidationError):
        energy_charge_cents(-1, 45)
    with pytest.raises(ValidationError):
        energy_charge_cents(1000, -1)


@pytest.mark.parametrize(
    ("amount", "bps", "expected"),
    [
        (1050, 1000, 105),
        (999, 1000, 100),
        (100, 0, 0),
        (100, 10_000, 100),
        (-1050, 1000, -105),
        (1, 5000, 1),
    ],
)
def test_bps_of(amount: int, bps: int, expected: int) -> None:
    assert bps_of(amount, bps) == expected


@pytest.mark.parametrize("bps", [-1, 10_001])
def test_bps_range(bps: int) -> None:
    with pytest.raises(ValidationError):
        bps_of(100, bps)


@pytest.mark.parametrize(
    ("total", "parts", "expected"),
    [
        (100, 3, [34, 33, 33]),
        (10, 4, [3, 3, 2, 2]),
        (0, 3, [0, 0, 0]),
        (7, 7, [1] * 7),
        (5, 1, [5]),
    ],
)
def test_split_evenly_sums_exactly(total: int, parts: int, expected: list[int]) -> None:
    result = split_evenly(total, parts)
    assert result == expected
    assert sum(result) == total


def test_split_evenly_refuses_zero_parts() -> None:
    with pytest.raises(ValidationError):
        split_evenly(10, 0)


def test_average_milli_exact() -> None:
    assert average_milli(10, 3) == 3333
    assert average_milli(1, 8) == 125
    with pytest.raises(ValidationError):
        average_milli(10, 0)


def test_average_milli_or_zero_defines_empty_slice() -> None:
    assert average_milli_or_zero(0, 0) == 0
    assert average_milli_or_zero(10, 4) == 2500
    with pytest.raises(ValidationError):
        average_milli_or_zero(10, -1)


def test_average_or_zero_defines_empty_slice() -> None:
    assert average_or_zero(0, 0) == 0
    assert average_or_zero(10, 4) == 3
    with pytest.raises(ValidationError):
        average_or_zero(10, -2)
