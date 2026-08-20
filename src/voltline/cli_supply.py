"""Energy supply CLI verbs: contracts, bills, indexation, expiry."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    STARTS_ON_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
)
from voltline.domain import supply_ops

SUPPLY_VERBS: tuple[Verb, ...] = (
    Verb(
        "supply-contract",
        "draft",
        "draft supply terms for a site",
        supply_ops.draft_contract,
        args=(
            SITE_ID_ARG,
            arg("--supplier", required=True),
            arg("--contract-number", required=True),
            STARTS_ON_ARG,
            arg("--ends-on", date_arg, required=True),
            arg("--unit-rate-cents-per-kwh", int, required=True),
            arg("--standing-charge-cents-per-day", int, required=True),
            arg("--contracted-capacity-kw", int, required=True),
            arg("--index-name"),
            arg("--indexation-cap-bps", int, default=0),
            arg("--notice-days", int, default=30),
        ),
    ),
    Verb(
        "supply-contract",
        "activate",
        "activate terms unless another contract supplies the site then",
        supply_ops.activate_contract,
        with_id=True,
    ),
    Verb(
        "supply-contract",
        "record-bill",
        "record a supplier bill with expected amount and variance",
        supply_ops.record_bill,
        with_id=True,
        args=(
            arg("--bill-reference", required=True),
            arg("--period-start", date_arg, required=True),
            arg("--period-end", date_arg, required=True),
            arg("--metered-energy-mwh", int, required=True),
            arg("--billed-energy-mwh", int, required=True),
            arg("--billed-amount-cents", int, required=True),
            arg("--due-on", date_arg),
        ),
    ),
    Verb(
        "supply-bill",
        "verify",
        "check a bill: inside tolerance verifies, outside disputes",
        supply_ops.verify_bill,
        with_id=True,
    ),
    Verb(
        "supply-bill",
        "pay",
        "pay a verified bill",
        supply_ops.pay_bill,
        with_id=True,
        args=(arg("--paid-on", date_arg, required=True),),
    ),
    Verb(
        "supply-bill",
        "resolve-dispute",
        "resolve a disputed bill as corrected or accepted",
        supply_ops.resolve_dispute,
        with_id=True,
        args=(
            arg("--outcome", required=True, choices=("corrected", "accepted")),
            arg("--corrected-amount-cents", int),
        ),
    ),
    Verb(
        "supply-contract",
        "index",
        "move the unit rate by an index change, capped by contract",
        supply_ops.apply_indexation,
        with_id=True,
        args=(
            arg("--index-change-bps", int, required=True),
            arg("--effective-on", date_arg, required=True),
            arg("--index-reference"),
        ),
    ),
    Verb(
        "supply-contract",
        "terminate",
        "terminate live terms respecting the notice period",
        supply_ops.terminate_contract,
        with_id=True,
        args=(
            arg("--effective-on", date_arg, required=True),
            arg("--today", date_arg, required=True),
            arg("--for-breach", bool_arg, default=False),
        ),
    ),
    Verb(
        "supply-contract",
        "expire-due",
        "sweep ended contracts to expired",
        supply_ops.expire_contracts,
        args=(arg("--today", date_arg, required=True),),
    ),
    Verb(
        "supply-contract",
        "expiring",
        "active contracts ending soon",
        supply_ops.expiring_contracts,
        actor=False,
        args=(
            arg("--today", date_arg, required=True, positional=True),
            arg("--within-days", int, default=90),
        ),
    ),
    period_verb(
        "supply-bill",
        "report",
        "billed versus expected, variance by supplier",
        supply_ops.supply_report,
    ),
)
