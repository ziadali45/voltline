"""Lost property: approved claims release items."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import lostproperty_ops
from voltline.store import Record, rid


def test_claim_releases_item(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    item = lostproperty_ops.log_item(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        description="blue umbrella",
        found_by="Attendant",
        found_on=date(2026, 12, 3),
    )
    assert str(item["dispose_after"]) == "2027-03-03"
    claim = lostproperty_ops.claim_item(
        conn,
        rid(item),
        actor=ACTOR,
        claimant="Mona",
        proof="name label inside",
        claimed_on=date(2026, 12, 5),
    )
    lostproperty_ops.decide_claim(conn, rid(claim), actor=ACTOR, approved=True)
    status = conn.execute("SELECT status FROM found_items WHERE id = ?", (rid(item),)).fetchone()[
        "status"
    ]
    assert status == "claimed"
    assert (
        refusal_code(
            lambda: lostproperty_ops.claim_item(
                conn,
                rid(item),
                actor=ACTOR,
                claimant="Late",
                proof="photo",
                claimed_on=date(2026, 12, 6),
            )
        )
        == "invalid_state"
    )
    report = lostproperty_ops.lostproperty_report(conn, *DECEMBER)
    assert (report["item_count"], report["claims_by_status"]) == (1, {"approved": 1})


def test_lostproperty_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    item = cli_json(
        db_path,
        "found-item",
        "log",
        "--site-id",
        str(cli_network["site"]),
        "--description",
        "keys",
        "--found-by",
        "Attendant",
        "--found-on",
        "2026-12-03",
    )
    assert item["status"] == "held"
