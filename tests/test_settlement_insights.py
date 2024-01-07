"""Settlement insight reports against seeded settlements."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import ACTOR, DEC, make
from voltline.domain import roaming, settlement_insights
from voltline.store import Record, rid


def test_settlement_period_length_bands(
        network: dict[str, Record], conn: sqlite3.Connection) -> None:
    slen_periods = ((date(2026, 12, 1), date(2026, 12, 7)),
                    (date(2026, 12, 1), date(2026, 12, 31)),
                    (date(2026, 12, 1), date(2026, 12, 31)),
                    (date(2026, 12, 1), date(2027, 1, 31)))
    for slen_index, (slen_from, slen_to) in enumerate(slen_periods):
        slen_partner = make(conn, "roaming_partner", name=f"Length Partner {slen_index}",
                            code=f"LEN{slen_index}")
        roaming.generate_settlement(conn, actor=ACTOR, partner_id=rid(slen_partner),
                                    period_start=slen_from, period_end=slen_to)
    slen_report = settlement_insights.period_length_bands(conn, *DEC)
    slen_by_band = {row["band"]: row for row in slen_report["bands"]}
    assert slen_by_band["weekly"]["settlements"] == 1
    assert slen_by_band["weekly"]["average_days_milli"] == 7_000
    assert slen_by_band["fortnightly"]["settlements"] == 0
    assert slen_by_band["monthly"]["settlements"] == 2
    assert slen_by_band["monthly"]["partners"] == 2
    assert slen_by_band["monthly"]["share_permille"] == 500
    assert slen_by_band["extended"]["average_days_milli"] == 62_000
    assert slen_report["dominant_band"] == "monthly"
    assert slen_report["settlements"] == 4
    assert slen_report["open_settlements"] == 4
