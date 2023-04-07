"""Operational CLI verbs: sessions, reservations, faults, load.

Each handler is parse -> domain call -> payload; all rules live in the
domain package. Timestamps are explicit options (``--at``) so operators
can backfill telemetry honestly instead of the tool guessing.
"""

from __future__ import annotations

import argparse
from datetime import datetime

from voltline.cli_common import Context, add_verb, date_arg, group_verbs, ts_arg
from voltline.domain import charging, faults, loadmgmt, pricing, reservations
from voltline.timeutil import now_utc


def _register_session(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "session")

    def start(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return charging.start_session(
            ctx.conn,
            actor=ctx.require_actor(),
            connector_id=args.connector_id,
            tariff_id=args.tariff_id,
            start_meter_mwh=args.start_meter_mwh,
            customer_id=args.customer_id,
            vehicle_id=args.vehicle_id,
            roaming_partner_id=args.roaming_partner_id,
            external_id=args.external_id,
            started_at=args.at,
        ), 0

    parser = add_verb(verbs, "session", "start", "start a charging session", start)
    parser.add_argument("--connector-id", type=int, required=True)
    parser.add_argument("--tariff-id", type=int, required=True)
    parser.add_argument("--start-meter-mwh", type=int, required=True)
    parser.add_argument("--customer-id", type=int)
    parser.add_argument("--vehicle-id", type=int)
    parser.add_argument("--roaming-partner-id", type=int)
    parser.add_argument("--external-id")
    parser.add_argument("--at", type=ts_arg, help="start timestamp (default: now)")

    def stop(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return charging.stop_session(
            ctx.conn, args.id, actor=ctx.require_actor(),
            end_meter_mwh=args.end_meter_mwh, idle_minutes=args.idle_minutes,
            ended_at=args.at,
        ), 0

    parser = add_verb(verbs, "session", "stop", "stop and price a session", stop)
    parser.add_argument("id", type=int)
    parser.add_argument("--end-meter-mwh", type=int, required=True)
    parser.add_argument("--idle-minutes", type=int, default=0)
    parser.add_argument("--at", type=ts_arg, help="end timestamp (default: now)")

    def meter(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return charging.record_meter_reading(
            ctx.conn, args.id, actor=ctx.require_actor(), meter_mwh=args.meter_mwh,
            power_kw_milli=args.power_kw_milli, recorded_at=args.at,
        ), 0

    parser = add_verb(verbs, "session", "meter", "record a meter reading", meter)
    parser.add_argument("id", type=int)
    parser.add_argument("--meter-mwh", type=int, required=True)
    parser.add_argument("--power-kw-milli", type=int)
    parser.add_argument("--at", type=ts_arg)

    def energy(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return charging.session_energy_so_far(ctx.conn, args.id), 0

    parser = add_verb(verbs, "session", "energy", "energy delivered so far", energy)
    parser.add_argument("id", type=int)

    def cancel(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return charging.cancel_session(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "session", "cancel", "cancel an active session", cancel)
    parser.add_argument("id", type=int)

    def fault(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return charging.fault_session(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "session", "fault", "mark a session faulted", fault)
    parser.add_argument("id", type=int)


def _register_tariff_quote(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "tariff")

    def quote(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        moment: datetime = args.at or now_utc()
        price = pricing.quote(
            ctx.conn, args.id, energy_mwh=args.energy_mwh,
            idle_minutes=args.idle_minutes, started_at=moment,
        )
        return {"tariff_id": args.id, **price.as_dict()}, 0

    parser = add_verb(verbs, "tariff", "quote", "quote a price without charging", quote)
    parser.add_argument("id", type=int)
    parser.add_argument("--energy-mwh", type=int, required=True)
    parser.add_argument("--idle-minutes", type=int, default=0)
    parser.add_argument("--at", type=ts_arg, help="pricing moment (default: now)")


def _register_reservation(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "reservation")

    def book(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return reservations.book_reservation(
            ctx.conn, actor=ctx.require_actor(), connector_id=args.connector_id,
            customer_id=args.customer_id, starts_at=args.starts_at,
            ends_at=args.ends_at, hold_fee_cents=args.hold_fee_cents,
        ), 0

    parser = add_verb(verbs, "reservation", "book", "book a connector window", book)
    parser.add_argument("--connector-id", type=int, required=True)
    parser.add_argument("--customer-id", type=int, required=True)
    parser.add_argument("--starts-at", type=ts_arg, required=True)
    parser.add_argument("--ends-at", type=ts_arg, required=True)
    parser.add_argument("--hold-fee-cents", type=int, default=0)

    def cancel(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return reservations.cancel_reservation(
            ctx.conn, args.id, actor=ctx.require_actor()
        ), 0

    parser = add_verb(verbs, "reservation", "cancel", "cancel a booking", cancel)
    parser.add_argument("id", type=int)

    def check_in(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return reservations.check_in(
            ctx.conn, args.id, actor=ctx.require_actor(), tariff_id=args.tariff_id,
            start_meter_mwh=args.start_meter_mwh, vehicle_id=args.vehicle_id,
            moment=args.at,
        ), 0

    parser = add_verb(verbs, "reservation", "check-in", "start charging from a booking",
                      check_in)
    parser.add_argument("id", type=int)
    parser.add_argument("--tariff-id", type=int, required=True)
    parser.add_argument("--start-meter-mwh", type=int, required=True)
    parser.add_argument("--vehicle-id", type=int)
    parser.add_argument("--at", type=ts_arg)

    def sweep(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return reservations.sweep_reservations(
            ctx.conn, actor=ctx.require_actor(), moment=args.at
        ), 0

    parser = add_verb(verbs, "reservation", "sweep", "expire and no-show old bookings", sweep)
    parser.add_argument("--at", type=ts_arg)

    def upcoming(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        rows = reservations.upcoming_for_customer(
            ctx.conn, args.customer_id, args.at or now_utc()
        )
        return {"rows": rows, "total": len(rows)}, 0

    parser = add_verb(verbs, "reservation", "upcoming", "a customer's upcoming bookings",
                      upcoming)
    parser.add_argument("--customer-id", type=int, required=True)
    parser.add_argument("--at", type=ts_arg)


def _register_fault(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "fault")

    def open_fault(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return faults.open_fault(
            ctx.conn, actor=ctx.require_actor(), charge_point_id=args.charge_point_id,
            code=args.code, severity=args.severity, connector_id=args.connector_id,
            source=args.source, description=args.description, reported_at=args.at,
        ), 0

    parser = add_verb(verbs, "fault", "open", "report a fault", open_fault)
    parser.add_argument("--charge-point-id", type=int, required=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--severity", required=True,
                        choices=["low", "medium", "high", "critical"])
    parser.add_argument("--connector-id", type=int)
    parser.add_argument("--source", default="operator",
                        choices=["telemetry", "customer", "operator", "inspection"])
    parser.add_argument("--description")
    parser.add_argument("--at", type=ts_arg)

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

        parser = add_verb(verbs, "fault", verb, help_text, handler)
        parser.add_argument("id", type=int)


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

    parser = add_verb(verbs, "maintenance-job", "start", "start a job", start)
    parser.add_argument("id", type=int)

    def complete(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return faults.complete_maintenance(
            ctx.conn, args.id, actor=ctx.require_actor(),
            actual_cost_cents=args.actual_cost_cents,
        ), 0

    parser = add_verb(verbs, "maintenance-job", "complete", "complete a job", complete)
    parser.add_argument("id", type=int)
    parser.add_argument("--actual-cost-cents", type=int, required=True)

    def cancel(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return faults.cancel_maintenance(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "maintenance-job", "cancel", "cancel a scheduled job", cancel)
    parser.add_argument("id", type=int)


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

        parser = add_verb(verbs, "load-event", verb, f"mark a load event {target}", handler)
        parser.add_argument("id", type=int)

    def sweep(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return loadmgmt.sweep_load_events(
            ctx.conn, actor=ctx.require_actor(), moment=args.at or now_utc()
        ), 0

    parser = add_verb(verbs, "load-event", "sweep", "activate/complete due events", sweep)
    parser.add_argument("--at", type=ts_arg)

    site_verbs = group_verbs(subparsers, "site")

    def load_status(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return loadmgmt.load_status(ctx.conn, args.id, args.at or now_utc()), 0

    parser = add_verb(site_verbs, "site", "load-status", "current load vs cap", load_status)
    parser.add_argument("id", type=int)
    parser.add_argument("--at", type=ts_arg)

    def curtail(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return loadmgmt.curtailment_plan(ctx.conn, args.id, args.at or now_utc()), 0

    parser = add_verb(site_verbs, "site", "curtailment-plan",
                      "per-session caps summing to the site cap", curtail)
    parser.add_argument("id", type=int)
    parser.add_argument("--at", type=ts_arg)


def register_ops_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    _register_session(subparsers)
    _register_tariff_quote(subparsers)
    _register_reservation(subparsers)
    _register_fault(subparsers)
    _register_maintenance(subparsers)
    _register_load(subparsers)
