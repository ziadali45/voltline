"""Connectivity specs: remote commands, outages, charger configuration.

A charge point is managed over its OCPP link, and that link is
where operational truth gets lost: a reset was sent, nobody knows
whether it landed; a unit went silent, nobody recorded when.
Remote commands therefore carry their full dispatch lifecycle,
outages are dated rows from detection to restoration, and
configuration changes are pending until the charger confirms
them, so the applied value is never just the requested one.
"""

from __future__ import annotations

from voltline.spec import (
    entity,
    enum,
    integer,
    ref_to,
    stamp,
    status,
    text,
)

COMMAND_KINDS = ("remote_start", "remote_stop", "reset", "unlock_connector",
                 "change_availability", "clear_cache")
COMMAND_STATUSES = ("queued", "sent", "acknowledged", "rejected",
                    "timed_out", "cancelled")
OUTAGE_STATUSES = ("open", "escalated", "restored")
OUTAGE_CAUSES = ("unknown", "network", "power", "firmware", "vandalism")
CONFIGURATION_STATUSES = ("pending", "applied", "rejected", "superseded")

REMOTE_COMMAND = entity(
    "remote_command", "remote_commands",
    "One OCPP command sent to a charge point, with its outcome.",
    ref_to("charge_point"),
    ref_to("connector", required=False),
    enum("kind", COMMAND_KINDS, required=True, indexed=True),
    status(COMMAND_STATUSES, "queued"),
    stamp("requested_at", required=True, indexed=True),
    stamp("sent_at", protected=True),
    stamp("acknowledged_at", protected=True),
    integer("timeout_seconds", default=120, minimum=5, maximum=3600),
    integer("attempts", default=0, minimum=0, protected=True),
    integer("latency_ms", minimum=0, protected=True),
    text("payload_summary", max_length=300),
    text("result_detail", max_length=500, protected=True))

CONNECTIVITY_OUTAGE = entity(
    "connectivity_outage", "connectivity_outages",
    "One silence from a charge point, detection to restoration.",
    ref_to("charge_point"),
    status(OUTAGE_STATUSES, "open"),
    stamp("detected_at", required=True, indexed=True),
    stamp("last_heartbeat_at"),
    stamp("escalated_at", protected=True),
    stamp("restored_at", protected=True),
    integer("missed_heartbeats", default=0, minimum=0, protected=True),
    integer("duration_seconds", minimum=0, protected=True),
    enum("cause", OUTAGE_CAUSES, default="unknown"))

CHARGER_CONFIGURATION = entity(
    "charger_configuration", "charger_configurations",
    "One requested OCPP configuration value and its confirmation.",
    ref_to("charge_point"),
    text("config_key", required=True, max_length=80, indexed=True),
    text("requested_value", required=True, max_length=300),
    status(CONFIGURATION_STATUSES, "pending"),
    stamp("requested_at", required=True, indexed=True),
    stamp("applied_at", protected=True),
    text("previous_value", max_length=300, protected=True),
    text("rejection_reason", max_length=500, protected=True))

CONNECTIVITY_ENTITIES = (REMOTE_COMMAND, CONNECTIVITY_OUTAGE,
                         CHARGER_CONFIGURATION)
