"""Carbon: dated factors, session emissions, offset balances."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, completed_session
from voltline.domain import carbon_ops
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, rid, update_record


def _factor(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "country_code": "EG", "source": "grid_average",
        "grams_co2e_per_kwh": 450, "starts_on": date(2026, 1, 1)}
    values.update(kw)
    return carbon_ops.register_factor(conn, **values)  # type: ignore[arg-type]


def _project(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "name": "Nile Delta Mangroves",
        "registry": "Verra", "project_type": "reforestation",
        "country_code": "EG", "vintage_year": 2025,
        "price_cents_per_tonne": 2500}
    values.update(kw)
    return carbon_ops.register_project(conn, **values)  # type: ignore[arg-type]


def _verified(conn: sqlite3.Connection, **kw: object) -> Record:
    project = _project(conn, **kw)
    return carbon_ops.verify_project(
        conn, rid(project), actor=ACTOR, verification_ref="VCS-2025-114")


def test_factor_windows(conn: sqlite3.Connection) -> None:
    _factor(conn)
    with pytest.raises(StateError) as overlap:
        _factor(conn, grams_co2e_per_kwh=460, starts_on=date(2026, 6, 1))
    assert overlap.value.code == "factor_overlap"
    with pytest.raises(ValidationError) as source:
        _factor(conn, source="guesswork")
    assert source.value.code == "bad_factor_source"
    marginal = _factor(conn, source="marginal", grams_co2e_per_kwh=700)
    assert marginal["source"] == "marginal"
    found = carbon_ops.factor_for(
        conn, country_code="eg", source="grid_average",
        on=date(2026, 12, 10))
    assert found["grams_co2e_per_kwh"] == 450
    with pytest.raises(StateError) as missing:
        carbon_ops.factor_for(conn, country_code="FR",
                              source="grid_average", on=date(2026, 12, 10))
    assert missing.value.code == "factor_not_in_force"


def test_factor_succession(conn: sqlite3.Connection) -> None:
    first = _factor(conn, ends_on=date(2026, 12, 31))
    _factor(conn, grams_co2e_per_kwh=420, starts_on=date(2027, 1, 1))
    ended = carbon_ops.end_factor(
        conn, rid(first), actor=ACTOR, ends_on=date(2026, 12, 31))
    assert ended["status"] == "ended"
    january = carbon_ops.factor_for(
        conn, country_code="EG", source="grid_average",
        on=date(2027, 2, 1))
    assert january["grams_co2e_per_kwh"] == 420
    with pytest.raises(StateError, match="end"):
        carbon_ops.end_factor(conn, rid(first), actor=ACTOR,
                              ends_on=date(2027, 1, 31))


def test_session_emissions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _factor(conn)
    update_record(conn, get_entity("site"), rid(network["site"]),
                  {"country_code": "EG"}, actor=ACTOR)
    session = completed_session(conn, network, day=10)
    result = carbon_ops.session_emissions(conn, rid(session))
    # 20 kWh at 450 g/kWh is 9,000 g.
    assert result["energy_mwh"] == 20_000_000
    assert result["grams_co2e"] == 9000
    with pytest.raises(StateError) as missing:
        carbon_ops.session_emissions(conn, 9999)
    assert missing.value.code == "session_not_found"


def test_period_emissions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _factor(conn)
    update_record(conn, get_entity("site"), rid(network["site"]),
                  {"country_code": "EG"}, actor=ACTOR)
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=11)
    result = carbon_ops.period_emissions(
        conn, country_code="EG", source="grid_average",
        start=date(2026, 12, 1), end=date(2026, 12, 31))
    assert result["sessions"] == 2
    assert result["grams_co2e"] == 18_000
    assert result["kg_co2e"] == 18

