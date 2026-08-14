"""Connectivity: command lifecycle, outage ledger, configuration."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, at, cli_json, make, run_json, status_of
from voltline.domain import connectivity_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _queued(conn: sqlite3.Connection, network: dict[str, Record],
            kind: str = "reset", **kw: object) -> Record:
    values: dict[str, object] = { "actor": ACTOR, "charge_point_id": rid(network["charge_point"]),
        "kind": kind, "at": at(10, 9), **kw}
    return connectivity_ops.queue_command(conn, **values)  # type: ignore[arg-type]


def _sent(conn: sqlite3.Connection, network: dict[str, Record],
          kind: str = "clear_cache") -> Record:
    command = _queued(conn, network, kind)
    return connectivity_ops.dispatch_command(
        conn, rid(command), actor=ACTOR, at=at(10, 9, 1))


def test_queue_validation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as unknown:
        _queued(conn, network, "self_destruct")
    assert unknown.value.code == "bad_command_kind"
    with pytest.raises(ValidationError) as plugless:
        _queued(conn, network, "remote_start")
    assert plugless.value.code == "command_needs_connector"
    with pytest.raises(ValidationError) as unit_wide:
        _queued(conn, network, "reset",
                connector_id=rid(network["connector"]))
    assert unit_wide.value.code == "command_is_unit_wide"
    with pytest.raises(ValidationError) as impatient:
        _queued(conn, network, "reset", timeout_seconds=4)
    assert impatient.value.code == "bad_command_timeout"
    other_unit = make(conn, "charge_point", site_id=rid(network["site"]),
                      serial="CP-ELSEWHERE")
    with pytest.raises(ValidationError) as elsewhere:
        _queued(conn, network, "unlock_connector",
                connector_id=rid(network["connector"]), charge_point_id=rid(other_unit))
    assert elsewhere.value.code == "connector_elsewhere"


def test_queue_duplicate_and_retired(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first = _queued(conn, network, "change_availability",
                    payload_summary="operative")
    assert first["status"] == "queued" and first["attempts"] == 0
    with pytest.raises(StateError) as duplicate:
        _queued(conn, network, "change_availability")
    assert duplicate.value.code == "command_in_flight"
    retired = make(conn, "charge_point", site_id=rid(network["site"]),
                   serial="CP-RETIRED", status="decommissioned")
    with pytest.raises(StateError) as gone:
        _queued(conn, network, "reset", charge_point_id=rid(retired))
    assert gone.value.code == "unit_decommissioned"


def test_dispatch_needs_online(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    command = _queued(conn, network, "remote_stop",
                      connector_id=rid(network["connector"]))
    conn.execute("UPDATE charge_points SET status = 'offline' WHERE id = ?",
                 (rid(network["charge_point"]),))
    with pytest.raises(StateError) as offline:
        connectivity_ops.dispatch_command(conn, rid(command), actor=ACTOR, at=at(10, 9, 2))
    assert offline.value.code == "unit_not_online"
    assert status_of(conn, "remote_command", rid(command)) == "queued"
    conn.execute("UPDATE charge_points SET status = 'online' WHERE id = ?",
                 (rid(network["charge_point"]),))
    sent = connectivity_ops.dispatch_command(conn, rid(command), actor=ACTOR,
                                             at=at(10, 9, 3))
    assert sent["status"] == "sent" and sent["attempts"] == 1
    assert sent["sent_at"] == "2026-12-10T09:03:00Z"
    with pytest.raises(StateError):
        connectivity_ops.dispatch_command(conn, rid(command), actor=ACTOR, at=at(10, 9, 4))


def test_reset_ack_offline_latency(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    command = _queued(conn, network, "reset")
    connectivity_ops.dispatch_command(conn, rid(command), actor=ACTOR, at=at(10, 9, 1))
    answered = connectivity_ops.acknowledge_command(
        conn, rid(command), actor=ACTOR, accepted=True,
        detail="resetting", at=at(10, 9, 1) + timedelta(milliseconds=2500))
    assert answered["status"] == "acknowledged"
    assert answered["latency_ms"] == 2500
    assert answered["result_detail"] == "resetting"
    assert status_of(conn, "charge_point", rid(network["charge_point"])) == "offline"


def test_rejected_ack_keeps_online(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    command = _sent(conn, network, "clear_cache")
    refused = connectivity_ops.acknowledge_command(
        conn, rid(command), actor=ACTOR, accepted=False,
        detail="cache busy", at=at(10, 9, 2))
    assert refused["status"] == "rejected"
    assert status_of(conn, "charge_point", rid(network["charge_point"])) == "online"
    with pytest.raises(StateError):
        connectivity_ops.acknowledge_command(
            conn, rid(command), actor=ACTOR, accepted=True, at=at(10, 9, 3))


def test_ack_before_dispatch(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    command = _sent(conn, network, "change_availability")
    with pytest.raises(ValidationError) as early:
        connectivity_ops.acknowledge_command(
            conn, rid(command), actor=ACTOR, accepted=True, at=at(10, 8, 59))
    assert early.value.code == "ack_before_dispatch"


def test_cancel_records_grounds(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    command = _queued(conn, network, "unlock_connector",
                      connector_id=rid(network["connector"]))
    with pytest.raises(ValidationError) as blank:
        connectivity_ops.cancel_command(conn, rid(command), actor=ACTOR, reason="  ")
    assert blank.value.code == "blank_cancel_reason"
    cancelled_command = connectivity_ops.cancel_command(
        conn, rid(command), actor=ACTOR, reason="driver returned")
    assert cancelled_command["status"] == "cancelled"
    assert cancelled_command["result_detail"] == "driver returned"
    with pytest.raises(StateError):
        connectivity_ops.cancel_command(conn, rid(command), actor=ACTOR, reason="again")


def test_timeout_sweep(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sent = _sent(conn, network, "clear_cache")
    stale = _queued(conn, network, "change_availability",
                    timeout_seconds=60, at=at(10, 8, 0))
    fresh = _queued(conn, network, "remote_start",
                    connector_id=rid(network["connector"]), timeout_seconds=3600, at=at(10, 9, 30))
    swept = connectivity_ops.timeout_commands(conn, actor=ACTOR,
                                              at=at(10, 9, 10))
    assert swept["timed_out"] == [rid(sent), rid(stale)]
    assert swept["timed_out_count"] == 2 and swept["still_waiting"] == 1
    assert status_of(conn, "remote_command", rid(fresh)) == "queued"
    again = connectivity_ops.timeout_commands(conn, actor=ACTOR,
                                              at=at(10, 9, 11))
    assert again["timed_out"] == []


def _silent_unit(conn: sqlite3.Connection, network: dict[str, Record],
                 serial: str = "CP-SILENT") -> Record:
    return make(conn, "charge_point", site_id=rid(network["site"]),
                serial=serial, status="online",
                last_heartbeat_at="2026-12-10T08:00:00Z")


def test_detect_outages(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    silent = _silent_unit(conn, network)
    never_heard = make(conn, "charge_point", site_id=rid(network["site"]),
                       serial="CP-NEW", status="online")
    detected = connectivity_ops.detect_outages(conn, actor=ACTOR,
                                               stale_minutes=15,
                                               at=at(10, 9, 0))
    assert detected["opened_count"] == 1
    outage_id = detected["outages_opened"][0]  # type: ignore[index]
    assert status_of(conn, "charge_point", rid(silent)) == "offline"
    assert status_of(conn, "charge_point", rid(never_heard)) == "online"
    row = conn.execute("SELECT missed_heartbeats, last_heartbeat_at"
                       " FROM connectivity_outages WHERE id = ?",
                       (outage_id,)).fetchone()
    assert row["missed_heartbeats"] == 12
    assert row["last_heartbeat_at"] == "2026-12-10T08:00:00Z"
    with pytest.raises(ValidationError) as threshold:
        connectivity_ops.detect_outages(conn, actor=ACTOR, stale_minutes=0,
                                        at=at(10, 9, 5))
    assert threshold.value.code == "bad_stale_minutes"


def test_outage_escalation_hour(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _silent_unit(conn, network, "CP-ESCALATE")
    detected = connectivity_ops.detect_outages(conn, actor=ACTOR, at=at(10, 9))
    outage_id = detected["outages_opened"][0]  # type: ignore[index]
    with pytest.raises(StateError) as young:
        connectivity_ops.escalate_outage(conn, outage_id, actor=ACTOR, at=at(10, 9, 30))
    assert young.value.code == "outage_too_young"
    escalated = connectivity_ops.escalate_outage(conn, outage_id, actor=ACTOR,
                                                 at=at(10, 10, 1))
    assert escalated["status"] == "escalated"
    assert escalated["escalated_at"] == "2026-12-10T10:01:00Z"
    with pytest.raises(StateError, match="escalate"):
        connectivity_ops.escalate_outage(conn, outage_id, actor=ACTOR, at=at(10, 11))


def test_restore_closes_outage(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    silent = _silent_unit(conn, network, "CP-RESTORE")
    connectivity_ops.detect_outages(conn, actor=ACTOR, at=at(10, 9))
    with pytest.raises(ValidationError) as cause:
        connectivity_ops.restore_connectivity(
            conn, rid(silent), actor=ACTOR, cause="act_of_god", at=at(10, 12))
    assert cause.value.code == "bad_outage_cause"
    closed = connectivity_ops.restore_connectivity(
        conn, rid(silent), actor=ACTOR, cause="network", at=at(10, 12, 30))
    assert closed["status"] == "restored" and closed["cause"] == "network"
    assert closed["duration_seconds"] == 3 * 3600 + 1800
    assert status_of(conn, "charge_point", rid(silent)) == "online"
    with pytest.raises(StateError) as none_open:
        connectivity_ops.restore_connectivity(conn, rid(silent), actor=ACTOR, at=at(10, 13))
    assert none_open.value.code == "no_open_outage"


def test_open_outages_list(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _silent_unit(conn, network, "CP-LISTED")
    connectivity_ops.detect_outages(conn, actor=ACTOR, at=at(10, 9))
    listed = connectivity_ops.open_outages(conn, at=at(10, 11, 30))
    assert listed["open_count"] == 1
    entry = listed["outages"][0]  # type: ignore[index]
    assert entry["serial"] == "CP-LISTED" and entry["age_minutes"] == 150
    assert entry["missed_heartbeats"] == 12
    filtered = connectivity_ops.open_outages(conn, at=at(10, 11, 30),
                                             min_minutes=200)
    assert filtered["open_count"] == 0
    with pytest.raises(ValidationError) as negative:
        connectivity_ops.open_outages(conn, at=at(10, 12), min_minutes=-1)
    assert negative.value.code == "bad_min_minutes"


def _config(conn: sqlite3.Connection, network: dict[str, Record],
            key: str = "HeartbeatInterval", value: str = "60") -> Record:
    return connectivity_ops.set_configuration(
        conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
        config_key=key, value=value, at=at(10, 9))


def test_config_value_shapes(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as readonly:
        _config(conn, network, "NumberOfConnectors", "2")
    assert readonly.value.code == "config_read_only"
    with pytest.raises(ValidationError) as unknown:
        _config(conn, network, "TurboMode", "on")
    assert unknown.value.code == "unknown_config_key"
    with pytest.raises(ValidationError) as words:
        _config(conn, network, "HeartbeatInterval", "often")
    assert words.value.code == "bad_config_value"
    with pytest.raises(ValidationError) as range_:
        _config(conn, network, "HeartbeatInterval", "5")
    assert range_.value.code == "bad_config_value"
    with pytest.raises(ValidationError) as boolean:
        _config(conn, network, "LocalAuthorizeOffline", "yes")
    assert boolean.value.code == "bad_config_value"
    normalised = _config(conn, network, "LocalAuthorizeOffline", "TRUE")
    assert normalised["requested_value"] == "true"
    assert normalised["status"] == "pending"


def test_config_supersession(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first = _config(conn, network, value="60")
    connectivity_ops.confirm_configuration(conn, rid(first), actor=ACTOR,
                                           accepted=True, at=at(10, 9, 5))
    second = _config(conn, network, value="120")
    assert second["previous_value"] == "60"
    third = _config(conn, network, value="180")
    assert status_of(conn, "charger_configuration", rid(second)) \
        == "superseded"
    current = connectivity_ops.current_configuration(
        conn, rid(network["charge_point"]))
    assert current["applied"] == {"HeartbeatInterval": "60"}
    assert current["pending"] == {"HeartbeatInterval": "180"}
    assert "HeartbeatInterval" in current["managed_keys"]  # type: ignore[operator]
    connectivity_ops.confirm_configuration(conn, rid(third), actor=ACTOR,
                                           accepted=True, at=at(10, 9, 10))
    settled = connectivity_ops.current_configuration(
        conn, rid(network["charge_point"]))
    assert settled["applied"] == {"HeartbeatInterval": "180"}
    assert settled["pending"] == {}


def test_config_rejection_grounds(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    request = _config(conn, network, "ConnectionTimeOut", "30")
    with pytest.raises(ValidationError) as blank:
        connectivity_ops.confirm_configuration(
            conn, rid(request), actor=ACTOR, accepted=False, at=at(10, 9, 5))
    assert blank.value.code == "blank_config_rejection"
    rejected = connectivity_ops.confirm_configuration(
        conn, rid(request), actor=ACTOR, accepted=False,
        reason="firmware too old", at=at(10, 9, 6))
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "firmware too old"
    with pytest.raises(StateError, match="confirm"):
        connectivity_ops.confirm_configuration(
            conn, rid(request), actor=ACTOR, accepted=True, at=at(10, 9, 7))


def test_connectivity_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    answered = _sent(conn, network, "clear_cache")
    connectivity_ops.acknowledge_command(conn, rid(answered), actor=ACTOR,
                                         accepted=True, at=at(10, 9, 2))
    _queued(conn, network, "change_availability", at=at(11, 9))
    silent = _silent_unit(conn, network, "CP-REPORT")
    connectivity_ops.detect_outages(conn, actor=ACTOR, at=at(10, 9))
    connectivity_ops.restore_connectivity(conn, rid(silent), actor=ACTOR,
                                          cause="power", at=at(10, 10))
    report = connectivity_ops.connectivity_report( conn, *DECEMBER)
    assert report["commands"] == 2
    assert report["commands_by_status"] == {"acknowledged": 1, "queued": 1}
    assert report["acknowledgement_permille"] == 500
    assert report["average_latency_ms"] == 60_000
    assert report["outages"] == 1 and report["restored_outages"] == 1
    assert report["total_outage_seconds"] == 3600
    assert report["outages_by_cause"] == {"power": 1}
    empty = connectivity_ops.connectivity_report(
        conn, date(2026, 11, 1), date(2026, 11, 30))
    assert empty["commands"] == 0 and empty["average_latency_ms"] is None
    assert empty["average_outage_seconds"] is None


def test_connectivity_cli_round_trip(db_path: Path,
                                     cli_network: dict[str, int]) -> None:
    queued = cli_json(db_path, "remote-command", "queue",
                      "--charge-point-id", "1", "--kind", "clear_cache",
                      "--at", "2026-12-10T09:00:00Z")
    assert queued["status"] == "queued"
    dispatched = cli_json(db_path, "remote-command", "dispatch",
                          str(queued["id"]), "--at", "2026-12-10T09:01:00Z")
    assert dispatched["status"] == "sent"
    answered = cli_json(db_path, "remote-command", "acknowledge",
                        str(queued["id"]), "--accepted", "true",
                        "--at", "2026-12-10T09:01:30Z")
    assert answered["latency_ms"] == 30_000
    requested = cli_json(db_path, "charger-configuration", "set",
                         "--charge-point-id", "1",
                         "--config-key", "HeartbeatInterval",
                         "--value", "90", "--at", "2026-12-10T09:02:00Z")
    confirmed = cli_json(db_path, "charger-configuration", "confirm",
                         str(requested["id"]), "--accepted", "true",
                         "--at", "2026-12-10T09:03:00Z")
    assert confirmed["status"] == "applied"
    current = cli_json(db_path, "charge-point", "configuration", "1")
    assert current["applied"] == {"HeartbeatInterval": "90"}
    report = cli_json(db_path, "remote-command", "report",
                      "--from", "2026-12-01", "--to", "2026-12-31")
    assert report["commands"] == 1


def test_connectivity_trend_empty_estate(conn: sqlite3.Connection) -> None:
    connectivity_trend = connectivity_ops.connectivity_trend(conn, *DECEMBER)
    assert connectivity_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert connectivity_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert connectivity_trend["period_days"] == 31
    assert connectivity_trend["commands_current"] == 0
    assert connectivity_trend["commands_delta"] == 0
    assert connectivity_trend["acknowledgement_permille_current"] == 0
    assert connectivity_trend["acknowledgement_permille_delta"] == 0
    assert connectivity_trend["outages_current"] == 0
    assert connectivity_trend["outages_delta"] == 0
    assert connectivity_trend["metrics_up"] == 0
    assert connectivity_trend["metrics_down"] == 0
    assert connectivity_trend["metrics_flat"] == 5


def test_connectivity_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as connectivity_trend_refusal:
        connectivity_ops.connectivity_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert connectivity_trend_refusal.value.code == "bad_period"


def test_connectivity_trend_cli(db_path: Path) -> None:
    connectivity_trend_code, connectivity_trend_payload, connectivity_trend_err = run_json(
        db_path, "remote-command", "trend", "--from", "2026-12-01", "--to", "2026-12-31")
    assert connectivity_trend_code == 0, connectivity_trend_err
    assert isinstance(connectivity_trend_payload, dict)
    assert connectivity_trend_payload["period_days"] == 31
    assert connectivity_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert connectivity_trend_payload["metrics_flat"] == 5
