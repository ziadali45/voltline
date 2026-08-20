"""Declarative split runner: grouping, seeding and loud refusals."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import DECEMBER, make, rid
from voltline.domain import splits_billing
from voltline.domain.split import month_labels, split_report
from voltline.errors import StateError, ValidationError
from voltline.store import Record


def test_month_labels_follow_the_period_across_years() -> None:
    assert month_labels(date(2026, 11, 15), date(2027, 2, 1)) == (
        "2026-11",
        "2026-12",
        "2027-01",
        "2027-02",
    )
    assert month_labels(date(2027, 3, 1), date(2027, 3, 31)) == ("2027-03",)


def test_month_labels_refuse_reversed_and_overlong_periods() -> None:
    with pytest.raises(ValidationError) as reversed_period:
        month_labels(date(2027, 2, 1), date(2027, 1, 1))
    assert reversed_period.value.code == "bad_period"
    with pytest.raises(ValidationError) as overlong:
        month_labels(date(2020, 1, 1), date(2030, 1, 31))
    assert overlong.value.code == "bad_period"


def test_month_split_seeds_the_requested_months_not_fixed_ones(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    make(
        conn,
        "credit_note",
        invoice_id=rid(invoice),
        customer_id=rid(network["customer"]),
        issued_on="2027-02-10",
        status="issued",
        amount_cents=1000,
        reason="goodwill",
    )
    report = split_report(
        conn,
        "credit_note",
        rows_key="credit_note_month_rows",
        key="month",
        group=("month", "issued_on"),
        measures=(("sum", "amount_cents", "total_amount_cents"),),
        totals=("records", "total_amount_cents"),
        date_column="issued_on",
        period=(date(2027, 1, 1), date(2027, 3, 31)),
    )
    rows = report["credit_note_month_rows"]
    assert isinstance(rows, list)
    assert [(row["month"], row["records"], row["total_amount_cents"]) for row in rows] == [
        ("2027-01", 0, 0),
        ("2027-02", 1, 1000),
        ("2027-03", 0, 0),
    ]
    assert report["records"] == 1
    assert report["period"] == ["2027-01-01", "2027-03-31"]


def test_public_month_split_outside_november_december_2026(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    make(
        conn,
        "credit_note",
        invoice_id=rid(invoice),
        customer_id=rid(network["customer"]),
        issued_on="2027-02-10",
        status="issued",
        amount_cents=1000,
        reason="goodwill",
    )
    report = splits_billing.credit_note_month_split(conn, date(2027, 1, 1), date(2027, 3, 31))
    rows = report["credit_note_month_rows"]
    assert isinstance(rows, list)
    assert [(row["month"], row["records"]) for row in rows] == [
        ("2027-01", 0),
        ("2027-02", 1),
        ("2027-03", 0),
    ]


def test_band_and_count_if_measures_bind_their_values(conn: sqlite3.Connection) -> None:
    make(conn, "site", grid_capacity_kw=100, status="active")
    make(conn, "site", grid_capacity_kw=900, status="planned")
    report = split_report(
        conn,
        "site",
        rows_key="site_band_rows",
        key="capacity_band",
        group=(
            "band",
            "grid_capacity_kw",
            ((200, "under_200kw"), (500, "200_to_499kw")),
            "500_plus_kw",
        ),
        measures=(
            ("sum", "grid_capacity_kw", "total_grid_capacity_kw"),
            ("count_if", "status", "active", "active_records"),
        ),
        totals=("records", "total_grid_capacity_kw"),
    )
    rows = report["site_band_rows"]
    assert isinstance(rows, list)
    by_label = {row["capacity_band"]: row for row in rows}
    assert by_label["under_200kw"]["active_records"] == 1
    assert by_label["200_to_499kw"]["records"] == 0
    assert by_label["500_plus_kw"]["total_grid_capacity_kw"] == 900
    assert report["total_grid_capacity_kw"] == 1000


def test_joined_grouping_reads_the_joined_label(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]))
    report = split_report(
        conn,
        "vehicle",
        rows_key="vehicle_customer_rows",
        key="customer_status",
        group=("joined", "customer", "status"),
        labels=("active", "suspended", "closed"),
        totals=("records",),
    )
    rows = report["vehicle_customer_rows"]
    assert isinstance(rows, list)
    assert [(row["customer_status"], row["records"]) for row in rows] == [
        ("active", 1),
        ("suspended", 0),
        ("closed", 0),
    ]


def test_age_grouping_excludes_records_after_the_report_date(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]))
    report = split_report(
        conn,
        "customer",
        rows_key="customer_age_rows",
        key="age_band",
        group=("age", "joined_on"),
        totals=("records",),
        today=date(2020, 1, 1),
    )
    rows = report["customer_age_rows"]
    assert isinstance(rows, list)
    assert [row["age_band"] for row in rows] == ["under_7d", "7_to_29d", "30_to_89d", "90_plus_d"]
    assert report["records"] == 0
    assert report["today"] == "2020-01-01"


@pytest.mark.parametrize(
    "declaration",
    [
        {"entity_name": "nope", "group": ("column", "status")},
        {"entity_name": "site", "group": ("column", "nope")},
        {"entity_name": "site", "group": ("joined", "customer", "status")},
        {
            "entity_name": "site",
            "group": ("band", "grid_capacity_kw", ((500, "a"), (200, "b")), "c"),
        },
        {"entity_name": "site", "group": ("month", "created_at")},
        {"entity_name": "site", "group": ("age", "created_at")},
        {
            "entity_name": "site",
            "group": ("column", "status"),
            "measures": (("sum", "nope", "total_nope"),),
        },
        {"entity_name": "site", "group": ("column", "status"), "totals": ("nope",)},
        {"entity_name": "site", "group": ("column", "status"), "labels": ("active", "active")},
        {"entity_name": "site", "group": ("nope", "status")},
        {
            "entity_name": "site",
            "group": ("column", "status"),
            "measures": (("nope", "grid_capacity_kw", "total_kw"),),
        },
    ],
)
def test_bad_declarations_fail_loudly(
    conn: sqlite3.Connection, declaration: dict[str, object]
) -> None:
    with pytest.raises(StateError) as failure:
        split_report(conn, rows_key="rows", key="status", **declaration)  # type: ignore[arg-type]
    assert failure.value.code == "bad_report_spec"


def test_every_split_function_is_registered_exactly_once() -> None:
    import importlib
    import inspect

    from voltline.cli import build_parser, leaf_commands
    from voltline.cli_splits import CLI_SPLITS_VERBS

    module_names = [
        "splits_billing",
        "splits_billing_b",
        "splits_billing_c",
        "splits_billing_d",
        "splits_billing_e",
        "splits_booking",
        "splits_booking_b",
        "splits_booking_c",
        "splits_energy",
        "splits_energy_b",
        "splits_energy_c",
        "splits_energy_d",
        "splits_energy_e",
        "splits_estate",
        "splits_estate_b",
        "splits_estate_c",
        "splits_operations",
        "splits_operations_b",
        "splits_operations_c",
        "splits_operations_d",
        "splits_operations_e",
        "splits_people",
        "splits_people_b",
        "splits_people_c",
        "splits_people_d",
        "splits_pricing",
        "splits_pricing_b",
        "splits_pricing_c",
        "splits_service",
        "splits_service_b",
        "splits_service_c",
        "splits_service_d",
    ]
    declared = set()
    for name in module_names:
        module = importlib.import_module(f"voltline.domain.{name}")
        # Split reports are declaration bindings (period_split and
        # friends), so collect the *_split attributes by name.
        declared.update(
            function
            for attr, function in inspect.getmembers(module, inspect.isfunction)
            if attr.endswith("_split")
            and attr not in ("period_split", "today_split", "snapshot_split")
        )
    registered = [verb.func for verb in CLI_SPLITS_VERBS]
    assert len(registered) == len(declared) == 172
    assert set(registered) == declared
    leaves = leaf_commands(build_parser())
    assert len([leaf for leaf in leaves if leaf.endswith("-split")]) == 172


def test_every_cross_function_is_registered_exactly_once() -> None:
    import importlib
    import inspect

    from voltline.cli_cross import CROSS_VERBS

    registered = [verb.func for verb in CROSS_VERBS]
    module_names = sorted({func.__module__ for func in registered})
    declared = set()
    for name in module_names:
        module = importlib.import_module(name)
        declared.update(
            function
            for _attr, function in inspect.getmembers(module, inspect.isfunction)
            if function.__module__ == module.__name__
        )
    assert len(registered) == len(set(registered)) == len(declared)
    assert set(registered) == declared


def test_entity_defaults_supply_measures_totals_and_date_column(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    make(
        conn,
        "credit_note",
        invoice_id=rid(invoice),
        customer_id=rid(network["customer"]),
        issued_on="2026-12-10",
        status="issued",
        amount_cents=1000,
        reason="goodwill",
    )
    by_status = split_report(
        conn,
        "credit_note",
        rows_key="rows",
        key="status",
        group=("column", "status"),
        labels=("draft", "issued", "applied", "void"),
        period=DECEMBER,
    )
    rows = by_status["rows"]
    assert isinstance(rows, list)
    issued = next(row for row in rows if row["status"] == "issued")
    # Default measures minus the status count_ifs the grouping
    # makes redundant; totals default to records plus sum aliases.
    assert issued["total_amount_cents"] == 1000
    assert issued["distinct_invoices"] == 1
    assert "issued_records" not in issued
    assert by_status["records"] == 1
    assert by_status["total_amount_cents"] == 1000
    by_reason = split_report(
        conn,
        "credit_note",
        rows_key="rows",
        key="reason",
        group=("column", "reason"),
        labels=("goodwill", "billing_error", "outage", "duplicate_charge", "tax_correction"),
        period=DECEMBER,
    )
    reason_rows = by_reason["rows"]
    assert isinstance(reason_rows, list)
    goodwill = next(row for row in reason_rows if row["reason"] == "goodwill")
    assert goodwill["issued_records"] == 1
    assert goodwill["draft_records"] == 0


def test_rows_key_and_enum_labels_derive_from_the_spec(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    make(
        conn,
        "credit_note",
        invoice_id=rid(invoice),
        customer_id=rid(network["customer"]),
        issued_on="2026-12-10",
        status="issued",
        amount_cents=700,
        reason="goodwill",
    )
    report = split_report(conn, "credit_note", "status", ("column", "status"), period=DECEMBER)
    rows = report["credit_note_status_rows"]
    assert isinstance(rows, list)
    assert [(row["status"], row["records"]) for row in rows] == [
        ("draft", 0),
        ("issued", 1),
        ("applied", 0),
        ("void", 0),
    ]
    # A free-text grouping has no spec choices to seed from, so
    # it reports only the labels present in the data.
    make(conn, "site", city="Harbourtown")
    free_text = split_report(conn, "site", "city", ("column", "city"))
    city_rows = free_text["site_city_rows"]
    assert isinstance(city_rows, list)
    assert ("Harbourtown", 1) in [(row["city"], row["records"]) for row in city_rows]
    assert all(row["records"] == 1 for row in city_rows)
