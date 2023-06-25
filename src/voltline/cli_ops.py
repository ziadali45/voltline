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
    Context,
    Verb,
    add_verb,
    arg,
    date_arg,
    group_verbs,
    register_verbs,
    ts_arg,
)
from voltline.domain import charging, faults, loadmgmt, network, pricing, reservations
from voltline.timeutil import now_utc

_SESSION_VERBS = (
    Verb("session", "start", "start a charging session", charging.start_session,
         at=True, at_param="started_at", args=(
             arg("--connector-id", int, required=True),
             arg("--tariff-id", int, required=True),
             arg("--start-meter-mwh", int, required=True),
             arg("--customer-id", int), arg("--vehicle-id", int),
             arg("--roaming-partner-id", int), arg("--external-id"))),
    Verb("session", "stop", "stop and price a session", charging.stop_session,
         with_id=True, at=True, at_param="ended_at", args=(
             arg("--end-meter-mwh", int, required=True),
             arg("--idle-minutes", int, default=0))),
    Verb("session", "meter", "record a meter reading",
         charging.record_meter_reading, with_id=True, at=True,
         at_param="recorded_at", args=(
             arg("--meter-mwh", int, required=True),
             arg("--power-kw-milli", int))),
    Verb("session", "energy", "energy delivered so far",
         charging.session_energy_so_far, with_id=True, actor=False),
    Verb("session", "cancel", "cancel an active session",
         charging.cancel_session, with_id=True),
    Verb("session", "fault", "mark a session faulted",
         charging.fault_session, with_id=True),
)


