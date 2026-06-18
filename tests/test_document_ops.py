"""Documents: one current version at a time."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json, refusal_code
from voltline.domain import document_ops
from voltline.store import rid


def test_version_supersession(conn: sqlite3.Connection) -> None:
    document = document_ops.register_document(
        conn, actor=ACTOR, title="Safety policy", kind="policy",
        owner="Ops", review_due_on=date(2027, 6, 1))
    first = document_ops.add_version(
        conn, rid(document), actor=ACTOR, storage_ref="docs/v1.pdf",
        checksum="aaa")
    document_ops.approve_version(
        conn, rid(first), actor=ACTOR, approved_on=date(2026, 12, 1))
    second = document_ops.add_version(
        conn, rid(document), actor=ACTOR, storage_ref="docs/v2.pdf",
        checksum="bbb")
    assert second["version"] == 2
    document_ops.approve_version(
        conn, rid(second), actor=ACTOR, approved_on=date(2026, 12, 20))
    current = conn.execute(
        "SELECT status, current_version FROM document_records"
        " WHERE id = ?", (rid(document),)).fetchone()
    assert current["current_version"] == 2
    approved = conn.execute(
        "SELECT COUNT(*) AS n FROM document_versions"
        " WHERE status = 'approved'").fetchone()["n"]
    assert approved == 1
    due = document_ops.reviews_due(conn, date(2027, 5, 15),
                                   within_days=30)
    assert due["document_count"] == 1
    assert refusal_code(lambda: document_ops.approve_version(
        conn, rid(second), actor=ACTOR, approved_on=date(2026, 12, 21))
    ) == "invalid_state"
    assert refusal_code(lambda: document_ops.add_version(
        conn, rid(document), actor=ACTOR, storage_ref="docs/v3.pdf",
        checksum="  ")) == "blank_checksum"


def test_document_cli(db_path: Path) -> None:
    document = cli_json(
        db_path, "document-record", "register", "--title",
        "Manual", "--kind", "manual", "--owner", "Ops",
        "--review-due-on", "2027-06-01")
    assert document["status"] == "draft"
