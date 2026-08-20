"""Operational CLI verbs: sessions, reservations, faults, load.

Verbs are declared as tables (see cli_common.Verb); each entry is
parse -> domain call -> payload with all rules in the domain package.
Timestamps are explicit options (``--at``) so operators can backfill
telemetry honestly instead of the tool guessing.
"""

from __future__ import annotations

import argparse
from datetime import datetime

from voltline.cli_common import (
    CHARGE_POINT_ID_ARG,
    CONNECTOR_ID_ARG,
    CUSTOMER_ID_ARG,
    IDLE_MINUTES_ARG,
    SESSION_START_ARGS,
    SITE_ID_ARG,
    START_METER_ARG,
    TARIFF_ID_ARG,
    WINDOW_ARGS,
    Context,
    Verb,
    arg,
    date_arg,
)
from voltline.domain import charging, faults, loadmgmt, network, pricing, reservations
from voltline.timeutil import now_utc

_SESSION_VERBS = (
    Verb(
        "session",
        "start",
        "start a charging session",
        charging.start_session,
        at=True,
        at_param="started_at",
        args=(
            *SESSION_START_ARGS,
            arg("--customer-id", int),
            arg("--vehicle-id", int),
            arg("--roaming-partner-id", int),
            arg("--external-id"),
        ),
    ),
    Verb(
        "session",
        "stop",
        "stop and price a session",
        charging.stop_session,
        with_id=True,
        at=True,
        at_param="ended_at",
        args=(arg("--end-meter-mwh", int, required=True), IDLE_MINUTES_ARG),
    ),
    Verb(
        "session",
        "meter",
        "record a meter reading",
        charging.record_meter_reading,
        with_id=True,
        at=True,
        at_param="recorded_at",
        args=(arg("--meter-mwh", int, required=True), arg("--power-kw-milli", int)),
    ),
    Verb(
        "session",
        "energy",
        "energy delivered so far",
        charging.session_energy_so_far,
        with_id=True,
        actor=False,
    ),
    Verb("session", "cancel", "cancel an active session", charging.cancel_session, with_id=True),
    Verb("session", "fault", "mark a session faulted", charging.fault_session, with_id=True),
)


