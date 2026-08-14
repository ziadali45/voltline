"""Connectivity CLI verbs: commands, outages, charger configuration."""

from __future__ import annotations

from voltline.cli_common import (
    CHARGE_POINT_ID_ARG,
    Verb,
    arg,
    bool_arg,
    period_verb,
    reason_verb,
)
from voltline.domain import connectivity_ops
from voltline.specs_connectivity import COMMAND_KINDS, OUTAGE_CAUSES

CONNECTIVITY_VERBS: tuple[Verb, ...] = (
    Verb("remote-command", "queue", "queue a command for a charge point",
         connectivity_ops.queue_command, args=(
             CHARGE_POINT_ID_ARG, arg("--kind", required=True, choices=COMMAND_KINDS),
             arg("--connector-id", int), arg("--payload-summary"),
             arg("--timeout-seconds", int, default=120)), at=True, at_param="at"),
    Verb("remote-command", "dispatch", "send a queued command to its unit",
         connectivity_ops.dispatch_command, with_id=True, at=True, at_param="at"),
    Verb("remote-command", "acknowledge", "record the charger's answer",
         connectivity_ops.acknowledge_command, with_id=True, args=(
             arg("--accepted", bool_arg, required=True), arg("--detail")), at=True, at_param="at"),
    reason_verb("remote-command", "cancel",
                "cancel an unanswered command with grounds",
                connectivity_ops.cancel_command),
    Verb("remote-command", "timeout-sweep",
         "time out commands unanswered past their window",
         connectivity_ops.timeout_commands, at=True, at_param="at"),
    Verb("connectivity-outage", "detect",
         "open outages for units silent past a threshold",
         connectivity_ops.detect_outages, args=(
             arg("--stale-minutes", int, default=15),), at=True, at_param="at"),
    Verb("connectivity-outage", "escalate",
         "escalate an outage open over an hour",
         connectivity_ops.escalate_outage, with_id=True, at=True, at_param="at"),
    Verb("charge-point", "restore-connectivity",
         "close a unit's outage and bring it back online",
         connectivity_ops.restore_connectivity, with_id=True,
         id_param="charge_point_id", args=(
             arg("--cause", choices=OUTAGE_CAUSES, default="unknown"),), at=True, at_param="at"),
    Verb("charger-configuration", "set",
         "request a configuration value from a charger",
         connectivity_ops.set_configuration, args=(
             CHARGE_POINT_ID_ARG, arg("--config-key", required=True),
             arg("--value", required=True)), at=True, at_param="at"),
    Verb("charger-configuration", "confirm",
         "record whether the charger applied a value",
         connectivity_ops.confirm_configuration, with_id=True, args=(
             arg("--accepted", bool_arg, required=True), arg("--reason")), at=True, at_param="at"),
    Verb("charge-point", "configuration",
         "applied and pending values for one charge point",
         connectivity_ops.current_configuration, with_id=True,
         id_param="charge_point_id", actor=False),
    Verb("connectivity-outage", "open", "open outages oldest first",
         connectivity_ops.open_outages, actor=False, args=(
             arg("--min-minutes", int, default=0),), at=True, at_param="at"),
    period_verb("remote-command", "report",
                "command outcomes and outage burden for a period",
                connectivity_ops.connectivity_report),
    period_verb("remote-command", "trend",
                "connectivity trend vs previous period",
                connectivity_ops.connectivity_trend),
)
