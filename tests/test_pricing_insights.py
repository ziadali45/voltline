"""Pricing insights: coverage, comparison, curves, break-even, simulation."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from conftest import DEC, cli_json, completed_session, make, make_band
from voltline.domain import pricing_insights, pricing_quality, pricing_simulation, session_insights
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC

MORNING = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)


def test_band_coverage_counts_week_minutes_and_overlaps(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tariff_id = rid(network["tariff"])
    make_band(
        conn, tariff_id, label="peak", start_minute=7 * 60, end_minute=9 * 60, rate_cents_per_kwh=80
    )  # 2h daily
    make_band(
        conn,
        tariff_id,
        label="shoulder",
        start_minute=8 * 60,
        end_minute=10 * 60,
        rate_cents_per_kwh=60,
    )  # overlaps 1h
    make_band(
        conn,
        tariff_id,
        label="night",
        start_minute=22 * 60,
        end_minute=6 * 60,
        rate_cents_per_kwh=20,
        days_mask=1,
    )
    report = pricing_insights.band_coverage(conn, tariff_id)
    by_label = {row["label"]: row for row in report["bands"]}
    assert by_label["peak"]["weekly_minutes"] == 7 * 120
    assert by_label["night"]["weekly_minutes"] == 8 * 60
    assert report["overlaps"] == [{"bands": ["peak", "shoulder"], "shared_weekly_minutes": 7 * 60}]
    # peak+shoulder union 3h/day, night 8h Monday: 1260 + 480
    assert report["covered_weekly_minutes"] == 1740
    assert report["uncovered_weekly_minutes"] == 10080 - 1740
    assert report["base_rate_cents_per_kwh"] == 45


def test_band_coverage_no_bands_and_cli(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    db_path: Path,
    cli_network: dict[str, int],
) -> None:
    report = pricing_insights.band_coverage(conn, rid(network["tariff"]))
    assert report["bands"] == [] and report["coverage_permille"] == 0
    assert report["uncovered_weekly_minutes"] == 10080
    payload = cli_json(db_path, "tariff", "band-coverage", "1")
    assert payload["tariff_id"] == 1 and payload["bands"] == []


def test_compare_tariffs_ranks_and_reports_saving(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cheap = make(conn, "tariff", energy_rate_cents_per_kwh=30, session_fee_cents=0, status="active")
    report = pricing_insights.compare_tariffs(
        conn,
        f"{rid(network['tariff'])},{rid(cheap)}",
        energy_mwh=20_000_000,
        started_at=MORNING,
    )
    assert report["cheapest_tariff_id"] == rid(cheap)
    assert [q["total_cents"] for q in report["quotes"]] == [600, 950]
    assert report["saving_vs_dearest_cents"] == 350
    assert report["quotes"][1]["extra_vs_cheapest_cents"] == 350
    assert report["quotes"][0]["extra_vs_cheapest_cents"] == 0


@pytest.mark.parametrize("ids", ["1", "1,1", "a,b", ""])
def test_compare_tariffs_rejects_bad_id_lists(
    conn: sqlite3.Connection, network: dict[str, Record], ids: str
) -> None:
    with pytest.raises(ValidationError):
        pricing_insights.compare_tariffs(conn, ids, energy_mwh=1_000_000, started_at=MORNING)


def test_price_curve_shows_fee_head_and_exact_steps(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    curve = pricing_insights.price_curve(
        conn,
        rid(network["tariff"]),
        max_energy_mwh=20_000_000,
        steps=4,
        started_at=MORNING,
    )
    assert [p["energy_mwh"] for p in curve["points"]] == [
        0,
        5_000_000,
        10_000_000,
        15_000_000,
        20_000_000,
    ]
    # 45c/kWh + 50c fee: 50, 275, 500, 725, 950
    assert [p["total_cents"] for p in curve["points"]] == [50, 275, 500, 725, 950]
    assert curve["points"][0]["cents_per_kwh_milli"] is None
    assert curve["points"][-1]["cents_per_kwh_milli"] == 47_500
    assert curve["band_label"] is None and curve["rate_cents_per_kwh"] == 45


def test_price_curve_rejects_bad_shape(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    curve_id = rid(network["tariff"])
    for kwargs in (
        {"max_energy_mwh": 0},
        {"max_energy_mwh": 10, "steps": 0},
        {"max_energy_mwh": 3, "steps": 5},
    ):
        with pytest.raises(ValidationError):
            pricing_insights.price_curve(conn, curve_id, started_at=MORNING, **kwargs)  # type: ignore[arg-type]


def test_break_even_finds_fee_versus_rate_flip(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    # Seeded: 45c/kWh + 50c fee. Rival: 60c/kWh, no fee.
    # Equal at 50/15 = 3.33 kWh, so the flip shows at the 4 kWh step.
    rival = make(conn, "tariff", energy_rate_cents_per_kwh=60, session_fee_cents=0, status="active")
    report = pricing_simulation.break_even(
        conn, rid(network["tariff"]), other_id=rid(rival), started_at=MORNING
    )
    assert report["cheaper_at_zero"] == rid(rival)
    assert report["totals_at_zero_cents"] == [50, 0]
    assert report["flip_energy_mwh"] == 4_000_000
    assert report["cheaper_at_max"] == rid(network["tariff"])


def test_break_even_no_flip_and_bad_inputs(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    dearer = make(
        conn, "tariff", energy_rate_cents_per_kwh=90, session_fee_cents=100, status="active"
    )
    report = pricing_simulation.break_even(
        conn,
        rid(network["tariff"]),
        other_id=rid(dearer),
        started_at=MORNING,
        max_energy_mwh=50_000_000,
    )
    assert report["flip_energy_mwh"] is None
    assert report["cheaper_at_zero"] == report["cheaper_at_max"]
    with pytest.raises(ValidationError):
        pricing_simulation.break_even(conn, rid(dearer), other_id=rid(dearer))
    with pytest.raises(ValidationError):
        pricing_simulation.break_even(
            conn, rid(dearer), other_id=rid(network["tariff"]), max_energy_mwh=10
        )


def test_band_earnings_splits_peak_and_base(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    earnings_id = rid(network["tariff"])
    make_band(
        conn,
        earnings_id,
        label="peak",
        start_minute=9 * 60,
        end_minute=12 * 60,
        rate_cents_per_kwh=90,
    )
    completed_session(conn, network, day=10)  # 10:00 in peak: 20*90+50
    completed_session(conn, network, day=11)  # also 10:00 peak
    report = pricing_simulation.band_earnings(conn, earnings_id, *DEC)
    assert report["sessions"] == 2 and report["revenue_cents"] == 3700
    assert report["bands"] == [
        {
            "band_label": "peak",
            "sessions": 2,
            "energy_mwh": 40_000_000,
            "revenue_cents": 3700,
            "revenue_share_permille": 1000,
        }
    ]
    empty = pricing_simulation.band_earnings(conn, earnings_id, date(2027, 2, 1), date(2027, 2, 28))
    assert empty["sessions"] == 0 and empty["bands"] == []


def test_simulate_tariff_change_reprices_without_writing(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sim_id = rid(network["tariff"])
    completed_session(conn, network, day=12)
    completed_session(conn, network, day=11)
    report = pricing_simulation.simulate_tariff_change(
        conn, sim_id, *DEC, rate_delta_cents=5, session_fee_delta_cents=-50
    )
    # Each 20 kWh session: +5c/kWh = +100c, fee -50c => +50c; stored 950.
    assert report["sessions"] == 2
    assert report["stored_revenue_cents"] == 1900
    assert report["simulated_revenue_cents"] == 2000
    assert report["delta_cents"] == 100
    assert report["avg_delta_cents_milli"] == 50_000
    unchanged = pricing_simulation.simulate_tariff_change(conn, sim_id, *DEC)
    assert unchanged["delta_cents"] == 0


def test_simulate_refuses_negative_prices(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    refused_id = rid(network["tariff"])
    with pytest.raises(ValidationError):
        pricing_simulation.simulate_tariff_change(conn, refused_id, *DEC, rate_delta_cents=-46)
    with pytest.raises(ValidationError):
        pricing_simulation.simulate_tariff_change(
            conn, refused_id, *DEC, session_fee_delta_cents=-51
        )


def test_band_reports_preload_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    preload_tariff_id = rid(network["tariff"])
    make_band(
        conn,
        preload_tariff_id,
        label="peak",
        start_minute=9 * 60,
        end_minute=12 * 60,
        rate_cents_per_kwh=90,
    )  # morning peak
    for day in (10, 11, 12):
        completed_session(conn, network, day=day)
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    try:
        earnings = pricing_simulation.band_earnings(conn, preload_tariff_id, *DEC)
        simulation = pricing_simulation.simulate_tariff_change(
            conn, preload_tariff_id, *DEC, rate_delta_cents=5
        )
        impact = pricing_quality.minimum_charge_impact(conn, preload_tariff_id, *DEC)
        reconcile = session_insights.reconcile_sessions(conn, *DEC)
    finally:
        conn.set_trace_callback(None)
    band_queries = [sql for sql in statements if "tariff_bands" in sql]
    assert earnings["sessions"] == simulation["sessions"] == 3
    assert impact["sessions"] == reconcile["checked"] == 3
    assert reconcile["clean"] is True and earnings["revenue_cents"] == 5550
    # One band load per report, however many sessions it reprices.
    assert len(band_queries) == 4
