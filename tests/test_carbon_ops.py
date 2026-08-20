"""Carbon: dated factors, session emissions, offset balances."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, completed_session, run_json
from voltline.domain import carbon_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.specs import get_entity
from voltline.store import Record, rid, update_record


def _factor(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR,
        "country_code": "EG",
        "source": "grid_average",
        "grams_co2e_per_kwh": 450,
        "starts_on": date(2026, 1, 1),
        **kw,
    }
    return carbon_ops.register_factor(conn, **values)  # type: ignore[arg-type]


def _project(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR,
        "name": "Nile Delta Mangroves",
        "registry": "Verra",
        "project_type": "reforestation",
        "country_code": "EG",
        "vintage_year": 2025,
        "price_cents_per_tonne": 2500,
        **kw,
    }
    return carbon_ops.register_project(conn, **values)  # type: ignore[arg-type]


def _verified(conn: sqlite3.Connection, **kw: object) -> Record:
    project = _project(conn, **kw)
    return carbon_ops.verify_project(
        conn, rid(project), actor=ACTOR, verification_ref="VCS-2025-114"
    )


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
        conn, country_code="eg", source="grid_average", on=date(2026, 12, 10)
    )
    assert found["grams_co2e_per_kwh"] == 450
    with pytest.raises(StateError) as missing:
        carbon_ops.factor_for(conn, country_code="FR", source="grid_average", on=date(2026, 12, 10))
    assert missing.value.code == "factor_not_in_force"


def test_factor_succession(conn: sqlite3.Connection) -> None:
    first = _factor(conn, ends_on=date(2026, 12, 31))
    _factor(conn, grams_co2e_per_kwh=420, starts_on=date(2027, 1, 1))
    ended = carbon_ops.end_factor(conn, rid(first), actor=ACTOR, ends_on=date(2026, 12, 31))
    assert ended["status"] == "ended"
    january = carbon_ops.factor_for(
        conn, country_code="EG", source="grid_average", on=date(2027, 2, 1)
    )
    assert january["grams_co2e_per_kwh"] == 420
    with pytest.raises(StateError, match="end"):
        carbon_ops.end_factor(conn, rid(first), actor=ACTOR, ends_on=date(2027, 1, 31))


def test_session_emissions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _factor(conn)
    update_record(
        conn, get_entity("site"), rid(network["site"]), {"country_code": "EG"}, actor=ACTOR
    )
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
    update_record(
        conn, get_entity("site"), rid(network["site"]), {"country_code": "EG"}, actor=ACTOR
    )
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=11)
    result = carbon_ops.period_emissions(
        conn,
        country_code="EG",
        source="grid_average",
        start=date(2026, 12, 1),
        end=date(2026, 12, 31),
    )
    assert result["sessions"] == 2
    assert result["grams_co2e"] == 18_000
    assert result["kg_co2e"] == 18


def test_project_lifecycle(conn: sqlite3.Connection) -> None:
    project = _project(conn)
    with pytest.raises(StateError, match="purchase from"):
        carbon_ops.purchase_offsets(conn, rid(project), actor=ACTOR, kg_co2e=100)
    verified = carbon_ops.verify_project(conn, rid(project), actor=ACTOR, verification_ref="VCS-1")
    assert verified["status"] == "verified"
    bought = carbon_ops.purchase_offsets(conn, rid(project), actor=ACTOR, kg_co2e=5000)
    assert bought["purchased_kg"] == 5000
    suspended = carbon_ops.set_project_status(conn, rid(project), actor=ACTOR, status="suspended")
    assert suspended["status"] == "suspended"
    with pytest.raises(StateError, match="purchase from"):
        carbon_ops.purchase_offsets(conn, rid(project), actor=ACTOR, kg_co2e=10)
    carbon_ops.set_project_status(conn, rid(project), actor=ACTOR, status="verified")
    closed = carbon_ops.set_project_status(conn, rid(project), actor=ACTOR, status="closed")
    assert closed["status"] == "closed"
    with pytest.raises(StateError) as reopen:
        carbon_ops.set_project_status(conn, rid(project), actor=ACTOR, status="verified")
    assert reopen.value.code == "project_closed"


def test_retire_and_reverse(conn: sqlite3.Connection) -> None:
    project = _verified(conn)
    carbon_ops.purchase_offsets(conn, rid(project), actor=ACTOR, kg_co2e=5000)
    with pytest.raises(StateError) as short:
        carbon_ops.retire_offsets(
            conn,
            rid(project),
            actor=ACTOR,
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
            kg_co2e=6000,
            retired_on=date(2027, 1, 15),
            beneficiary="Voltline December charging",
        )
    assert short.value.code == "insufficient_offsets"
    retirement = carbon_ops.retire_offsets(
        conn,
        rid(project),
        actor=ACTOR,
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        kg_co2e=2000,
        retired_on=date(2027, 1, 15),
        beneficiary="Voltline December charging",
        certificate_ref="RET-2027-001",
    )
    summary = carbon_ops.project_summary(conn, rid(project))
    assert summary["available_kg"] == 3000
    assert summary["retired_permille"] == 400
    assert summary["spend_cents"] == 12_500
    reversed_row = carbon_ops.reverse_retirement(
        conn, rid(retirement), actor=ACTOR, reason="certificate issued to wrong beneficiary"
    )
    assert reversed_row["status"] == "reversed"
    assert carbon_ops.project_summary(conn, rid(project))["available_kg"] == 5000


def test_carbon_report(conn: sqlite3.Connection) -> None:
    project = _verified(conn)
    carbon_ops.purchase_offsets(conn, rid(project), actor=ACTOR, kg_co2e=5000)
    carbon_ops.retire_offsets(
        conn,
        rid(project),
        actor=ACTOR,
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        kg_co2e=1500,
        retired_on=date(2027, 1, 15),
        beneficiary="December charging",
    )
    report = carbon_ops.carbon_report(conn, date(2027, 1, 1), date(2027, 1, 31))
    assert report["retired_kg"] == 1500
    assert report["by_project_type"] == {"reforestation": 1}
    assert report["available_kg"] == 3500


def test_carbon_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    factor = cli_json(
        db_path,
        "emission-factor",
        "register",
        "--country-code",
        "EG",
        "--source",
        "grid_average",
        "--grams-co2e-per-kwh",
        "450",
        "--starts-on",
        "2026-01-01",
    )
    assert factor["status"] == "active"
    found = cli_json(
        db_path,
        "emission-factor",
        "for",
        "--country-code",
        "EG",
        "--source",
        "grid_average",
        "--on",
        "2026-12-10",
    )
    assert found["grams_co2e_per_kwh"] == 450
    project = cli_json(
        db_path,
        "offset-project",
        "register",
        "--name",
        "Mangroves",
        "--registry",
        "Verra",
        "--project-type",
        "reforestation",
        "--country-code",
        "EG",
        "--vintage-year",
        "2025",
    )
    project_id = str(project["id"])
    cli_json(db_path, "offset-project", "verify", project_id, "--verification-ref", "VCS-1")
    cli_json(db_path, "offset-project", "purchase", project_id, "--kg-co2e", "5000")
    summary = cli_json(db_path, "offset-project", "summary", project_id)
    assert summary["available_kg"] == 5000


def test_carbon_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as country:
        _factor(conn, country_code="EGY")
    assert country.value.code == "bad_country_code"
    with pytest.raises(ValidationError) as grams:
        _factor(conn, grams_co2e_per_kwh=5001)
    assert grams.value.code == "bad_factor_grams"
    with pytest.raises(ValidationError) as source:
        carbon_ops.factor_for(conn, country_code="EG", source="guess", on=date(2026, 12, 1))
    assert source.value.code == "bad_factor_source"
    with pytest.raises(ValidationError) as project_type:
        _project(conn, project_type="solar")
    assert project_type.value.code == "bad_project_type"
    with pytest.raises(ValidationError) as price:
        _project(conn, price_cents_per_tonne=-1)
    assert price.value.code == "bad_offset_price"
    project = _verified(conn)
    with pytest.raises(ValidationError) as purchase:
        carbon_ops.purchase_offsets(conn, rid(project), actor=ACTOR, kg_co2e=0)
    assert purchase.value.code == "bad_purchase_kg"
    with pytest.raises(ValidationError) as retire:
        carbon_ops.retire_offsets(
            conn,
            rid(project),
            actor=ACTOR,
            kg_co2e=0,
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
            retired_on=date(2027, 1, 5),
            beneficiary="Fleet",
        )
    assert retire.value.code == "bad_retirement_kg"


def test_carbon_trend_empty_estate(conn: sqlite3.Connection) -> None:
    carbon_trend = carbon_ops.carbon_trend(conn, *DECEMBER)
    assert carbon_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert carbon_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert carbon_trend["period_days"] == 31
    assert carbon_trend["retirements_current"] == 0
    assert carbon_trend["retirements_delta"] == 0
    assert carbon_trend["retired_kg_current"] == 0
    assert carbon_trend["retired_kg_delta"] == 0
    assert carbon_trend["projects_current"] == 0
    assert carbon_trend["projects_delta"] == 0
    assert carbon_trend["metrics_up"] == 0
    assert carbon_trend["metrics_down"] == 0
    assert carbon_trend["metrics_flat"] == 5


def test_carbon_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as carbon_trend_refusal:
        carbon_ops.carbon_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert carbon_trend_refusal.value.code == "bad_period"


def test_carbon_trend_cli(db_path: Path) -> None:
    carbon_trend_code, carbon_trend_payload, carbon_trend_err = run_json(
        db_path, "offset-retirement", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert carbon_trend_code == 0, carbon_trend_err
    assert isinstance(carbon_trend_payload, dict)
    assert carbon_trend_payload["period_days"] == 31
    assert carbon_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert carbon_trend_payload["metrics_flat"] == 5
