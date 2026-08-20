"""Tax CLI verbs: jurisdictions, dated rates, filings, due list."""

from __future__ import annotations

from voltline.cli_common import (
    AMOUNT_CENTS_ARG,
    CODE_ARG,
    ENDS_ON_ARG,
    NAME_ARG,
    ON_ARG,
    PAID_ON_ARG,
    PERIOD_END_ARG,
    PERIOD_START_ARG,
    STARTS_ON_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    reason_verb,
    today_verb,
)
from voltline.domain import tax_ops
from voltline.specs_tax import FILING_FREQUENCIES, TAX_CATEGORIES

TAX_VERBS: tuple[Verb, ...] = (
    Verb(
        "tax-jurisdiction",
        "register",
        "register a tax jurisdiction",
        tax_ops.register_jurisdiction,
        args=(
            CODE_ARG,
            NAME_ARG,
            arg("--country-code", required=True),
            arg("--filing-frequency", required=True, choices=FILING_FREQUENCIES),
            arg("--filing-due-days", int, default=30),
            arg("--registration-number"),
        ),
    ),
    Verb(
        "tax-jurisdiction",
        "set-active",
        "activate or deactivate a jurisdiction",
        tax_ops.set_jurisdiction_status,
        with_id=True,
        args=(arg("--active", bool_arg, required=True),),
    ),
    Verb(
        "tax-jurisdiction",
        "add-rate",
        "add a dated category rate",
        tax_ops.add_rate,
        with_id=True,
        args=(
            arg("--category", required=True, choices=TAX_CATEGORIES),
            arg("--rate-bps", int, required=True),
            STARTS_ON_ARG,
            arg("--ends-on", date_arg),
            arg("--legal-reference"),
        ),
    ),
    Verb(
        "tax-rate", "end", "end a rate window", tax_ops.end_rate, with_id=True, args=(ENDS_ON_ARG,)
    ),
    Verb(
        "tax-jurisdiction",
        "rate-for",
        "rate in force for a category on a date",
        tax_ops.rate_for,
        with_id=True,
        actor=False,
        args=(arg("--category", required=True, choices=TAX_CATEGORIES), ON_ARG),
    ),
    Verb(
        "tax-jurisdiction",
        "compute",
        "tax on an amount at the supply-date rate",
        tax_ops.compute_tax,
        with_id=True,
        actor=False,
        args=(
            arg("--category", required=True, choices=TAX_CATEGORIES),
            ON_ARG,
            arg("--taxable-cents", int, required=True),
        ),
    ),
    Verb(
        "tax-jurisdiction",
        "prepare-filing",
        "aggregate charged session tax for a period",
        tax_ops.prepare_filing,
        with_id=True,
        args=(PERIOD_START_ARG, PERIOD_END_ARG),
    ),
    Verb(
        "tax-filing",
        "file",
        "submit a draft filing with its reference",
        tax_ops.file_filing,
        with_id=True,
        args=(arg("--filing-reference", required=True), arg("--filed-on", date_arg, required=True)),
    ),
    Verb(
        "tax-filing",
        "pay",
        "pay a filed return in full",
        tax_ops.pay_filing,
        with_id=True,
        args=(AMOUNT_CENTS_ARG, PAID_ON_ARG),
    ),
    reason_verb(
        "tax-filing", "amend", "mark a filed return amended with grounds", tax_ops.amend_filing
    ),
    today_verb(
        "tax-jurisdiction",
        "summary",
        "current rates, filings and tax outstanding",
        tax_ops.jurisdiction_summary,
        with_id=True,
    ),
    today_verb(
        "tax-filing",
        "due",
        "filings due soon or overdue",
        tax_ops.filings_due,
        extra=(arg("--within-days", int, default=30),),
    ),
    period_verb(
        "tax-filing", "report", "filed tax burden for periods ending in range", tax_ops.tax_report
    ),
)