def _quote(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    moment: datetime = args.at or now_utc()
    price = pricing.quote(ctx.conn, args.id, energy_mwh=args.energy_mwh,
                          idle_minutes=args.idle_minutes, started_at=moment)
    return {"tariff_id": args.id, **price.as_dict()}, 0


_RESERVATION_VERBS = (
    Verb("tariff", "quote", "quote a price without charging", with_id=True,
         at=True, actor=False, handler=_quote, args=(
             arg("--energy-mwh", int, required=True, param=""),
             arg("--idle-minutes", int, default=0, param=""))),
    Verb("reservation", "book", "book a connector window",
         reservations.book_reservation, args=(
             arg("--connector-id", int, required=True),
             arg("--customer-id", int, required=True),
             arg("--starts-at", ts_arg, required=True),
             arg("--ends-at", ts_arg, required=True),
             arg("--hold-fee-cents", int, default=0))),
    Verb("reservation", "cancel", "cancel a booking",
         reservations.cancel_reservation, with_id=True),
    Verb("reservation", "check-in", "start charging from a booking",
         reservations.check_in, with_id=True, at=True, at_param="moment",
         args=(arg("--tariff-id", int, required=True),
               arg("--start-meter-mwh", int, required=True),
               arg("--vehicle-id", int))),
    Verb("reservation", "sweep", "expire and no-show old bookings",
         reservations.sweep_reservations, at=True, at_param="moment"),
    Verb("reservation", "upcoming", "a customer's upcoming bookings",
         reservations.upcoming_for_customer, at=True, at_param="moment",
         at_now=True, actor=False, rows=True,
         args=(arg("--customer-id", int, required=True, positional=True),)),
)


def _register_fault(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "fault")

    def open_fault(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return faults.open_fault(
            ctx.conn, actor=ctx.require_actor(), charge_point_id=args.charge_point_id,
            code=args.code, severity=args.severity, connector_id=args.connector_id,
            source=args.source, description=args.description, reported_at=args.at,
        ), 0

    parser = add_verb(verbs, "fault", "open", "report a fault", open_fault, at=True)
    parser.add_argument("--charge-point-id", type=int, required=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--severity", required=True,
                        choices=["low", "medium", "high", "critical"])
    parser.add_argument("--connector-id", type=int)
    parser.add_argument("--source", default="operator",
                        choices=["telemetry", "customer", "operator", "inspection"])
    parser.add_argument("--description")

    transitions = (
        ("acknowledge", faults.acknowledge_fault, "acknowledge an open fault"),
        ("start-work", faults.start_fault_work, "start work on a fault"),
        ("resolve", faults.resolve_fault, "resolve a fault and restore equipment"),
        ("close", faults.close_fault, "close a resolved fault"),
    )
    for verb, function, help_text in transitions:
        def handler(ctx: Context, args: argparse.Namespace,
                    _fn: object = function) -> tuple[object, int]:
            return _fn(ctx.conn, args.id, actor=ctx.require_actor()), 0  # type: ignore[operator]

        parser = add_verb(verbs, "fault", verb, help_text, handler, with_id=True)


def _register_maintenance(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "maintenance-job")

    def schedule(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return faults.schedule_maintenance(
            ctx.conn, actor=ctx.require_actor(), charge_point_id=args.charge_point_id,
            title=args.title, scheduled_for=args.scheduled_for, fault_id=args.fault_id,
            technician=args.technician, estimated_cost_cents=args.estimated_cost_cents,
        ), 0

    parser = add_verb(verbs, "maintenance-job", "schedule", "schedule maintenance", schedule)
    parser.add_argument("--charge-point-id", type=int, required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--scheduled-for", type=date_arg, required=True)
    parser.add_argument("--fault-id", type=int)
    parser.add_argument("--technician")
    parser.add_argument("--estimated-cost-cents", type=int, default=0)

    def start(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return faults.start_maintenance(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "maintenance-job", "start", "start a job", start, with_id=True)

    def complete(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return faults.complete_maintenance(
            ctx.conn, args.id, actor=ctx.require_actor(),
            actual_cost_cents=args.actual_cost_cents,
        ), 0

    parser = add_verb(verbs, "maintenance-job", "complete", "complete a job", complete,
        with_id=True)
    parser.add_argument("--actual-cost-cents", type=int, required=True)

    def cancel(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return faults.cancel_maintenance(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "maintenance-job", "cancel", "cancel a scheduled job", cancel,
        with_id=True)


def _register_load(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "load-event")

    def schedule(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return loadmgmt.create_load_event(
            ctx.conn, actor=ctx.require_actor(), site_id=args.site_id,
            starts_at=args.starts_at, ends_at=args.ends_at, cap_kw=args.cap_kw,
            reason=args.reason,
        ), 0

    parser = add_verb(verbs, "load-event", "schedule", "schedule a load cap window", schedule)
    parser.add_argument("--site-id", type=int, required=True)
    parser.add_argument("--starts-at", type=ts_arg, required=True)
    parser.add_argument("--ends-at", type=ts_arg, required=True)
    parser.add_argument("--cap-kw", type=int, required=True)
    parser.add_argument("--reason", required=True,
                        choices=["grid_signal", "peak_shaving", "maintenance", "emergency"])

    for verb, target in (("activate", "active"), ("complete", "completed"),
                         ("cancel", "cancelled")):
        def handler(ctx: Context, args: argparse.Namespace,
                    _target: str = target) -> tuple[object, int]:
            return loadmgmt.set_load_event_status(
                ctx.conn, args.id, _target, actor=ctx.require_actor()
            ), 0

        parser = add_verb(verbs, "load-event", verb, f"mark a load event {target}", handler,
            with_id=True)

    def sweep(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return loadmgmt.sweep_load_events(
            ctx.conn, actor=ctx.require_actor(), moment=args.at or now_utc()
        ), 0

    parser = add_verb(verbs, "load-event", "sweep", "activate/complete due events", sweep, at=True)

    site_verbs = group_verbs(subparsers, "site")

    def load_status(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return loadmgmt.load_status(ctx.conn, args.id, args.at or now_utc()), 0

    parser = add_verb(site_verbs, "site", "load-status", "current load vs cap", load_status,
        with_id=True, at=True)

    def curtail(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return loadmgmt.curtailment_plan(ctx.conn, args.id, args.at or now_utc()), 0

    parser = add_verb(site_verbs, "site", "curtailment-plan",
                      "per-session caps summing to the site cap", curtail, with_id=True, at=True)


def register_ops_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, _SESSION_VERBS + _RESERVATION_VERBS)
    _register_fault(subparsers)
    _register_maintenance(subparsers)
    _register_load(subparsers)
    _register_network(subparsers)


def _register_network(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "charge-point")

    def heartbeat(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return network.record_heartbeat(
            ctx.conn, args.id, actor=ctx.require_actor(), moment=args.at,
            firmware_version=args.firmware_version,
        ), 0

    parser = add_verb(verbs, "charge-point", "heartbeat",
                      "record a charge-point heartbeat", heartbeat,
                      with_id=True, at=True)
    parser.add_argument("--firmware-version")

    def sweep_stale(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return network.sweep_stale_charge_points(
            ctx.conn, actor=ctx.require_actor(), moment=args.at,
            stale_minutes=args.stale_minutes,
        ), 0

    parser = add_verb(verbs, "charge-point", "sweep-stale",
                      "take stale charge points offline", sweep_stale, at=True)
    parser.add_argument("--stale-minutes", type=int, default=30)

    site_verbs = group_verbs(subparsers, "site")

    def availability(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return network.site_availability(ctx.conn, args.id), 0

    add_verb(site_verbs, "site", "availability",
             "connector availability at a site", availability, with_id=True)

    def capacity(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return network.capacity_plan(
            ctx.conn, args.id,
            additional_connectors=args.additional_connectors,
            connector_kw=args.connector_kw,
        ), 0

    parser = add_verb(site_verbs, "site", "capacity-plan",
                      "whether more connectors fit the grid connection",
                      capacity, with_id=True)
    parser.add_argument("--additional-connectors", type=int, required=True)
    parser.add_argument("--connector-kw", type=int, required=True)
