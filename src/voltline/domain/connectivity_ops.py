"""Connectivity operations: remote commands and outage recovery.

Dispatch is a two-step truth: queueing records intent, sending
requires the charger to be online, and only an acknowledgement
inside the timeout window proves the command landed. A reset
that is acknowledged takes the unit offline until its next
heartbeat, because that is what the hardware actually does.
Outages are detected from heartbeat silence, escalated when
they outlast an hour, and closed with a cause and a duration
so reliability reporting rests on dated rows, not memory.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import (
    apply,
    apply_many,
    as_int,
    as_opt_str,
    as_str,
    checked_period,
    insert,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_total,
)
from voltline.domain.family import load_in_status, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.specs_connectivity import COMMAND_KINDS, OUTAGE_CAUSES
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, resolve_moment

# Commands that act on one plug and are meaningless without it.
_CONNECTOR_COMMANDS = ("remote_start", "remote_stop", "unlock_connector")
# Commands that act on the whole unit; a connector would mislead.
_UNIT_COMMANDS = ("reset", "clear_cache", "change_availability")


def queue_command(conn: sqlite3.Connection, *, actor: str,
                  charge_point_id: int, kind: str,
                  connector_id: int | None = None, payload_summary: str | None = None,
                  timeout_seconds: int = 120, at: datetime | None = None) -> Record:
    """Queue a remote command for a charge point."""
    require_choice(kind, COMMAND_KINDS, "remote command", code="bad_command_kind")
    refuse_when(not (5 <= timeout_seconds <= 3600),
                f"command timeout {timeout_seconds}s sits outside 5..3600",
                code="bad_command_timeout", error=ValidationError)
    if kind in _CONNECTOR_COMMANDS and connector_id is None:
        raise ValidationError(f"{kind} acts on one plug; name its connector",
                              code="command_needs_connector")
    if kind in _UNIT_COMMANDS and connector_id is not None:
        raise ValidationError(f"{kind} acts on the whole unit, not a plug",
                              code="command_is_unit_wide")
    queued_at = resolve_moment(at)
    with transaction(conn):
        unit = load(conn, "charge_point", charge_point_id)
        refuse_when(as_str(unit, "status") == "decommissioned",
                    f"charge point {charge_point_id} is decommissioned; commands cannot reach it",
                    code="unit_decommissioned")
        if connector_id is not None:
            plug = load(conn, "connector", connector_id)
            if as_int(plug, "charge_point_id") != charge_point_id:
                raise ValidationError(
                    f"connector {connector_id} belongs to charge point "
                    f"{plug['charge_point_id']}, not {charge_point_id}",
                    code="connector_elsewhere")
        duplicate = conn.execute(
            "SELECT id FROM remote_commands WHERE charge_point_id = ?"
            " AND kind = ? AND status IN ('queued', 'sent')",
            (charge_point_id, kind)).fetchone()
        if duplicate is not None:
            raise StateError(f"a {kind} command is already in flight as "
                             f"command {duplicate['id']}",
                             code="command_in_flight")
        return insert(conn, "remote_command", actor,
                      charge_point_id=charge_point_id,
                      connector_id=connector_id, kind=kind, status="queued",
                      requested_at=format_ts(queued_at),
                      timeout_seconds=timeout_seconds,
                      payload_summary=payload_summary)


def dispatch_command(conn: sqlite3.Connection, command_id: int, *, actor: str,
                     at: datetime | None = None) -> Record:
    """Send a queued command; the charger must be online to hear it."""
    sent_at = resolve_moment(at)
    with transaction(conn):
        command = load_in_status(conn, "remote_command", command_id, ("queued",),
                                 f"cannot dispatch remote_command {command_id} while it"
                                 " is" " {status} (allowed: queued)", code="invalid_state")
        unit = load(conn, "charge_point", as_int(command, "charge_point_id"))
        if as_str(unit, "status") != "online":
            raise StateError(f"charge point {unit['id']} is "
                             f"{unit['status']}; a {command['kind']} command "
                             "waits in the queue", code="unit_not_online")
        return apply(conn, "remote_command", command_id, actor,
                     status="sent", sent_at=format_ts(sent_at),
                     attempts=as_int(command, "attempts") + 1)

def acknowledge_command(conn: sqlite3.Connection, command_id: int, *,
                        actor: str, accepted: bool,
                        detail: str | None = None, at: datetime | None = None) -> Record:
    """Record the charger's answer, with dispatch latency measured."""
    answered_at = resolve_moment(at)
    with transaction(conn):
        answered = load_in_status(conn, "remote_command", command_id, ("sent",),
                                  f"cannot acknowledge remote_command {command_id} while it"
                                  " is" " {status} (allowed: sent)", code="invalid_state")
        sent_text = as_opt_str(answered, "sent_at")
        if sent_text is None:
            raise StateError(f"command {command_id} is sent without a "
                             "dispatch stamp", code="command_unstamped")
        latency = answered_at - parse_ts(sent_text)
        refuse_when(latency < timedelta(0), "acknowledgement predates dispatch",
                    code="ack_before_dispatch", error=ValidationError)
        updated = apply(
            conn, "remote_command", command_id, actor,
            status="acknowledged" if accepted else "rejected",
            acknowledged_at=format_ts(answered_at),
            latency_ms=int(latency.total_seconds() * 1000),
            result_detail=detail)
        if accepted and as_str(answered, "kind") == "reset":
            apply(conn, "charge_point", as_int(answered, "charge_point_id"),
                  actor, status="offline")
        return updated


