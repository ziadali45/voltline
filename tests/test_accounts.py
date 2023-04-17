"""Customer status and API key issue/verify/revoke/expire."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from conftest import ACTOR, make

from voltline.domain import accounts, charging
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, list_audit, list_records

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)


def test_issue_shows_secret_once_and_stores_hash_only(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued = accounts.issue_api_key(
        conn, actor=ACTOR, label="fleet-app",
        customer_id=int(network["customer"]["id"]), scopes=("read", "charge"),  # type: ignore[arg-type]
    )
    secret = str(issued["secret"])
    assert secret.startswith("vlk_")
    assert "key_hash" not in issued
    stored = get_record(conn, get_entity("api_key"), int(issued["id"]))  # type: ignore[arg-type]
    assert "key_hash" not in stored
    assert stored["key_prefix"] == secret[:12]
    rows, _ = list_records(conn, get_entity("api_key"))
    assert all("key_hash" not in row for row in rows)
    audit_text = str(list_audit(conn, entity="api_key"))
    assert secret not in audit_text
    raw = conn.execute("SELECT key_hash FROM api_keys").fetchone()[0]
    assert raw != secret and len(raw) == 64
    assert raw not in audit_text


def test_verify_scopes_expiry_and_revoke(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued = accounts.issue_api_key(
        conn, actor=ACTOR, label="app", scopes=("read",),
        expires_at=NOW + timedelta(days=1),
    )
    secret = str(issued["secret"])
    verdict = accounts.verify_api_key(conn, secret, required_scope="read", moment=NOW)
    assert verdict["valid"] is True
    assert verdict["scopes"] == ["read"]
    denied = accounts.verify_api_key(conn, secret, required_scope="admin", moment=NOW)
    assert denied == {"valid": False, "reason": "missing_scope",
                      "api_key_id": issued["id"], "scopes": ["read"]}
    expired = accounts.verify_api_key(
        conn, secret, moment=NOW + timedelta(days=2))
    assert expired["reason"] == "key_expired"
    assert accounts.verify_api_key(conn, "vlk_wrong", moment=NOW)["valid"] is False
    accounts.revoke_api_key(conn, int(issued["id"]), actor=ACTOR)  # type: ignore[arg-type]
    revoked = accounts.verify_api_key(conn, secret, moment=NOW)
    assert revoked["reason"] == "key_revoked"
    with pytest.raises(StateError):
        accounts.revoke_api_key(conn, int(issued["id"]), actor=ACTOR)  # type: ignore[arg-type]


def test_admin_scope_implies_others(conn: sqlite3.Connection) -> None:
    issued = accounts.issue_api_key(conn, actor=ACTOR, label="ops", scopes=("admin",))
    verdict = accounts.verify_api_key(
        conn, str(issued["secret"]), required_scope="charge", moment=NOW)
    assert verdict["valid"] is True


def test_issue_validation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError):
        accounts.issue_api_key(conn, actor=ACTOR, label="x", scopes=("root",))
    with pytest.raises(ValidationError):
        accounts.issue_api_key(conn, actor=ACTOR, label="x", scopes=())
    suspended = make(conn, "customer", status="suspended")
    with pytest.raises(StateError):
        accounts.issue_api_key(conn, actor=ACTOR, label="x",
                               customer_id=int(suspended["id"]))  # type: ignore[arg-type]


def test_expire_sweep(conn: sqlite3.Connection) -> None:
    accounts.issue_api_key(conn, actor=ACTOR, label="old",
                           expires_at=NOW - timedelta(hours=1))
    accounts.issue_api_key(conn, actor=ACTOR, label="fresh",
                           expires_at=NOW + timedelta(days=1))
    accounts.issue_api_key(conn, actor=ACTOR, label="forever")
    result = accounts.expire_api_keys(conn, actor=ACTOR, moment=NOW)
    assert result["expired"] == 1
    rows, _ = list_records(conn, get_entity("api_key"), filters={"status": "expired"})
    assert [row["label"] for row in rows] == ["old"]


def test_customer_status_flow(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    customer_id = int(network["customer"]["id"])  # type: ignore[arg-type]
    suspended = accounts.set_customer_status(conn, customer_id, "suspended", actor=ACTOR)
    assert suspended["status"] == "suspended"
    with pytest.raises(StateError):
        accounts.set_customer_status(conn, customer_id, "suspended", actor=ACTOR)
    active = accounts.set_customer_status(conn, customer_id, "active", actor=ACTOR)
    assert active["status"] == "active"
    with pytest.raises(ValidationError):
        accounts.set_customer_status(conn, customer_id, "bogus", actor=ACTOR)


def test_close_refused_with_active_session(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    charging.start_session(
        conn, actor=ACTOR, connector_id=int(network["connector"]["id"]),  # type: ignore[arg-type]
        tariff_id=int(network["tariff"]["id"]),  # type: ignore[arg-type]
        customer_id=int(network["customer"]["id"]), start_meter_mwh=0, started_at=NOW,  # type: ignore[arg-type]
    )
    with pytest.raises(ConflictError):
        accounts.set_customer_status(
            conn, int(network["customer"]["id"]), "closed", actor=ACTOR)  # type: ignore[arg-type]


def test_key_scopes_helper() -> None:
    assert accounts.key_scopes({"scopes": "read,charge"}) == ["read", "charge"]
