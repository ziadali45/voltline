"""Roaming insights: scorecards, reconciliation, aging, dispute packs."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, DEC, cli_json, completed_session, make
from voltline.domain import charging, roaming, roaming_insights, settlement_insights
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _partner_charge(
    conn: sqlite3.Connection,
    partner: Record,
    connector_id: int,
    tariff_id: int,
    external_id: str,
    day: int,
) -> Record:
    """One completed 20 kWh roaming session on a chosen connector."""
    start_moment = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    session = roaming.authorize_roaming_session(
        conn,
        actor=ACTOR,
        partner_id=rid(partner),
        connector_id=connector_id,
        tariff_id=tariff_id,
        start_meter_mwh=1_000_000,
        external_id=external_id,
        started_at=start_moment,
    )
    return charging.stop_session(
        conn,
        rid(session),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=start_moment + timedelta(hours=1),
    )


def test_scorecard_counts(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    scored = make(conn, "roaming_partner")
    completed_session(conn, network, day=9)
    completed_session(conn, network, day=10, partner=scored, external_id="P-1")
    completed_session(conn, network, day=11, partner=scored, external_id="P-2")
    roaming.authorize_roaming_session(
        conn,
        actor=ACTOR,
        partner_id=rid(scored),
        connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]),
        start_meter_mwh=1_000_000,
        external_id="P-3",
        started_at=datetime(2026, 12, 12, 10, 0, tzinfo=UTC),
    )
    card = roaming_insights.partner_scorecard(conn, rid(scored), *DEC)
    assert card["sessions_started"] == 3
    assert (card["completed"], card["active"]) == (2, 1)
    assert card["gross_cents"] == 1900
    assert (card["commission_cents"], card["net_cents"]) == (190, 1710)
    assert card["energy_mwh"] == 40_000_000
    assert card["average_amount_milli_cents"] == 950_000
    assert card["network_gross_cents"] == 2850
    assert card["share_of_network_permille"] == 667
    assert (card["connectors_used"], card["sites_used"]) == (1, 1)
    assert card["first_started_at"] == "2026-12-10T10:00:00Z"
    assert card["last_started_at"] == "2026-12-12T10:00:00Z"


def test_scorecard_empty(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    quiet = make(conn, "roaming_partner")
    card = roaming_insights.partner_scorecard(conn, rid(quiet), *DEC)
    assert card["sessions_started"] == 0
    assert card["gross_cents"] == card["net_cents"] == 0
    assert card["share_of_network_permille"] == 0
    assert card["first_started_at"] is None


def test_reconcile_drift(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reconciled = make(conn, "roaming_partner")
    completed_session(conn, network, day=10, partner=reconciled, external_id="R-1")
    settlement = roaming.generate_settlement(
        conn, actor=ACTOR, partner_id=rid(reconciled), period_start=DEC[0], period_end=DEC[1]
    )
    clean = settlement_insights.settlement_reconcile(conn, rid(settlement))
    assert clean["matches"] is True
    assert clean["stored_arithmetic_ok"] is True
    assert clean["differences"]["gross_cents"] == 0
    completed_session(conn, network, day=12, partner=reconciled, external_id="R-2")
    drifted = settlement_insights.settlement_reconcile(conn, rid(settlement))
    assert drifted["matches"] is False
    assert drifted["differences"] == {
        "gross_cents": 950,
        "commission_cents": 95,
        "net_cents": 855,
        "session_count": 1,
    }
    assert drifted["stored"]["gross_cents"] == 950
    assert drifted["recomputed"]["gross_cents"] == 1900


def test_commission_simulation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    simulated = make(conn, "roaming_partner")
    completed_session(conn, network, day=10, partner=simulated, external_id="S-1")
    doubled = roaming_insights.simulate_commission(conn, rid(simulated), *DEC, 2000)
    assert doubled["gross_cents"] == 950
    assert (doubled["current_commission_cents"], doubled["simulated_commission_cents"]) == (95, 190)
    assert doubled["commission_delta_cents"] == 95
    assert doubled["net_delta_cents"] == -95
    assert doubled["simulated_net_cents"] == 760
    free = roaming_insights.simulate_commission(conn, rid(simulated), *DEC, 0)
    assert free["simulated_commission_cents"] == 0
    assert free["simulated_net_cents"] == 950
    with pytest.raises(ValidationError):
        roaming_insights.simulate_commission(conn, rid(simulated), *DEC, 10_001)
    with pytest.raises(ValidationError):
        roaming_insights.simulate_commission(conn, rid(simulated), *DEC, -1)


def test_aging_buckets(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first_partner = make(conn, "roaming_partner")
    second_partner = make(conn, "roaming_partner")
    completed_session(conn, network, day=10, partner=first_partner, external_id="A-1")
    completed_session(conn, network, day=11, partner=second_partner, external_id="A-2")
    january_due = roaming.generate_settlement(
        conn, actor=ACTOR, partner_id=rid(first_partner), period_start=DEC[0], period_end=DEC[1]
    )
    mid_january_due = roaming.generate_settlement(
        conn,
        actor=ACTOR,
        partner_id=rid(second_partner),
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 15),
    )
    roaming.generate_settlement(
        conn,
        actor=ACTOR,
        period_start=DEC[0],
        partner_id=rid(make(conn, "roaming_partner")),
        period_end=DEC[1],
    )
    for settlement in (january_due, mid_january_due):
        roaming.set_settlement_status(conn, rid(settlement), "issued", actor=ACTOR)
    aging = settlement_insights.settlement_aging(conn, date(2027, 2, 15))
    by_label = {row["bucket"]: row for row in aging["buckets"]}
    assert aging["open_settlements"] == 2
    assert aging["overdue_settlements"] == 2
    assert aging["overdue_net_cents"] == 1710
    assert aging["oldest_due_on"] == "2027-01-14"
    assert by_label["1_30"]["settlement_ids"] == [rid(january_due)]
    assert by_label["31_60"]["settlement_ids"] == [rid(mid_january_due)]
    assert by_label["current"]["settlements"] == 0
    assert by_label["no_due_date"]["net_cents"] == 0


def test_settlement_aging_cli_empty(db_path: Path, cli_network: dict[str, int]) -> None:
    payload = cli_json(db_path, "settlement", "aging", "--today", "2027-02-15")
    assert payload["open_settlements"] == 0
    assert payload["oldest_due_on"] is None
    assert len(payload["buckets"]) == 6


def test_site_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mixed = make(conn, "roaming_partner")
    depot = make(conn, "site", name="Depot", code="DEPOT")
    depot_point = make(conn, "charge_point", site_id=rid(depot))
    depot_plug = make(conn, "connector", charge_point_id=rid(depot_point), label="B")
    completed_session(conn, network, day=10, partner=mixed, external_id="M-1")
    _partner_charge(conn, mixed, rid(depot_plug), rid(network["tariff"]), "M-2", day=11)
    mix = roaming_insights.partner_site_mix(conn, rid(mixed), *DEC)
    assert mix["sessions"] == 2
    assert mix["gross_cents"] == 1900
    assert mix["energy_mwh"] == 40_000_000
    assert [row["site_code"] for row in mix["sites"]] == [network["site"]["code"], "DEPOT"]
    assert [row["share_permille"] for row in mix["sites"]] == [500, 500]
    assert mix["sites"][0]["average_amount_milli_cents"] == 950_000
    quiet = roaming_insights.partner_site_mix(conn, rid(make(conn, "roaming_partner")), *DEC)
    assert quiet["sites"] == []
    assert quiet["gross_cents"] == 0


def test_dispute_pack(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    disputed = make(conn, "roaming_partner")
    completed_session(conn, network, day=10, partner=disputed, external_id="D-1")
    completed_session(conn, network, day=11, partner=disputed, external_id="D-2")
    pack_settlement = roaming.generate_settlement(
        conn, actor=ACTOR, partner_id=rid(disputed), period_start=DEC[0], period_end=DEC[1]
    )
    pack = settlement_insights.settlement_dispute_pack(conn, rid(pack_settlement), limit=1)
    assert pack["sessions_total"] == 2
    assert pack["sessions_returned"] == 1
    assert pack["truncated"] is True
    assert pack["sessions"][0]["external_id"] == "D-1"
    assert pack["session_totals"]["gross_cents"] == 1900
    assert pack["gross_difference_cents"] == 0
    assert pack["count_difference"] == 0
    assert pack["partner"]["code"] == disputed["code"]
    full = settlement_insights.settlement_dispute_pack(conn, rid(pack_settlement))
    assert full["truncated"] is False
    assert [row["external_id"] for row in full["sessions"]] == ["D-1", "D-2"]
    with pytest.raises(ValidationError):
        settlement_insights.settlement_dispute_pack(conn, rid(pack_settlement), limit=0)