def cancel_command(conn: sqlite3.Connection, command_id: int, *, actor: str, reason: str) -> Record:
    """Cancel a command that has not been answered yet."""
    grounds = require_text(reason, "cancelling a command states why",
                           code="blank_cancel_reason")
    with transaction(conn):
        load_in_status(conn, "remote_command", command_id, ("queued", "sent"),
                       f"cannot cancel remote_command {command_id} while it is" " {status}"
                       " (allowed: queued, sent)", code="invalid_state")
        return apply(conn, "remote_command", command_id, actor,
                     status="cancelled", result_detail=grounds)


def timeout_commands(conn: sqlite3.Connection, *, actor: str, at: datetime | None = None) -> Record:
    """Time out sent commands unanswered past their window, and
    queued commands that waited longer than their window to send."""
    sweep_moment = resolve_moment(at)
    with transaction(conn):
        waiting = conn.execute(
            "SELECT id, status, requested_at, sent_at, timeout_seconds"
            " FROM remote_commands WHERE status IN ('queued', 'sent')"
            " ORDER BY id").fetchall()
        timed_out: list[int] = []
        for row in waiting:
            anchor_text = row["sent_at"] if row["status"] == "sent" \
                else row["requested_at"]
            deadline = parse_ts(str(anchor_text)) + timedelta(
                seconds=int(row["timeout_seconds"]))
            if sweep_moment > deadline:
                apply(conn, "remote_command", int(row["id"]), actor,
                      status="timed_out",
                      result_detail=f"no answer within "
                                    f"{row['timeout_seconds']}s")
                timed_out.append(int(row["id"]))
        return {"at": format_ts(sweep_moment), "timed_out": timed_out,
                "timed_out_count": len(timed_out),
                "still_waiting": len(waiting) - len(timed_out)}


