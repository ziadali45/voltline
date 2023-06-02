"""Roaming authorisation and settlement arithmetic and flow."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, completed_session, make
from voltline.domain import charging, roaming
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, rid, update_record
from voltline.timeutil import UTC

T0 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
T1 = datetime(2026, 12, 10, 11, 0, tzinfo=UTC)


def test_authorize_and_settle_exact(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    partner = make(conn, "roaming_partner", commission_bps=1000)  # 10%
    stopped = completed_session(conn, network, partner=partner, external_id="EXT-1")
    assert stopped["amount_cents"] == 950
    preview = roaming.settlement_preview(
        conn, rid(partner), date(2026, 12, 1), date(2026, 12, 31))
    assert preview["session_count"] == 1
    assert preview["gross_cents"] == 950
    assert preview["commission_cents"] == 95
    assert preview["net_cents"] == 855
    settlement = roaming.generate_settlement(
        conn, actor=ACTOR, partner_id=rid(partner),
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31),
    )
    assert settlement["status"] == "draft"
    assert settlement["net_cents"] == 855
    assert settlement["due_on"] == "2027-01-30"


def test_settlement_flow_and_duplicate_refusal(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    partner = make(conn, "roaming_partner")
    completed_session(conn, network, partner=partner, external_id="EXT-2")
    settlement = roaming.generate_settlement(
        conn, actor=ACTOR, partner_id=rid(partner),
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31),
    )
    settlement_id = rid(settlement)
    with pytest.raises(ConflictError):
        roaming.generate_settlement(
            conn, actor=ACTOR, partner_id=rid(partner),
            period_start=date(2026, 12, 1), period_end=date(2026, 12, 31),
        )
    with pytest.raises(StateError):
        roaming.set_settlement_status(conn, settlement_id, "paid", actor=ACTOR)
    roaming.set_settlement_status(conn, settlement_id, "issued", actor=ACTOR)
    roaming.set_settlement_status(conn, settlement_id, "disputed", actor=ACTOR)
    paid = roaming.set_settlement_status(conn, settlement_id, "paid", actor=ACTOR)
    assert paid["status"] == "paid"
    with pytest.raises(ValidationError):
        roaming.set_settlement_status(conn, settlement_id, "bogus", actor=ACTOR)


def test_authorize_guards(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    partner = make(conn, "roaming_partner")
    with pytest.raises(ValidationError):
        roaming.authorize_roaming_session(
            conn, actor=ACTOR, partner_id=rid(partner),
            connector_id=rid(network["connector"]),
            tariff_id=rid(network["tariff"]), start_meter_mwh=0,
            external_id="  ",
        )
    completed_session(conn, network, partner=partner, external_id="EXT-3")
    with pytest.raises(ConflictError) as excinfo:
        roaming.authorize_roaming_session(
            conn, actor=ACTOR, partner_id=rid(partner),
            connector_id=rid(network["connector"]),
            tariff_id=rid(network["tariff"]), start_meter_mwh=0,
            external_id="EXT-3",
        )
    assert excinfo.value.code == "duplicate_external_id"
    update_record(conn, get_entity("roaming_partner"), rid(partner),
                  {"status": "suspended"}, actor=ACTOR)
    with pytest.raises(StateError):
        roaming.authorize_roaming_session(
            conn, actor=ACTOR, partner_id=rid(partner),
            connector_id=rid(network["connector"]),
            tariff_id=rid(network["tariff"]), start_meter_mwh=0,
            external_id="EXT-4",
        )


def test_preview_excludes_other_periods_and_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    partner = make(conn, "roaming_partner")
    completed_session(conn, network, partner=partner, external_id="EXT-5")
    # A direct customer session in the same period must not count.
    session = charging.start_session(
        conn, actor=ACTOR, connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]), start_meter_mwh=0, started_at=T0,
    )
    charging.stop_session(conn, rid(session), actor=ACTOR,
                          end_meter_mwh=11_000_000, ended_at=T1)
    december = roaming.settlement_preview(
        conn, rid(partner), date(2026, 12, 1), date(2026, 12, 31))
    assert december["session_count"] == 1
    november = roaming.settlement_preview(
        conn, rid(partner), date(2026, 11, 1), date(2026, 11, 30))
    assert november["session_count"] == 0
    assert november["gross_cents"] == 0
    assert november["net_cents"] == 0
