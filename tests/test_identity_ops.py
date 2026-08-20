"""Identity: approval needs a document and expires after a year."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import identity_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _check(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    return identity_ops.submit_check(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        document_kind="driving_licence",
        document_ref="DL-1234",
        submitted_on=date(2026, 12, 1),
    )


def test_approval_and_expiry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    check = _check(conn, network)
    with pytest.raises(StateError) as duplicate:
        _check(conn, network)
    assert duplicate.value.code == "check_pending"
    with pytest.raises(StateError) as no_document:
        identity_ops.review_check(
            conn, rid(check), actor=ACTOR, reviewer="Mina", reviewed_on=date(2026, 12, 2)
        )
    assert no_document.value.code == "no_document"
    identity_ops.attach_document(
        conn,
        rid(check),
        actor=ACTOR,
        storage_ref="docs/dl-1234.jpg",
        checksum="abc123",
        uploaded_on=date(2026, 12, 1),
    )
    review = identity_ops.review_check(
        conn, rid(check), actor=ACTOR, reviewer="Mina", reviewed_on=date(2026, 12, 2)
    )
    assert review["status"] == "approved"
    view = identity_ops.customer_verification(conn, rid(network["customer"]), date(2027, 6, 1))
    assert view["verified"] is True
    assert view["expires_on"] == "2027-12-02"
    swept = identity_ops.sweep_expired_checks(conn, actor=ACTOR, today=date(2027, 12, 3))
    assert swept["expired"] == 1
    view = identity_ops.customer_verification(conn, rid(network["customer"]), date(2027, 12, 3))
    assert view["verified"] is False


def test_rejection_and_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    check = _check(conn, network)
    identity_ops.attach_document(
        conn,
        rid(check),
        actor=ACTOR,
        storage_ref="docs/dl-1234.jpg",
        checksum="abc123",
        uploaded_on=date(2026, 12, 1),
    )
    review = identity_ops.review_check(
        conn,
        rid(check),
        actor=ACTOR,
        reviewer="Mina",
        reviewed_on=date(2026, 12, 2),
        approved=False,
        notes="Document image unreadable",
    )
    assert review["status"] == "rejected"
    report = identity_ops.identity_report(conn, *DECEMBER)
    assert report["approval_permille"] == 0
    assert report["by_document_kind"] == {"driving_licence": 1}


def test_identity_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    check = cli_json(
        db_path,
        "identity-check",
        "submit",
        "--customer-id",
        "1",
        "--document-kind",
        "passport",
        "--document-ref",
        "P-999",
        "--submitted-on",
        "2026-12-01",
    )
    check_id = str(check["id"])
    cli_json(
        db_path,
        "identity-check",
        "attach",
        check_id,
        "--storage-ref",
        "docs/p-999.jpg",
        "--checksum",
        "abc123",
        "--uploaded-on",
        "2026-12-01",
    )
    review = cli_json(
        db_path,
        "identity-check",
        "review",
        check_id,
        "--reviewer",
        "Mina",
        "--reviewed-on",
        "2026-12-02",
    )
    assert review["status"] == "approved"
    view = cli_json(db_path, "customer", "verification", "1", "--today", "2027-06-01")
    assert view["verified"] is True


def test_identity_guards_and_expiring(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as kind:
        identity_ops.submit_check(
            conn,
            actor=ACTOR,
            customer_id=rid(network["customer"]),
            document_kind="library_card",
            document_ref="L-1",
            submitted_on=date(2026, 12, 1),
        )
    assert kind.value.code == "bad_document_kind"
    check = _check(conn, network)
    identity_ops.attach_document(
        conn,
        rid(check),
        actor=ACTOR,
        storage_ref="docs/dl.jpg",
        checksum="abc",
        uploaded_on=date(2026, 12, 1),
    )
    identity_ops.review_check(
        conn, rid(check), actor=ACTOR, reviewer="Mina", reviewed_on=date(2026, 12, 2)
    )
    expiring = identity_ops.checks_expiring(conn, date(2027, 11, 15), within_days=30)
    assert expiring["check_count"] == 1
