"""Workflow CLI verbs: service, energy, adjustments, estate, access.

Second-order operational records (contracts, storage, credit notes,
leases, cards, calibrations) change through these verbs; the tables
are declarative like every other verb module (see cli_common.Verb)
and all rules live in the domain package.
"""

from __future__ import annotations

import argparse

from voltline.cli_common import (
    AMOUNT_CENTS_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    register_verbs,
    ts_arg,
)
from voltline.domain import adjustments, energy_ops, service_ops
from voltline.specs_adjustments import CREDIT_REASONS, REFUND_METHODS
from voltline.specs_energy import (
    CERTIFICATE_SOURCES,
    DISPATCH_DIRECTIONS,
    DISPATCH_REASONS,
    STORAGE_CHEMISTRIES,
)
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
    Verb("warranty-claim", "file", "file a warranty claim for a charge point",
         service_ops.file_warranty_claim, args=(
             arg("--charge-point-id", int, required=True),
             arg("--vendor", required=True),
             arg("--claimed-on", date_arg, required=True),
             AMOUNT_CENTS_ARG,
             arg("--fault-id", int), arg("--reference"))),
    Verb("warranty-claim", "review", "mark a filed claim under review",
         service_ops.review_warranty_claim, with_id=True),
    Verb("warranty-claim", "approve", "approve a filed or reviewed claim",
         service_ops.approve_warranty_claim, with_id=True),
    Verb("warranty-claim", "reject", "reject a filed or reviewed claim",
         service_ops.reject_warranty_claim, with_id=True),
    Verb("warranty-claim", "pay", "settle an approved claim in full",
         service_ops.pay_warranty_claim, with_id=True, args=(
             arg("--paid-cents", int, required=True),
             arg("--settled-on", date_arg, required=True))),
    Verb("warranty-claim", "aging", "open claims by age band as of a date",
         service_ops.warranty_claim_aging, actor=False, args=(
             arg("--today", date_arg, required=True, positional=True),)),
    Verb("storage-unit", "install", "register a battery at a site",
         energy_ops.install_storage_unit, args=(
             arg("--site-id", int, required=True), arg("--name", required=True),
             arg("--chemistry", required=True, choices=STORAGE_CHEMISTRIES),
             arg("--capacity-kwh", int, required=True),
             arg("--max-discharge-kw", int, required=True),
             arg("--installed-on", date_arg), arg("--serial"))),
    Verb("storage-unit", "commission", "bring a storage unit online",
         energy_ops.commission_storage_unit, with_id=True),
    Verb("storage-unit", "offline", "take a storage unit offline",
         energy_ops.take_storage_offline, with_id=True),
    Verb("storage-unit", "decommission", "decommission a drained storage unit",
         energy_ops.decommission_storage_unit, with_id=True),
    Verb("storage-unit", "measure-soc", "record measured state of charge",
         energy_ops.set_state_of_charge, with_id=True, args=(
             arg("--state-of-charge-pct", int, required=True),)),
    Verb("storage-dispatch", "schedule", "plan a charge/discharge window",
         energy_ops.schedule_dispatch, args=(
             arg("--storage-unit-id", int, required=True),
             arg("--direction", required=True, choices=DISPATCH_DIRECTIONS),
             arg("--reason", required=True, choices=DISPATCH_REASONS),
             arg("--starts-at", ts_arg, required=True),
             arg("--ends-at", ts_arg, required=True),
             arg("--planned-energy-mwh", int, required=True))),
    Verb("storage-dispatch", "start", "start a scheduled dispatch",
         energy_ops.start_dispatch, with_id=True),
    Verb("storage-dispatch", "cancel", "cancel a scheduled dispatch",
         energy_ops.cancel_dispatch, with_id=True),
    Verb("storage-dispatch", "complete",
         "complete a dispatch and move state of charge",
         energy_ops.complete_dispatch, with_id=True, args=(
             arg("--delivered-energy-mwh", int, required=True),
             arg("--revenue-cents", int, default=0))),
    Verb("storage-dispatch", "fail", "mark a dispatch failed",
         energy_ops.fail_dispatch, with_id=True),
    Verb("renewable-certificate", "register", "register an issued certificate",
         energy_ops.register_certificate, args=(
             arg("--site-id", int, required=True),
             arg("--source", required=True, choices=CERTIFICATE_SOURCES),
             arg("--serial", required=True),
             arg("--period-start", date_arg, required=True),
             arg("--period-end", date_arg, required=True),
             arg("--energy-mwh", int, required=True), arg("--registry"))),
    Verb("renewable-certificate", "retire", "retire a certificate against sales",
         energy_ops.retire_certificate, with_id=True, args=(
             arg("--retired-on", date_arg, required=True),)),
    Verb("renewable-certificate", "transfer", "transfer a certificate holder",
         energy_ops.transfer_certificate, with_id=True, args=(
             arg("--transferred-to", required=True),)),
    Verb("renewable-certificate", "sweep-expired",
         "expire certificates a full period past their end",
         energy_ops.sweep_expired_certificates, args=(
             arg("--today", date_arg, required=True),)),
    Verb("renewable-certificate", "coverage",
         "retired certificate energy against site sales",
         energy_ops.certificate_coverage, actor=False, args=(
             arg("--site-id", int, required=True, positional=True),
             arg("--period-start", date_arg, required=True, positional=True),
             arg("--period-end", date_arg, required=True, positional=True))),
    Verb("credit-note", "draft", "draft a credit against an invoice",
         adjustments.draft_credit_note, args=(
             arg("--invoice-id", int, required=True),
             AMOUNT_CENTS_ARG,
             arg("--reason", required=True, choices=CREDIT_REASONS),
             arg("--reference"), arg("--notes"))),
    Verb("credit-note", "issue", "issue a drafted credit note",
         adjustments.issue_credit_note, with_id=True, args=(
             arg("--issued-on", date_arg, required=True),)),
    Verb("credit-note", "apply", "apply an issued credit to its invoice",
         adjustments.apply_credit_note, with_id=True, args=(
             arg("--applied-on", date_arg, required=True),)),
    Verb("credit-note", "void", "void an unapplied credit note",
         adjustments.void_credit_note, with_id=True),
    Verb("refund", "request", "request a refund against a payment",
         adjustments.request_refund, args=(
             arg("--payment-id", int, required=True),
             AMOUNT_CENTS_ARG,
             arg("--method", default="original", choices=REFUND_METHODS),
             arg("--reference"), arg("--reason"),
             arg("--requested-at", ts_arg))),
    Verb("refund", "approve", "approve a requested refund",
         adjustments.approve_refund, with_id=True),
    Verb("refund", "reject", "reject a requested or approved refund",
         adjustments.reject_refund, with_id=True),
    Verb("refund", "process", "process an approved refund",
         adjustments.process_refund, with_id=True, args=(
             arg("--processed-at", ts_arg),)),
    Verb("refund", "fail", "mark an approved refund failed",
         adjustments.fail_refund, with_id=True),
    Verb("dunning-case", "open", "open a collection case for an invoice",
         adjustments.open_dunning_case, args=(
             arg("--invoice-id", int, required=True),
             arg("--opened-on", date_arg, required=True), arg("--notes"))),
    Verb("dunning-case", "escalate", "move a dunning case one stage up",
         adjustments.escalate_dunning_case, with_id=True),
    Verb("dunning-case", "promise", "record a payment promise date",
         adjustments.promise_dunning_payment, with_id=True, args=(
             arg("--promised-on", date_arg, required=True),)),
    Verb("dunning-case", "close", "close a dunning case, paid if settled",
         adjustments.close_dunning_case, with_id=True, args=(
             arg("--closed-on", date_arg, required=True),)),
    Verb("dunning-case", "broken-promises", "promises past due still owed",
         adjustments.broken_promises, actor=False, args=(
             arg("--today", date_arg, required=True, positional=True),)),
)


def register_workflow_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, WORKFLOW_VERBS)
