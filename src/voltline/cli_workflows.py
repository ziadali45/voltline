"""Workflow CLI verbs: service, energy, adjustments, estate, access.

Second-order operational records (contracts, storage, credit notes,
leases, cards, calibrations) change through these verbs; the tables
are declarative like every other verb module (see cli_common.Verb)
and all rules live in the domain package.
"""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, arg, bool_arg, date_arg, register_verbs
from voltline.domain import service_ops
from voltline.specs_service import CONTRACT_TIERS, INSPECTION_KINDS

WORKFLOW_VERBS: tuple[Verb, ...] = (
    Verb("service-contract", "open", "draft a service contract for a site",
         service_ops.open_service_contract, args=(
             arg("--site-id", int, required=True), arg("--vendor", required=True),
             arg("--tier", required=True, choices=CONTRACT_TIERS),
             arg("--monthly-fee-cents", int, required=True),
             arg("--response-hours", int, required=True),
             arg("--starts-on", date_arg, required=True),
             arg("--ends-on", date_arg, required=True),
             arg("--auto-renew", bool_arg, default=False),
             arg("--reference"))),
    Verb("service-contract", "activate", "activate a current draft contract",
         service_ops.activate_service_contract, with_id=True, args=(
             arg("--today", date_arg, required=True),)),
    Verb("service-contract", "suspend", "suspend an active contract",
         service_ops.suspend_service_contract, with_id=True),
    Verb("service-contract", "resume", "resume a suspended contract",
         service_ops.resume_service_contract, with_id=True),
    Verb("service-contract", "terminate", "terminate a live contract",
         service_ops.terminate_service_contract, with_id=True),
    Verb("service-contract", "sweep-expired",
         "expire or auto-renew contracts past their end date",
         service_ops.sweep_expired_contracts, args=(
             arg("--today", date_arg, required=True),)),
    Verb("inspection", "schedule", "book an inspection for a charge point",
         service_ops.schedule_inspection, args=(
             arg("--charge-point-id", int, required=True),
             arg("--kind", required=True, choices=INSPECTION_KINDS),
             arg("--scheduled-for", date_arg, required=True),
             arg("--inspector"))),
    Verb("inspection", "start", "start a scheduled inspection",
         service_ops.start_inspection, with_id=True),
    Verb("inspection", "complete", "score an inspection; score decides pass/fail",
         service_ops.complete_inspection, with_id=True, args=(
             arg("--score", int, required=True),
             arg("--completed-on", date_arg, required=True),
             arg("--findings"))),
    Verb("inspection", "waive", "waive a scheduled inspection with a reason",
         service_ops.waive_inspection, with_id=True, args=(
             arg("--findings", required=True),)),
    Verb("inspection", "overdue", "open inspections past their scheduled date",
         service_ops.overdue_inspections, actor=False, args=(
             arg("--today", date_arg, required=True, positional=True),
             arg("--limit", int, default=50))),
)


def register_workflow_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, WORKFLOW_VERBS)
