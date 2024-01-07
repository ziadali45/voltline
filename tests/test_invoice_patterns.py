"""Invoice pattern reports against seeded invoices."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, issued_invoice, make
from voltline.domain import invoice_patterns
from voltline.store import Record


def test_invoice_period_length_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    issued_invoice(conn, network, day=5, period=(date(2026, 12, 1), date(2026, 12, 7)))
    issued_invoice(conn, network, day=10)
    plen_second = make(conn, "customer")
    issued_invoice(conn, network, customer=plen_second, day=15)
    plen_third = make(conn, "customer")
    issued_invoice(conn, network, customer=plen_third, day=12,
                   period=(date(2026, 12, 1), date(2027, 1, 31)))
    plen_report = invoice_patterns.period_length_bands(conn, *DEC)
    plen_by_band = {row["band"]: row for row in plen_report["bands"]}
    assert plen_by_band["weekly"]["invoices"] == 1
    assert plen_by_band["weekly"]["average_days_milli"] == 7_000
    assert plen_by_band["fortnightly"]["invoices"] == 0
    assert plen_by_band["monthly"]["invoices"] == 2
    assert plen_by_band["monthly"]["customers"] == 2
    assert plen_by_band["monthly"]["share_permille"] == 500
    assert plen_by_band["extended"]["average_days_milli"] == 62_000
    assert plen_report["dominant_band"] == "monthly"
    assert plen_report["invoices"] == 4
    assert plen_report["outstanding_cents"] == 3800
