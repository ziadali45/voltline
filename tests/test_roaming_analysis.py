"""Roaming analysis reports against seeded partners."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, DEC, completed_session, make
from voltline.domain import roaming, roaming_analysis, roaming_exposure
from voltline.errors import ValidationError
from voltline.store import Record, rid


def test_commission_yield(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    yielding = make(conn, "roaming_partner", commission_bps=1000)
    completed_session(conn, network, day=3, partner=yielding, external_id="Y-1")
    make(conn, "roaming_partner", status="suspended")
    report = roaming_analysis.commission_yield(conn, *DEC)
    lead = report["partners"][0]
    assert (lead["gross_cents"], lead["commission_cents"]) == (950, 95)
    assert lead["net_cents"] == 855 and lead["gross_share_permille"] == 1000
    assert report["partners"][1]["partner_status"] == "suspended"
    assert report["net_cents"] == 855 and report["partner_total"] == 2
    with pytest.raises(ValidationError):
        roaming_analysis.commission_yield(conn, *DEC, limit=228)


def test_settlement_cycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cycling = make(conn, "roaming_partner")
    completed_session(conn, network, day=2, partner=cycling, external_id="C-1")
    roaming.generate_settlement(conn, actor=ACTOR, partner_id=rid(cycling),
                                period_start=date(2026, 12, 1),
                                period_end=date(2026, 12, 31), due_days=30)
    report = roaming_analysis.settlement_cycle(conn)
    draft = report["statuses"][0]
    assert draft["status"] == "draft" and draft["settlements"] == 1
    assert (draft["gross_cents"], draft["net_cents"]) == (950, 855)
    assert draft["average_terms_milli_days"] == 30_000
    assert draft["net_share_permille"] == 1000
    assert report["without_due_date"] == 0


def test_partner_session_quality(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    quality_partner = make(conn, "roaming_partner")
    completed_session(conn, network, day=14, partner=quality_partner,
                      external_id="Q-1")
    completed_session(conn, network, day=15, partner=quality_partner,
                      external_id="Q-2")
    report = roaming_analysis.partner_session_quality(conn, *DEC)
    quality_lead = report["partners"][0]
    assert (quality_lead["started"], quality_lead["completed"]) == (2, 2)
    assert quality_lead["completion_permille"] == 1000
    assert quality_lead["average_energy_milli_mwh"] == 20_000_000_000
    assert report["missing_external_id"] == 0


def test_partner_concentration(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    big_partner = make(conn, "roaming_partner")
    small_partner = make(conn, "roaming_partner")
    completed_session(conn, network, day=16, partner=big_partner, external_id="B-1")
    completed_session(conn, network, day=17, partner=big_partner, external_id="B-2")
    completed_session(conn, network, day=18, partner=small_partner, external_id="B-3")
    report = roaming_exposure.partner_concentration(conn, *DEC)
    assert report["gross_cents"] == 2850
    assert report["top_partner_share_permille"] == 667
    assert report["top_three_share_permille"] == 1000
    assert report["concentration_index_permille"] == 667 * 667 // 1000 + 333 * 333 // 1000
    assert report["partner_total"] == 2


def test_settlement_exposure(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    exposed = make(conn, "roaming_partner")
    completed_session(conn, network, day=19, partner=exposed, external_id="E-1")
    exposed_settlement = roaming.generate_settlement(
        conn, actor=ACTOR, partner_id=rid(exposed),
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31))
    draft_only = roaming_exposure.settlement_exposure(conn, date(2027, 3, 1))
    assert draft_only["open_net_cents"] == 0
    assert draft_only["draft_net_cents"] == 855
    roaming.set_settlement_status(conn, rid(exposed_settlement), "issued",
                                  actor=ACTOR)
    report = roaming_exposure.settlement_exposure(conn, date(2027, 3, 1))
    assert report["open_net_cents"] == 855
    assert report["overdue_net_cents"] == 855
    assert report["partners"][0]["overdue_share_permille"] == 1000
    assert report["partners"][0]["oldest_due_on"] == "2027-01-30"