def _quote(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    moment: datetime = args.at or now_utc()
    price = pricing.quote(
        ctx.conn,
        args.id,
        energy_mwh=args.energy_mwh,
        idle_minutes=args.idle_minutes,
        started_at=moment,
    )
    return {"tariff_id": args.id, **price.as_dict()}, 0


_RESERVATION_VERBS = (
    Verb(
        "tariff",
        "quote",
        "quote a price without charging",
        with_id=True,
        at=True,
        actor=False,
        handler=_quote,
        args=(
            arg("--energy-mwh", int, required=True, param=""),
            arg("--idle-minutes", int, default=0, param=""),
        ),
    ),
    Verb(
        "reservation",
        "book",
        "book a connector window",
        reservations.book_reservation,
        args=(
            CONNECTOR_ID_ARG,
            CUSTOMER_ID_ARG,
            *WINDOW_ARGS,
            arg("--hold-fee-cents", int, default=0),
        ),
    ),
    Verb(
        "reservation", "cancel", "cancel a booking", reservations.cancel_reservation, with_id=True
    ),
    Verb(
        "reservation",
        "check-in",
        "start charging from a booking",
        reservations.check_in,
        with_id=True,
        at=True,
        at_param="moment",
        args=(TARIFF_ID_ARG, START_METER_ARG, arg("--vehicle-id", int)),
    ),
    Verb(
        "reservation",
        "sweep",
        "expire and no-show old bookings",
        reservations.sweep_reservations,
        at=True,
        at_param="moment",
    ),
    Verb(
        "reservation",
        "upcoming",
        "a customer's upcoming bookings",
        reservations.upcoming_for_customer,
        at=True,
        at_param="moment",
        at_now=True,
        actor=False,
        rows=True,
        args=(arg("--customer-id", int, required=True, positional=True),),
    ),
)


_FAULT_VERBS = (
    Verb(
        "fault",
        "open",
        "report a fault",
        faults.open_fault,
        at=True,
        at_param="reported_at",
        args=(
            CHARGE_POINT_ID_ARG,
            arg("--code", required=True),
            arg("--severity", required=True, choices=("low", "medium", "high", "critical")),
            arg("--connector-id", int),
            arg(
                "--source",
                default="operator",
                choices=("telemetry", "customer", "operator", "inspection"),
            ),
            arg("--description"),
        ),
    ),
    Verb(
        "fault", "acknowledge", "acknowledge an open fault", faults.acknowledge_fault, with_id=True
    ),
    Verb("fault", "start-work", "start work on a fault", faults.start_fault_work, with_id=True),
    Verb(
        "fault",
        "resolve",
        "resolve a fault and restore equipment",
        faults.resolve_fault,
        with_id=True,
    ),
    Verb("fault", "close", "close a resolved fault", faults.close_fault, with_id=True),
    Verb(
        "maintenance-job",
        "schedule",
        "schedule maintenance",
        faults.schedule_maintenance,
        args=(
            CHARGE_POINT_ID_ARG,
            arg("--title", required=True),
            arg("--scheduled-for", date_arg, required=True),
            arg("--fault-id", int),
            arg("--technician"),
            arg("--estimated-cost-cents", int, default=0),
        ),
    ),
    Verb("maintenance-job", "start", "start a job", faults.start_maintenance, with_id=True),
    Verb(
        "maintenance-job",
        "complete",
        "complete a job",
        faults.complete_maintenance,
        with_id=True,
        args=(arg("--actual-cost-cents", int, required=True),),
    ),
    Verb(
        "maintenance-job",
        "cancel",
        "cancel a scheduled job",
        faults.cancel_maintenance,
        with_id=True,
    ),
)

_LOAD_VERBS = (
    Verb(
        "load-event",
        "schedule",
        "schedule a load cap window",
        loadmgmt.create_load_event,
        args=(
            SITE_ID_ARG,
            *WINDOW_ARGS,
            arg("--cap-kw", int, required=True),
            arg(
                "--reason",
                required=True,
                choices=("grid_signal", "peak_shaving", "maintenance", "emergency"),
            ),
        ),
    ),
    *(
        Verb(
            "load-event",
            verb,
            f"mark a load event {target}",
            loadmgmt.set_load_event_status,
            with_id=True,
            fixed_positional=(target,),
        )
        for verb, target in (
            ("activate", "active"),
            ("complete", "completed"),
            ("cancel", "cancelled"),
        )
    ),
    Verb(
        "load-event",
        "sweep",
        "activate/complete due events",
        loadmgmt.sweep_load_events,
        at=True,
        at_param="moment",
        at_now=True,
    ),
    Verb(
        "site",
        "load-status",
        "current load vs cap",
        loadmgmt.load_status,
        with_id=True,
        at=True,
        at_param="moment",
        at_now=True,
        actor=False,
    ),
    Verb(
        "site",
        "curtailment-plan",
        "per-session caps summing to the site cap",
        loadmgmt.curtailment_plan,
        with_id=True,
        at=True,
        at_param="moment",
        at_now=True,
        actor=False,
    ),
    Verb(
        "charge-point",
        "heartbeat",
        "record a charge-point heartbeat",
        network.record_heartbeat,
        with_id=True,
        at=True,
        at_param="moment",
        args=(arg("--firmware-version"),),
    ),
    Verb(
        "charge-point",
        "sweep-stale",
        "take stale charge points offline",
        network.sweep_stale_charge_points,
        at=True,
        at_param="moment",
        args=(arg("--stale-minutes", int, default=30),),
    ),
    Verb(
        "site",
        "availability",
        "connector availability at a site",
        network.site_availability,
        with_id=True,
        actor=False,
    ),
    Verb(
        "site",
        "capacity-plan",
        "whether more connectors fit the grid connection",
        network.capacity_plan,
        with_id=True,
        actor=False,
        args=(
            arg("--additional-connectors", int, required=True),
            arg("--connector-kw", int, required=True),
        ),
    ),
)

OPS_VERBS = _SESSION_VERBS + _RESERVATION_VERBS + _FAULT_VERBS + _LOAD_VERBS
