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
from datetime import datetime

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    require_status,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_connectivity import COMMAND_KINDS
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, resolve_moment

# Commands that act on one plug and are meaningless without it.
_CONNECTOR_COMMANDS = ("remote_start", "remote_stop", "unlock_connector")
# Commands that act on the whole unit; a connector would mislead.
_UNIT_COMMANDS = ("reset", "clear_cache", "change_availability")


def queue_command(conn: sqlite3.Connection, *, actor: str,
                  charge_point_id: int, kind: str,
                  connector_id: int | None = None,
                  payload_summary: str | None = None,
                  timeout_seconds: int = 120,
                  at: datetime | None = None) -> Record:
    """Queue a remote command for a charge point."""
    if kind not in COMMAND_KINDS:
        raise ValidationError(f"unknown remote command {kind!r}",
                              code="bad_command_kind")
    if not 5 <= timeout_seconds <= 3600:
        raise ValidationError(f"command timeout {timeout_seconds}s sits "
                              "outside 5..3600", code="bad_command_timeout")
    if kind in _CONNECTOR_COMMANDS and connector_id is None:
        raise ValidationError(f"{kind} acts on one plug; name its connector",
                              code="command_needs_connector")
    if kind in _UNIT_COMMANDS and connector_id is not None:
        raise ValidationError(f"{kind} acts on the whole unit, not a plug",
                              code="command_is_unit_wide")
    queued_at = resolve_moment(at)
    with transaction(conn):
        unit = load(conn, "charge_point", charge_point_id)
        if as_str(unit, "status") == "decommissioned":
            raise StateError(f"charge point {charge_point_id} is "
                             "decommissioned; commands cannot reach it",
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


def dispatch_command(conn: sqlite3.Connection, command_id: int, *,
                     actor: str, at: datetime | None = None) -> Record:
    """Send a queued command; the charger must be online to hear it."""
    sent_at = resolve_moment(at)
    with transaction(conn):
        command = load(conn, "remote_command", command_id)
        require_status(command, "remote_command", ("queued",), "dispatch")
        unit = load(conn, "charge_point", as_int(command, "charge_point_id"))
        if as_str(unit, "status") != "online":
            raise StateError(f"charge point {unit['id']} is "
                             f"{unit['status']}; a {command['kind']} command "
                             "waits in the queue", code="unit_not_online")
        return apply(conn, "remote_command", command_id, actor,
                     status="sent", sent_at=format_ts(sent_at),
                     attempts=as_int(command, "attempts") + 1)

