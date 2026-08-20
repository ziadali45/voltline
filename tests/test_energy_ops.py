"""Storage units, dispatches and renewable certificates."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DECEMBER, completed_session, expect, field_of, make, status_of
from voltline.domain import energy_ops
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _unit(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return energy_ops.install_storage_unit(
        conn,
        **{
            "actor": ACTOR,
            "site_id": rid(network["site"]),
            "name": "Yard Battery",
            "chemistry": "lfp",
            "capacity_kwh": 500,
            "max_discharge_kw": 250,
            **kw,
        },
    )  # type: ignore[arg-type]


def test_storage_unit_lifecycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    unit = _unit(conn, network, serial="BAT-001", installed_on=date(2026, 11, 15))
    expect(
        unit,
        status="commissioning",
        chemistry="lfp",
        capacity_kwh=500,
        max_discharge_kw=250,
        state_of_charge_pct=50,
        serial="BAT-001",
    )
    online = energy_ops.commission_storage_unit(conn, rid(unit), actor=ACTOR)
    expect(online, status="online", name="Yard Battery", installed_on="2026-11-15")
    measured = energy_ops.set_state_of_charge(conn, rid(unit), actor=ACTOR, state_of_charge_pct=83)
    expect(measured, state_of_charge_pct=83, status="online")
    with pytest.raises(ConflictError) as charged:
        energy_ops.decommission_storage_unit(conn, rid(unit), actor=ACTOR)
    assert charged.value.code == "storage_not_drained"
    energy_ops.set_state_of_charge(conn, rid(unit), actor=ACTOR, state_of_charge_pct=4)
    offline = energy_ops.take_storage_offline(conn, rid(unit), actor=ACTOR)
    expect(offline, status="offline", state_of_charge_pct=4)
    retired = energy_ops.decommission_storage_unit(conn, rid(unit), actor=ACTOR)
    expect(retired, status="decommissioned", capacity_kwh=500)


def test_storage_unit_refusals(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as implausible:
        _unit(conn, network, name="Tiny Battery", capacity_kwh=10, max_discharge_kw=500)
    assert implausible.value.code == "implausible_discharge"
    unit = _unit(conn, network, name="Refusal Battery")
    with pytest.raises(ValidationError) as soc:
        energy_ops.set_state_of_charge(conn, rid(unit), actor=ACTOR, state_of_charge_pct=101)
    assert soc.value.code == "bad_state_of_charge"
    energy_ops.commission_storage_unit(conn, rid(unit), actor=ACTOR)
    dispatch = make(conn, "storage_dispatch", storage_unit_id=rid(unit), status="running")
    with pytest.raises(ConflictError) as running:
        energy_ops.take_storage_offline(conn, rid(unit), actor=ACTOR)
    assert running.value.code == "dispatch_running"
    assert status_of(conn, "storage_dispatch", rid(dispatch)) == "running"
    assert status_of(conn, "storage_unit", rid(unit)) == "online"


def _online_unit(
    conn: sqlite3.Connection, network: dict[str, Record], name: str = "Dispatch Battery"
) -> Record:
    dispatch_unit = _unit(conn, network, name=name)
    energy_ops.commission_storage_unit(conn, rid(dispatch_unit), actor=ACTOR)
    energy_ops.set_state_of_charge(conn, rid(dispatch_unit), actor=ACTOR, state_of_charge_pct=80)
    return dispatch_unit


def test_dispatch_moves_charge(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    unit = _online_unit(conn, network)
    planned = energy_ops.schedule_dispatch(
        conn,
        actor=ACTOR,
        storage_unit_id=rid(unit),
        direction="discharge",
        reason="peak_shaving",
        starts_at=datetime(2026, 12, 10, 17, tzinfo=UTC),
        ends_at=datetime(2026, 12, 10, 19, tzinfo=UTC),
        planned_energy_mwh=400_000_000,
    )
    expect(
        planned,
        status="scheduled",
        direction="discharge",
        planned_energy_mwh=400_000_000,
        delivered_energy_mwh=0,
    )
    started = energy_ops.start_dispatch(conn, rid(planned), actor=ACTOR)
    expect(started, status="running", reason="peak_shaving")
    completed = energy_ops.complete_dispatch(
        conn, rid(planned), actor=ACTOR, delivered_energy_mwh=250_000_000, revenue_cents=12_500
    )
    expect(completed, status="completed", delivered_energy_mwh=250_000_000, revenue_cents=12_500)
    # 250 kWh from a 500 kWh unit at 80% leaves exactly 30%.
    assert status_of(conn, "storage_unit", rid(unit)) == "online"
    assert field_of(conn, "storage_unit", rid(unit), "state_of_charge_pct") == 30
    charging = energy_ops.schedule_dispatch(
        conn,
        actor=ACTOR,
        storage_unit_id=rid(unit),
        direction="charge",
        reason="arbitrage",
        starts_at=datetime(2026, 12, 11, 2, tzinfo=UTC),
        ends_at=datetime(2026, 12, 11, 4, tzinfo=UTC),
        planned_energy_mwh=100_000_000,
    )
    energy_ops.complete_dispatch(conn, rid(charging), actor=ACTOR, delivered_energy_mwh=100_000_000)
    assert field_of(conn, "storage_unit", rid(unit), "state_of_charge_pct") == 50


def test_dispatch_refusals(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    unit = _online_unit(conn, network, name="Refusal Dispatch Battery")
    evening = {
        "starts_at": datetime(2026, 12, 12, 17, tzinfo=UTC),
        "ends_at": datetime(2026, 12, 12, 18, tzinfo=UTC),
    }
    with pytest.raises(ConflictError) as rating:
        energy_ops.schedule_dispatch(
            conn,
            actor=ACTOR,
            storage_unit_id=rid(unit),
            direction="discharge",
            reason="peak_shaving",
            planned_energy_mwh=900_000_000,
            **evening,
        )
    assert rating.value.code == "dispatch_beyond_rating"
    first = energy_ops.schedule_dispatch(
        conn,
        actor=ACTOR,
        storage_unit_id=rid(unit),
        direction="discharge",
        reason="grid_support",
        planned_energy_mwh=100_000_000,
        **evening,
    )
    with pytest.raises(ConflictError) as overlap:
        energy_ops.schedule_dispatch(
            conn,
            actor=ACTOR,
            storage_unit_id=rid(unit),
            direction="charge",
            reason="arbitrage",
            planned_energy_mwh=50_000_000,
            **evening,
        )
    assert overlap.value.code == "dispatch_overlap"
    with pytest.raises(ConflictError) as overrun:
        energy_ops.complete_dispatch(
            conn, rid(first), actor=ACTOR, delivered_energy_mwh=450_000_000
        )
    assert overrun.value.code == "dispatch_overruns_charge"
    cancelled = energy_ops.cancel_dispatch(conn, rid(first), actor=ACTOR)
    expect(cancelled, status="cancelled", direction="discharge")
    second = energy_ops.schedule_dispatch(
        conn,
        actor=ACTOR,
        storage_unit_id=rid(unit),
        direction="discharge",
        reason="backup",
        planned_energy_mwh=10_000_000,
        **evening,
    )
    failed = energy_ops.fail_dispatch(conn, rid(second), actor=ACTOR)
    expect(failed, status="failed", reason="backup")


def test_certificate_coverage(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)  # 20 kWh sold at the site
    cert = energy_ops.register_certificate(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        source="solar",
        serial="SOL-2026-001",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        energy_mwh=15_000_000,
        registry="Example Registry",
    )
    expect(
        cert,
        status="issued",
        source="solar",
        serial="SOL-2026-001",
        energy_mwh=15_000_000,
        retired_on=None,
    )
    with pytest.raises(ConflictError) as early:
        energy_ops.retire_certificate(conn, rid(cert), actor=ACTOR, retired_on=date(2026, 11, 30))
    assert early.value.code == "certificate_retired_early"
    retired = energy_ops.retire_certificate(
        conn, rid(cert), actor=ACTOR, retired_on=date(2027, 1, 10)
    )
    expect(retired, status="retired", retired_on="2027-01-10", registry="Example Registry")
    coverage = energy_ops.certificate_coverage(conn, rid(network["site"]), *DECEMBER)
    expect(
        coverage,
        site_status="active",
        sold_energy_mwh=20_000_000,
        sessions=1,
        retired_energy_mwh=15_000_000,
        certificates=1,
        coverage_permille=750,
        shortfall_mwh=5_000_000,
    )
    transferable = energy_ops.register_certificate(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        source="wind",
        serial="WND-2026-002",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        energy_mwh=8_000_000,
    )
    moved = energy_ops.transfer_certificate(
        conn, rid(transferable), actor=ACTOR, transferred_to="Partner Energy"
    )
    expect(moved, status="transferred", transferred_to="Partner Energy", source="wind")


def test_certificate_sweep(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as period:
        energy_ops.register_certificate(
            conn,
            actor=ACTOR,
            site_id=rid(network["site"]),
            source="hydro",
            serial="HYD-BAD",
            period_start=date(2026, 12, 31),
            period_end=date(2026, 12, 1),
            energy_mwh=1_000_000,
        )
    assert period.value.code == "certificate_period"
    stale = energy_ops.register_certificate(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        source="geothermal",
        serial="GEO-2025-9",
        period_start=date(2025, 10, 1),
        period_end=date(2025, 12, 31),
        energy_mwh=40_000_000,
    )
    recent = energy_ops.register_certificate(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        source="solar",
        serial="SOL-2026-777",
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
        energy_mwh=9_000_000,
    )
    with pytest.raises(ValidationError) as recipient:
        energy_ops.transfer_certificate(conn, rid(recent), actor=ACTOR, transferred_to="  ")
    assert recipient.value.code == "certificate_recipient_required"
    swept = energy_ops.sweep_expired_certificates(conn, actor=ACTOR, today=date(2026, 12, 31))
    expect(swept, today="2026-12-31", expired=1, cutoff_period_end="2026-10-02")
    assert status_of(conn, "renewable_certificate", rid(stale)) == "expired"
    assert status_of(conn, "renewable_certificate", rid(recent)) == "issued"
