"""Shared grouped-report helpers: outcomes and typed failures."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, DECEMBER
from voltline.domain import bollards_ops
from voltline.domain.common import (
    require_choice,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.store import Record, rid


def test_grouped_rows_period_and_sums(
        conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    bollard = bollards_ops.register_bollard(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        location="gate", kind="fixed",
        installed_on=date(2024, 1, 10))
    bollards_ops.record_strike(
        conn, rid(bollard), actor=ACTOR, severity="bent",
        struck_on=date(2026, 12, 10))
    strikes = grouped_rows(
        conn, "bollard_strike", "severity",
        date_field="struck_on",
        period=(DECEMBER[0].isoformat(), DECEMBER[1].isoformat()),
        sums=("repair_cost_cents",))
    assert rows_total(strikes) == 1
    assert rows_share(strikes, "severity", "bent") == 1
    assert rows_share(strikes, "severity", "scuff") == 0
    assert rows_sum(strikes, "repair_cost_cents") == 18_000
    empty = grouped_rows(conn, "bollard", "status",
                         date_field="installed_on",
                         period=("2030-01-01", "2030-01-31"))
    assert rows_total(empty) == 0


def test_require_choice_refuses_unknown() -> None:
    assert require_choice("fixed", ("fixed",), "kind",
                          code="bad_kind") == "fixed"
    with pytest.raises(ValidationError) as caught:
        require_choice("paper", ("fixed",), "kind", code="bad_kind")
    assert caught.value.code == "bad_kind"