def detect_outages(conn: sqlite3.Connection, *, actor: str,
                   stale_minutes: int = 15, at: datetime | None = None) -> Record:
    """Open outage rows for online units silent past the threshold.

    A unit that has never heartbeated is commissioning's problem,
    not an outage: only units that were heard from and then went
    quiet get a row, and they are taken offline so drivers stop
    being routed to them.
    """
    refuse_when(stale_minutes < 1, "stale threshold must be at least a minute",
                code="bad_stale_minutes", error=ValidationError)
    detected_at = resolve_moment(at)
    cutoff = detected_at - timedelta(minutes=stale_minutes)
    with transaction(conn):
        silent = conn.execute(
            "SELECT id, last_heartbeat_at FROM charge_points"
            " WHERE status = 'online' AND last_heartbeat_at IS NOT NULL"
            " AND last_heartbeat_at < ? ORDER BY id",
            (format_ts(cutoff),)).fetchall()
        already_open = {int(row["charge_point_id"]) for row in conn.execute(
            "SELECT charge_point_id FROM connectivity_outages"
            " WHERE status != 'restored'").fetchall()}
        opened: list[int] = []
        for unit_row in silent:
            if int(unit_row["id"]) in already_open:
                continue
            quiet_for = detected_at - parse_ts(str(unit_row["last_heartbeat_at"]))
            outage = insert(
                conn, "connectivity_outage", actor,
                charge_point_id=int(unit_row["id"]), status="open",
                detected_at=format_ts(detected_at),
                last_heartbeat_at=str(unit_row["last_heartbeat_at"]),
                missed_heartbeats=int(quiet_for.total_seconds() // 300))
            apply(conn, "charge_point", int(unit_row["id"]), actor,
                  status="offline")
            opened.append(as_int(outage, "id"))
        return {"at": format_ts(detected_at), "stale_minutes": stale_minutes,
                "outages_opened": opened, "opened_count": len(opened)}


def escalate_outage(conn: sqlite3.Connection, outage_id: int, *,
                    actor: str, at: datetime | None = None) -> Record:
    """Escalate an outage open for over an hour to the duty rota."""
    escalated_at = resolve_moment(at)
    with transaction(conn):
        outage = load_in_status(conn, "connectivity_outage", outage_id, ("open",),
                                f"cannot escalate connectivity_outage {outage_id} while it"
                                " is" " {status} (allowed: open)", code="invalid_state")
        open_for = escalated_at - parse_ts(as_str(outage, "detected_at"))
        if open_for < timedelta(hours=1):
            raise StateError(f"outage {outage_id} has been open "
                             f"{int(open_for.total_seconds() // 60)} minutes; "
                             "escalation waits for the hour",
                             code="outage_too_young")
        return apply(conn, "connectivity_outage", outage_id, actor,
                     status="escalated",
                     escalated_at=format_ts(escalated_at))


def restore_connectivity(conn: sqlite3.Connection, charge_point_id: int, *,
                         actor: str, cause: str = "unknown", at: datetime | None = None) -> Record:
    """Close a unit's open outage and bring it back online."""
    require_choice(cause, OUTAGE_CAUSES, "outage cause", code="bad_outage_cause")
    restored_at = resolve_moment(at)
    with transaction(conn):
        unit = load(conn, "charge_point", charge_point_id)
        open_row = conn.execute(
            "SELECT id, detected_at FROM connectivity_outages"
            " WHERE charge_point_id = ? AND status != 'restored'"
            " ORDER BY detected_at DESC LIMIT 1",
            (charge_point_id,)).fetchone()
        if open_row is None:
            raise StateError(f"charge point {charge_point_id} has no open "
                             "outage to restore", code="no_open_outage")
        lasted = restored_at - parse_ts(str(open_row["detected_at"]))
        refuse_when(lasted < timedelta(0), "restoration predates detection",
                    code="restored_before_detected", error=ValidationError)
        closed = apply(conn, "connectivity_outage", int(open_row["id"]),
                       actor, status="restored", cause=cause,
                       restored_at=format_ts(restored_at),
                       duration_seconds=int(lasted.total_seconds()))
        if as_str(unit, "status") == "offline":
            apply(conn, "charge_point", charge_point_id, actor,
                  status="online", last_heartbeat_at=format_ts(restored_at))
        return closed


# OCPP configuration keys this network manages, with the value
# shape each accepts. Read-only keys the charger reports (its
# connector count, its identity) are refused rather than queued
# to fail at the unit.
_INTEGER_KEYS = {"HeartbeatInterval": (10, 3600),
                 "MeterValueSampleInterval": (0, 3600),
                 "ConnectionTimeOut": (5, 600),
                 "ClockAlignedDataInterval": (0, 86400)}
_BOOLEAN_KEYS = ("LocalAuthorizeOffline", "StopTransactionOnEVSideDisconnect",
                 "AuthorizeRemoteTxRequests", "UnlockConnectorOnEVSideDisconnect")
_READ_ONLY_KEYS = ("NumberOfConnectors", "ChargePointSerialNumber",
                   "FirmwareVersion")


def _validate_config_value(key: str, value: str) -> str:
    """The normalised value for a managed key, or a typed refusal."""
    refuse_when(key in _READ_ONLY_KEYS, f"{key} is reported by the charger and cannot be set",
                code="config_read_only", error=ValidationError)
    if key in _INTEGER_KEYS:
        low, high = _INTEGER_KEYS[key]
        try:
            parsed = int(value)
        except ValueError:
            raise ValidationError(f"{key} takes whole seconds, not "
                                  f"{value!r}", code="bad_config_value") from None
        refuse_when(not (low <= parsed <= high), f"{key} must sit in {low}..{high}, not {parsed}",
                    code="bad_config_value", error=ValidationError)
        return str(parsed)
    if key in _BOOLEAN_KEYS:
        lowered = value.strip().lower()
        refuse_when(lowered not in ("true", "false"), f"{key} takes true or false, not {value!r}",
                    code="bad_config_value", error=ValidationError)
        return lowered
    raise ValidationError(f"configuration key {key!r} is not managed here",
                          code="unknown_config_key")


def set_configuration(conn: sqlite3.Connection, *, actor: str,
                      charge_point_id: int, config_key: str, value: str,
                      at: datetime | None = None) -> Record:
    """Request a configuration change; the charger confirms it later.

    A newer request for the same key supersedes a pending one, so
    the unit never applies a stale value after a fresher intent.
    """
    normalised = _validate_config_value(config_key, value)
    requested_at = resolve_moment(at)
    with transaction(conn):
        load(conn, "charge_point", charge_point_id)
        pending = conn.execute(
            "SELECT id FROM charger_configurations"
            " WHERE charge_point_id = ? AND config_key = ?" " AND status = 'pending'",
            (charge_point_id, config_key)).fetchall()
        apply_many(conn, "charger_configuration",
                   [int(stale["id"]) for stale in pending], actor,
                   status="superseded")
        applied = conn.execute(
            "SELECT requested_value FROM charger_configurations"
            " WHERE charge_point_id = ? AND config_key = ?"
            " AND status = 'applied' ORDER BY applied_at DESC, id DESC"
            " LIMIT 1", (charge_point_id, config_key)).fetchone()
        return insert(conn, "charger_configuration", actor,
                      charge_point_id=charge_point_id,
                      config_key=config_key, requested_value=normalised,
                      status="pending",
                      requested_at=format_ts(requested_at),
                      previous_value=(str(applied["requested_value"])
                                      if applied is not None else None))


def confirm_configuration(conn: sqlite3.Connection, configuration_id: int, *,
                          actor: str, accepted: bool,
                          reason: str | None = None, at: datetime | None = None) -> Record:
    """Record whether the charger applied a requested value."""
    confirmed_at = resolve_moment(at)
    with transaction(conn):
        load_in_status(conn, "charger_configuration", configuration_id, ("pending",),
                       f"cannot confirm charger_configuration {configuration_id} while it"
                       " is" " {status} (allowed: pending)", code="invalid_state")
        if not accepted:
            grounds = require_text(reason or "",
                                   "a rejected configuration says why",
                                   code="blank_config_rejection")
            return apply(conn, "charger_configuration", configuration_id,
                         actor, status="rejected", rejection_reason=grounds)
        return apply(conn, "charger_configuration", configuration_id, actor,
                     status="applied", applied_at=format_ts(confirmed_at))


def current_configuration(conn: sqlite3.Connection,
                          charge_point_id: int) -> Record:
    """Applied values per key, with anything still pending named."""
    unit = load(conn, "charge_point", charge_point_id)
    rows = conn.execute(
        "SELECT config_key, requested_value, status, requested_at"
        " FROM charger_configurations WHERE charge_point_id = ?"
        " AND status IN ('applied', 'pending') ORDER BY id",
        (charge_point_id,)).fetchall()
    applied_values: dict[str, str] = {}
    pending_values: dict[str, str] = {}
    for config_row in rows:
        target = applied_values if config_row["status"] == "applied" \
            else pending_values
        target[str(config_row["config_key"])] = str(
            config_row["requested_value"])
    return {"charge_point_id": charge_point_id, "serial": as_opt_str(unit, "serial"),
            "applied": applied_values, "pending": pending_values,
            "managed_keys": sorted([*_INTEGER_KEYS, *_BOOLEAN_KEYS])}


def open_outages(conn: sqlite3.Connection, *, at: datetime | None = None,
                 min_minutes: int = 0) -> Record:
    """Open outages oldest first, with the site each silence affects."""
    refuse_when(min_minutes < 0, "minimum outage age must not be negative", code="bad_min_minutes",
                error=ValidationError)
    listed_at = resolve_moment(at)
    rows = conn.execute(
        "SELECT o.id, o.charge_point_id, o.status, o.detected_at,"
        " o.missed_heartbeats, cp.serial, cp.site_id, s.code AS site_code"
        " FROM connectivity_outages o"
        " JOIN charge_points cp ON cp.id = o.charge_point_id"
        " JOIN sites s ON s.id = cp.site_id"
        " WHERE o.status != 'restored' ORDER BY o.detected_at, o.id"
    ).fetchall()
    outages: list[Record] = []
    for outage_row in rows:
        age_minutes = int((listed_at - parse_ts(
            str(outage_row["detected_at"]))).total_seconds() // 60)
        if age_minutes < min_minutes:
            continue
        outages.append({
            "outage_id": int(outage_row["id"]),
            "charge_point_id": int(outage_row["charge_point_id"]),
            "serial": outage_row["serial"], "site_code": outage_row["site_code"],
            "status": str(outage_row["status"]), "age_minutes": age_minutes,
            "missed_heartbeats": int(outage_row["missed_heartbeats"])})
    return {"at": format_ts(listed_at), "min_minutes": min_minutes,
            "outages": outages, "open_count": len(outages)}


def connectivity_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Command outcomes, acknowledgement latency and outage burden."""
    bounds = (f"{start.isoformat()}T00:00:00Z",
              f"{end.isoformat()}T23:59:59Z")
    commands = conn.execute(
        "SELECT kind, status, COUNT(*) AS n," " COALESCE(SUM(latency_ms), 0) AS latency,"
        " COUNT(latency_ms) AS latency_count FROM remote_commands"
        " WHERE requested_at >= ? AND requested_at <= ?"
        " GROUP BY kind, status", bounds).fetchall()
    outages = conn.execute(
        "SELECT cause, COUNT(*) AS n,"
        " COALESCE(SUM(duration_seconds), 0) AS duration,"
        " COUNT(duration_seconds) AS restored_count"
        " FROM connectivity_outages"
        " WHERE detected_at >= ? AND detected_at <= ?"
        " GROUP BY cause", bounds).fetchall()
    by_kind: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in commands:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + int(row["n"])
        by_status[row["status"]] = (by_status.get(row["status"], 0) + int(row["n"]))
    command_count = rows_total(commands)
    latency_count = sum(int(row["latency_count"]) for row in commands)
    answered = sum(int(row["n"]) for row in commands
                   if row["status"] in ("acknowledged", "rejected"))
    restored_count = sum(int(row["restored_count"]) for row in outages)
    total_outage = sum(int(row["duration"]) for row in outages)
    return {"period": checked_period(start, end), "commands": command_count,
            "commands_by_kind": by_kind,
            "commands_by_status": by_status,
            "acknowledgement_permille": permille_of(answered,
                                                    command_count),
            "average_latency_ms": (
                sum(int(row["latency"]) for row in commands)
                // latency_count if latency_count else None),
            "outages": rows_total(outages),
            "outages_by_cause": {row["cause"]: int(row["n"])
                                 for row in outages},
            "restored_outages": restored_count,
            "average_outage_seconds": (total_outage // restored_count
                                       if restored_count else None),
            "total_outage_seconds": total_outage}
