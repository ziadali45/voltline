"""Concurrency: immediate transactions serialise competing writers.

Two connections race to book the same connector window and to start a
session on the same connector. Because check-then-write runs inside
``BEGIN IMMEDIATE``, exactly one wins and the loser gets a typed
conflict/state error — never a double booking or a corrupted state.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from conftest import ACTOR, make, open_db
from voltline.domain import charging, reservations
from voltline.errors import ConflictError, StateError, VoltlineError
from voltline.store import Record, rid, transaction
from voltline.timeutil import UTC

START = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
END = datetime(2026, 12, 25, 13, 0, tzinfo=UTC)


def _seeded_db(tmp_path: Path) -> tuple[Path, dict[str, Record]]:
    path = tmp_path / "race.db"
    with open_db(path) as conn:
        return path, _seed_race(conn)


def _seed_race(conn: sqlite3.Connection) -> dict[str, Record]:
    site = make(conn, "site")
    charge_point = make(conn, "charge_point", site_id=site["id"])
    connector = make(conn, "connector", charge_point_id=charge_point["id"], label="A")
    tariff = make(conn, "tariff")
    customer = make(conn, "customer")
    race_customer = make(conn, "customer")
    return {
        "site": site,
        "charge_point": charge_point,
        "connector": connector,
        "tariff": tariff,
        "customer": customer,
        "other": race_customer,
    }


def test_concurrent_booking_exactly_one_wins(tmp_path: Path) -> None:
    path, seed = _seeded_db(tmp_path)
    results: list[str] = []
    barrier = threading.Barrier(2)

    def book(customer: Record) -> None:
        with open_db(path, initialise_db=False) as conn:
            try:
                barrier.wait(timeout=10)
                reservations.book_reservation(
                    conn,
                    actor=ACTOR,
                    connector_id=rid(seed["connector"]),
                    customer_id=rid(customer),
                    starts_at=START,
                    ends_at=END,
                )
                results.append("booked")
            except ConflictError:
                results.append("conflict")

    threads = [
        threading.Thread(target=book, args=(seed["customer"],)),
        threading.Thread(target=book, args=(seed["other"],)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results) == ["booked", "conflict"]
    with open_db(path, initialise_db=False) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM reservations WHERE status = 'booked'"
        ).fetchone()[0]
    assert count == 1


def test_concurrent_session_start_exactly_one_wins(tmp_path: Path) -> None:
    path, seed = _seeded_db(tmp_path)
    results: list[str] = []
    barrier = threading.Barrier(2)

    def start(customer: Record) -> None:
        with open_db(path, initialise_db=False) as conn:
            try:
                barrier.wait(timeout=10)
                charging.start_session(
                    conn,
                    actor=ACTOR,
                    connector_id=rid(seed["connector"]),
                    tariff_id=rid(seed["tariff"]),
                    customer_id=rid(customer),
                    start_meter_mwh=0,
                    started_at=START,
                )
                results.append("started")
            except (StateError, ConflictError):
                results.append("refused")

    threads = [
        threading.Thread(target=start, args=(seed["customer"],)),
        threading.Thread(target=start, args=(seed["other"],)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results) == ["refused", "started"]
    with open_db(path, initialise_db=False) as conn:
        active = conn.execute("SELECT COUNT(*) FROM sessions WHERE status = 'active'").fetchone()[0]
    assert active == 1


def test_write_lock_contention_waits_then_succeeds(tmp_path: Path) -> None:
    path, _seed = _seeded_db(tmp_path)
    with (
        open_db(path, initialise_db=False) as holder,
        open_db(path, initialise_db=False) as contender,
    ):
        _lock_contention(holder, contender)


def _lock_contention(holder: sqlite3.Connection, contender: sqlite3.Connection) -> None:
    contender.execute("PRAGMA busy_timeout = 200")
    with transaction(holder):
        # Holder owns the write lock; a second BEGIN IMMEDIATE must wait
        # and then fail with a lock error rather than interleaving.
        try:
            with transaction(contender):
                raise AssertionError("contender should not enter")
        except sqlite3.OperationalError as exc:
            assert "locked" in str(exc)
    # After release the contender proceeds normally.
    with transaction(contender):
        pass


def _crash() -> None:
    raise VoltlineError("simulated crash mid-write")


def test_failed_transaction_rolls_back_everything(tmp_path: Path) -> None:
    path, _seed = _seeded_db(tmp_path)
    with open_db(path, initialise_db=False) as conn:
        try:
            with transaction(conn):
                make(conn, "site", code="ROLLBACK-ME")
                _crash()
        except VoltlineError:
            pass
        rows = conn.execute("SELECT COUNT(*) FROM sites WHERE code = 'ROLLBACK-ME'").fetchone()[0]
        assert rows == 0
        audit = conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE after_json LIKE '%ROLLBACK-ME%'"
        ).fetchone()[0]
        assert audit == 0
