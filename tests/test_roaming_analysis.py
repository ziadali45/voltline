"""Roaming analysis reports against seeded partners."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import DEC, completed_session, make
from voltline.domain import roaming_analysis
from voltline.errors import ValidationError
from voltline.store import Record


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
