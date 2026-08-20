"""Uniform: stock moves with issues and returns."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import uniform_ops
from voltline.errors import StateError
from voltline.store import rid


def test_stock_issue_return(conn: sqlite3.Connection) -> None:
    item = uniform_ops.stock_item(conn, actor=ACTOR, kind="helmet", size="M", quantity=2)
    topped = uniform_ops.stock_item(conn, actor=ACTOR, kind="helmet", size="M", quantity=3)
    assert topped["stock"] == 5
    issue = uniform_ops.issue_ppe(
        conn, rid(item), actor=ACTOR, staff_name="Sam", issued_on=date(2026, 12, 2)
    )
    stock = conn.execute("SELECT stock FROM ppe_items WHERE id = ?", (rid(item),)).fetchone()[
        "stock"
    ]
    assert stock == 4
    uniform_ops.return_ppe(conn, rid(issue), actor=ACTOR, returned_on=date(2026, 12, 20))
    stock = conn.execute("SELECT stock FROM ppe_items WHERE id = ?", (rid(item),)).fetchone()[
        "stock"
    ]
    assert stock == 5
    report = uniform_ops.uniform_report(conn, *DECEMBER)
    assert report["stock_total"] == 5
    assert report["issue_count"] == 1


def test_failed_inspection_replaces(conn: sqlite3.Connection) -> None:
    item = uniform_ops.stock_item(conn, actor=ACTOR, kind="gloves", size="L", quantity=1)
    issue = uniform_ops.issue_ppe(
        conn, rid(item), actor=ACTOR, staff_name="Nina", issued_on=date(2026, 12, 2)
    )
    with pytest.raises(StateError) as empty:
        uniform_ops.issue_ppe(
            conn, rid(item), actor=ACTOR, staff_name="Omar", issued_on=date(2026, 12, 3)
        )
    assert empty.value.code == "out_of_stock"
    inspection = uniform_ops.inspect_ppe(
        conn,
        rid(issue),
        actor=ACTOR,
        inspector="Safety",
        inspected_on=date(2026, 12, 10),
        passed=False,
        notes="torn cuff",
    )
    assert inspection["status"] == "failed"
    status = conn.execute("SELECT status FROM ppe_issues WHERE id = ?", (rid(issue),)).fetchone()[
        "status"
    ]
    assert status == "replaced"


def test_uniform_cli(db_path: Path) -> None:
    item = cli_json(
        db_path, "ppe-item", "stock", "--kind", "boots", "--size", "43", "--quantity", "4"
    )
    assert item["stock"] == 4
    issue = cli_json(
        db_path,
        "ppe-item",
        "issue",
        str(item["id"]),
        "--staff-name",
        "Sam",
        "--issued-on",
        "2026-12-02",
    )
    assert issue["status"] == "issued"


def test_expired_stock(conn: sqlite3.Connection) -> None:
    uniform_ops.stock_item(
        conn, actor=ACTOR, kind="helmet", size="S", quantity=2, expires_on=date(2026, 11, 30)
    )
    uniform_ops.stock_item(
        conn, actor=ACTOR, kind="boots", size="42", quantity=3, expires_on=date(2027, 6, 30)
    )
    expired = uniform_ops.expired_stock(conn, date(2026, 12, 15))
    assert expired["expired_units"] == 2
