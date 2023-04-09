"""Shared fixtures: a fresh database and domain-seeded factories.

Test data is seeded through the same record/domain creators operators
use, never raw inserts, except where a test's whole point is a state
the domain cannot express (those call sites say why).
"""

from __future__ import annotations

import io
import itertools
import json
from collections.abc import Callable, Iterator
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

from voltline.cli import main
from voltline.specs import get_entity
from voltline.store import Record, connect, create_record, initialise

ACTOR = "test-operator"
_counter = itertools.count(1)


@pytest.fixture()
def conn(tmp_path: Path) -> Iterator[object]:
    connection = connect(tmp_path / "voltline.db")
    initialise(connection)
    yield connection
    connection.close()


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "cli.db"
    connection = connect(path)
    initialise(connection)
    connection.close()
    return path


def run_cli(db_path: Path, *argv: str, actor: str | None = ACTOR) -> tuple[int, str, str]:
    args = ["--db", str(db_path)]
    if actor is not None:
        args += ["--actor", actor]
    args += list(argv)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


def run_json(db_path: Path, *argv: str, actor: str | None = ACTOR) -> tuple[int, object, str]:
    code, out, err = run_cli(db_path, "--json", *argv, actor=actor)
    payload = json.loads(out) if out.strip() else None
    return code, payload, err


def make(conn: object, entity: str, **overrides: object) -> Record:
    """Create a record with sensible defaults; overrides win."""
    n = next(_counter)
    defaults: dict[str, dict[str, object]] = {
        "site": {"name": f"Site {n}", "code": f"SITE-{n}", "grid_capacity_kw": 400,
                 "status": "active"},
        "charge_point": {"serial": f"CP-{n}", "max_power_kw": 150, "status": "online",
                         "firmware_version": "1.0.0"},
        "connector": {"label": f"C{n}", "standard": "ccs", "max_power_kw": 150},
        "customer": {"name": f"Driver {n}", "email": f"driver{n}@example.com",
                     "credit_limit_cents": 100_000},
        "vehicle": {"plate": f"PLATE-{n}", "connector_standard": "ccs",
                    "max_charge_kw": 120, "battery_capacity_kwh": 75},
        "tariff": {"name": f"Tariff {n}", "energy_rate_cents_per_kwh": 45,
                   "session_fee_cents": 50, "status": "active"},
        "roaming_partner": {"name": f"Partner {n}", "code": f"PARTNER-{n}",
                            "commission_bps": 1000},
    }
    values = {**defaults.get(entity, {}), **overrides}
    return create_record(conn, get_entity(entity), values, actor=ACTOR)  # type: ignore[arg-type]


@pytest.fixture()
def network(conn: object) -> dict[str, Record]:
    """One active site, online charge point, connector, tariff, customer."""
    site = make(conn, "site")
    charge_point = make(conn, "charge_point", site_id=site["id"])
    connector = make(conn, "connector", charge_point_id=charge_point["id"], label="A")
    tariff = make(conn, "tariff")
    customer = make(conn, "customer")
    return {
        "site": site,
        "charge_point": charge_point,
        "connector": connector,
        "tariff": tariff,
        "customer": customer,
    }


@pytest.fixture()
def cli_network(db_path: Path) -> dict[str, int]:
    """The same seed through the CLI, returning ids."""
    ids: dict[str, int] = {}
    steps = [
        ("site", ["site", "create", "--name", "Harbour", "--code", "HARBOUR",
                  "--grid-capacity-kw", "400", "--status", "active"]),
        ("charge_point", ["charge-point", "create", "--site-id", "1", "--serial", "CP-1",
                          "--max-power-kw", "150", "--status", "online"]),
        ("connector", ["connector", "create", "--charge-point-id", "1", "--label", "A",
                       "--standard", "ccs", "--max-power-kw", "150"]),
        ("tariff", ["tariff", "create", "--name", "Standard",
                    "--energy-rate-cents-per-kwh", "45", "--session-fee-cents", "50",
                    "--status", "active"]),
        ("customer", ["customer", "create", "--name", "Ada", "--email", "ada@example.com",
                      "--credit-limit-cents", "100000"]),
    ]
    for name, argv in steps:
        code, payload, err = run_json(db_path, *argv)
        assert code == 0, err
        assert isinstance(payload, dict)
        ids[name] = int(payload["id"])
    return ids


Factory = Callable[..., Record]
