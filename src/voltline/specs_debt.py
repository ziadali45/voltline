"""Debt specs: cases, repayment plans and collection contacts.

Unpaid balances become debt cases with a repayment plan of dated
instalments. Contacts log every chase so collection conduct is
evidenced, and a case closes only when its plan is settled or
the balance is written off with a reason.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

CASE_STATUSES = ("open", "plan_agreed", "settled", "written_off",
                 "legal")
PLAN_STATUSES = ("active", "completed", "defaulted", "cancelled")
INSTALMENT_STATUSES = ("due", "paid", "overdue", "waived")
CONTACT_CHANNELS = ("email", "phone", "letter", "sms", "visit")
CONTACT_OUTCOMES = ("no_answer", "promised", "disputed", "paid",
                    "vulnerable", "wrong_party")

DEBT_CASE = entity(
    "debt_case", "debt_cases",
    "An unpaid customer balance under collection.",
    ref_to("customer"), status(CASE_STATUSES, "open"),
    cents("balance_cents", required=True, minimum=1),
    cents("recovered_cents", default=0, minimum=0, protected=True),
    day("opened_on", required=True, indexed=True),
    day("closed_on", protected=True),
    text("write_off_reason", max_length=300, protected=True))

REPAYMENT_PLAN = entity(
    "repayment_plan", "repayment_plans",
    "Agreed instalments clearing a debt case.",
    ref_to("debt_case"), status(PLAN_STATUSES, "active"),
    integer("instalment_count", required=True, minimum=1),
    cents("instalment_cents", required=True, minimum=1),
    day("starts_on", required=True), day("ends_on", protected=True))

PLAN_INSTALMENT = entity(
    "plan_instalment", "plan_instalments",
    "One dated instalment of a repayment plan.",
    ref_to("repayment_plan"), status(INSTALMENT_STATUSES, "due"),
    integer("sequence", required=True, minimum=1),
    cents("amount_cents", required=True, minimum=1),
    cents("paid_cents", default=0, minimum=0, protected=True),
    day("due_on", required=True, indexed=True),
    day("paid_on", protected=True))

COLLECTION_CONTACT = entity(
    "collection_contact", "collection_contacts",
    "One logged attempt to reach a debtor.",
    ref_to("debt_case"), status(("logged",), "logged"),
    enum("channel", CONTACT_CHANNELS, required=True, indexed=True),
    enum("outcome", CONTACT_OUTCOMES, required=True, indexed=True),
    day("contacted_on", required=True, indexed=True),
    text("note", max_length=300))

DEBT_ENTITIES = (DEBT_CASE, REPAYMENT_PLAN, PLAN_INSTALMENT,
                 COLLECTION_CONTACT)
