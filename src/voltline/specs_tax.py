"""Tax specs: jurisdictions, rate periods and filings.

Charging is taxed where it happens, at rates that change by
category and date. Jurisdictions carry their filing cadence,
rates are dated rows so a historical computation uses the rate
that was in force, and a filing aggregates the tax actually
charged on completed sessions at sites in that jurisdiction —
the return reconciles to sessions, not to a spreadsheet.
"""

from __future__ import annotations

from voltline.spec import (
    cents,
    day,
    entity,
    enum,
    integer,
    ref_to,
    status,
    text,
)

FILING_FREQUENCIES = ("monthly", "quarterly", "annual")
JURISDICTION_STATUSES = ("active", "inactive")
TAX_CATEGORIES = ("standard", "reduced", "zero", "exempt")
RATE_STATUSES = ("active", "ended")
FILING_STATUSES = ("draft", "filed", "paid", "amended")

TAX_JURISDICTION = entity(
    "tax_jurisdiction",
    "tax_jurisdictions",
    "A tax authority area with its filing cadence.",
    text("code", required=True, unique=True, max_length=32),
    text("name", required=True, max_length=200),
    text("country_code", required=True, max_length=2, indexed=True),
    status(JURISDICTION_STATUSES, "active"),
    enum("filing_frequency", FILING_FREQUENCIES, required=True),
    integer("filing_due_days", default=30, minimum=0, maximum=180),
    text("registration_number", max_length=80),
)

TAX_RATE = entity(
    "tax_rate",
    "tax_rates",
    "One category rate in a jurisdiction for a dated window.",
    ref_to("tax_jurisdiction"),
    status(RATE_STATUSES, "active"),
    enum("category", TAX_CATEGORIES, required=True, indexed=True),
    integer("rate_bps", required=True, minimum=0, maximum=10000),
    day("starts_on", required=True, indexed=True),
    day("ends_on", indexed=True),
    text("legal_reference", max_length=200),
)

TAX_FILING = entity(
    "tax_filing",
    "tax_filings",
    "One period return aggregating tax charged on sessions.",
    ref_to("tax_jurisdiction"),
    status(FILING_STATUSES, "draft"),
    day("period_start", required=True, indexed=True),
    day("period_end", required=True),
    integer("session_count", default=0, minimum=0, protected=True),
    cents("taxable_cents", default=0, minimum=0, protected=True),
    cents("tax_cents", default=0, minimum=0, protected=True),
    day("due_on", protected=True),
    day("filed_on", protected=True),
    text("filing_reference", max_length=120, protected=True),
    day("paid_on", protected=True),
    text("amendment_reason", max_length=500, protected=True),
    unique_together=(("tax_jurisdiction_id", "period_start", "period_end"),),
)

TAX_ENTITIES = (TAX_JURISDICTION, TAX_RATE, TAX_FILING)
