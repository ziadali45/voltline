"""Swap: pack lifecycle and station throughput."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import swap_ops
from voltline.store import Record, rid


def test_swap_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    pack = swap_ops.register_pack(
        conn, actor=ACTOR, site_id=rid(network["site"]), pack_code="P1", health_permille=950
    )
    swap = swap_ops.perform_swap(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        site_id=rid(network["site"]),
        duration_minutes=6,
        swapped_on=date(2026, 12, 10),
    )
    assert swap["fee_cents"] == 1_500
    retired = swap_ops.recharge_pack(conn, rid(pack), actor=ACTOR, health_permille=650)
    assert retired["status"] == "retired"
    report = swap_ops.swap_report(conn, *DECEMBER)
    assert report["mean_duration_minutes"] == 6
    assert (report["swap_count"], report["fee_cents"]) == (1, 1_500)
    assert report["charged_permille"] == 0
    assert (
        refusal_code(
            lambda: swap_ops.register_pack(
                conn, actor=ACTOR, site_id=rid(network["site"]), pack_code="P1", health_permille=900
            )
        )
        == "pack_code_taken"
    )
    assert (
        refusal_code(
            lambda: swap_ops.perform_swap(
                conn,
                actor=ACTOR,
                customer_id=rid(network["customer"]),
                site_id=rid(network["site"]),
                duration_minutes=4,
                swapped_on=date(2026, 12, 11),
            )
        )
        == "no_charged_pack"
    )


def test_swap_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    pack = cli_json(
        db_path,
        "swap-pack",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--pack-code",
        "P1",
        "--health-permille",
        "900",
    )
    assert pack["status"] == "charged"
