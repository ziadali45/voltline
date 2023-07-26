"""Insight CLI verbs: analysis, reconciliation and planning read models.

These verbs answer operator questions over existing records (meter
series, aging, scorecards, forecasts) without owning new state; the
few that mutate say so in their help text and go through the same
actor/audit path as every other write. Declared as a verb table like
the operational modules (see cli_common.Verb).
"""

from __future__ import annotations

import argparse

from voltline.cli_common import (
    Verb,
    arg,
    date_arg,
    register_verbs,
    ts_arg,
)
from voltline.domain import (
    fault_insights,
    invoice_insights,
    pricing_insights,
    pricing_simulation,
    reservation_insights,
    roaming_insights,
    session_insights,
)

_PERIOD = (arg("--from", date_arg, required=True, dest="period_start", positional=True),
           arg("--to", date_arg, required=True, dest="period_end", positional=True))

INSIGHT_VERBS: tuple[Verb, ...] = (
    Verb("session", "meter-series", "meter readings, gaps and peak power",
         session_insights.meter_series, with_id=True, actor=False,
         args=(arg("--gap-minutes", int, default=30),)),
    Verb("session", "reconcile", "recompute prices, flag stored mismatches",
         session_insights.reconcile_sessions, actor=False, args=_PERIOD),
    Verb("session", "sweep-stuck", "fault sessions active past a limit",
         session_insights.sweep_stuck_sessions, at=True, at_param="moment",
         args=(arg("--max-hours", int, default=24),)),
    Verb("session", "idle-analysis", "idle dwell share overall and by tariff",
         session_insights.idle_analysis, actor=False, args=_PERIOD),
    Verb("session", "duration-distribution", "session durations by bucket",
         session_insights.duration_distribution, actor=False,
         args=(*_PERIOD, arg("--bucket-minutes", int, default=30))),
    Verb("connector", "history", "recent sessions and status counts",
         session_insights.connector_history, with_id=True, actor=False,
         args=(arg("--limit", int, default=20),)),
    Verb("tariff", "band-coverage", "weekly band coverage and overlaps",
         pricing_insights.band_coverage, with_id=True, actor=False),
    Verb("tariff", "compare", "quote one charge on several tariffs",
         pricing_insights.compare_tariffs, at=True, at_param="started_at",
         actor=False, args=(
             arg("--tariff-ids", required=True, positional=True),
             arg("--energy-mwh", int, required=True),
             arg("--idle-minutes", int, default=0))),
    Verb("tariff", "price-curve", "total price across energy steps",
         pricing_insights.price_curve, with_id=True, at=True,
         at_param="started_at", actor=False, args=(
             arg("--max-energy-mwh", int, required=True),
             arg("--steps", int, default=5),
             arg("--idle-minutes", int, default=0))),
    Verb("tariff", "break-even", "energy where the cheaper tariff flips",
         pricing_simulation.break_even, with_id=True, at=True,
         at_param="started_at", actor=False, args=(
             arg("--other-id", int, required=True),
             arg("--idle-minutes", int, default=0),
             arg("--max-energy-mwh", int, default=200_000_000))),
    Verb("tariff", "band-earnings", "revenue split by covering band",
         pricing_simulation.band_earnings, with_id=True, actor=False, args=_PERIOD),
    Verb("tariff", "simulate", "reprice a period under rate/fee deltas",
         pricing_simulation.simulate_tariff_change, with_id=True, actor=False,
         args=(*_PERIOD, arg("--rate-delta-cents", int, default=0),
               arg("--session-fee-delta-cents", int, default=0))),
    Verb("connector", "availability-window", "free/busy slots in a window",
         reservation_insights.availability_window, with_id=True, actor=False,
         args=(arg("--starts-at", ts_arg, required=True),
               arg("--ends-at", ts_arg, required=True),
               arg("--slot-minutes", int, default=30))),
    Verb("connector", "earliest-slot", "first gap fitting a duration",
         reservation_insights.earliest_slot, with_id=True, actor=False,
         args=(arg("--not-before", ts_arg, required=True),
               arg("--duration-minutes", int, required=True),
               arg("--search-days", int, default=7))),
    Verb("reservation", "utilisation", "held minutes per connector",
         reservation_insights.reservation_utilisation, actor=False, args=_PERIOD),
    Verb("customer", "reservation-profile", "booking outcomes and next",
         reservation_insights.customer_reservation_profile, with_id=True,
         at=True, at_param="moment", actor=False),
    Verb("connector", "conflict-check", "what blocks a booking window",
         reservation_insights.conflict_check, with_id=True, actor=False,
         args=(arg("--starts-at", ts_arg, required=True),
               arg("--ends-at", ts_arg, required=True))),
    Verb("reservation", "hold-fees", "hold fees kept, released, pending",
         reservation_insights.hold_fee_report, actor=False, args=_PERIOD),
    Verb("roaming-partner", "scorecard", "partner period scorecard",
         roaming_insights.partner_scorecard, with_id=True, actor=False, args=_PERIOD),
    Verb("settlement", "reconcile", "recompute and diff a settlement",
         roaming_insights.settlement_reconcile, with_id=True, actor=False,
         exit_from="matches"),
    Verb("roaming-partner", "commission-simulate", "settle at another rate",
         roaming_insights.simulate_commission, with_id=True, actor=False,
         args=(*_PERIOD, arg("--commission-bps", int, required=True))),
    Verb("settlement", "aging", "open settlements by days overdue",
         roaming_insights.settlement_aging, actor=False,
         args=(arg("--today", date_arg, required=True, positional=True),)),
    Verb("roaming-partner", "site-mix", "partner gross split by site",
         roaming_insights.partner_site_mix, with_id=True, actor=False, args=_PERIOD),
    Verb("settlement", "dispute-pack", "settlement evidence and sessions",
         roaming_insights.settlement_dispute_pack, with_id=True, actor=False,
         args=(arg("--limit", int, default=100),)),
    Verb("invoice", "aging", "open invoices by days overdue",
         invoice_insights.invoice_aging, actor=False,
         args=(arg("--today", date_arg, required=True, positional=True),)),
    Verb("customer", "payment-allocation", "preview payment spread",
         invoice_insights.payment_allocation_preview, with_id=True, actor=False,
         args=(arg("--amount-cents", int, required=True),)),
    Verb("invoice", "credit-note-preview", "credit note effect preview",
         invoice_insights.credit_note_preview, with_id=True, actor=False,
         args=(arg("--credit-cents", int, required=True),)),
    Verb("customer", "balance-audit", "recompute balance from activity",
         invoice_insights.customer_balance_audit, with_id=True, actor=False, exit_from="matches"),
    Verb("invoice", "detail", "invoice with sessions and payments",
         invoice_insights.invoice_detail, with_id=True,
         actor=False, args=(arg("--limit", int, default=100),)),
    Verb("invoice", "dunning-plan", "overdue actions by customer",
         invoice_insights.dunning_plan, actor=False, args=(
             arg("--today", date_arg, required=True, positional=True),
             arg("--grace-days", int, default=3))),
    Verb("fault", "sla-report", "open faults against severity SLAs",
         fault_insights.fault_sla_report, actor=False, at=True,
         at_param="moment", at_now=True),
    Verb("fault", "mttr", "repair minutes by severity",
         fault_insights.fault_mttr, actor=False, args=_PERIOD),
    Verb("fault", "recurrence", "repeating codes per charge point",
         fault_insights.fault_recurrence, actor=False,
         args=(*_PERIOD, arg("--min-count", int, default=2))),
    Verb("maintenance-job", "technician-workload", "jobs per technician",
         fault_insights.technician_workload, actor=False,
         args=(arg("--today", date_arg, required=True, positional=True),
               arg("--horizon-days", int, default=30))),
    Verb("maintenance-job", "cost-rollup", "completed spend by site",
         fault_insights.maintenance_cost_rollup, actor=False, args=_PERIOD),
    Verb("fault", "age-buckets", "open faults by age and severity",
         fault_insights.fault_age_buckets, actor=False, at=True, at_param="moment", at_now=True),
)


def register_insight_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, INSIGHT_VERBS)
