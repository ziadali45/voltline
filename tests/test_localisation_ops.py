"""Localisation: releases need full reviewed coverage."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json
from voltline.domain import localisation_ops
from voltline.errors import StateError
from voltline.store import rid


def test_coverage_gate(conn: sqlite3.Connection) -> None:
    locale = localisation_ops.add_locale(
        conn, actor=ACTOR, code="ar-EG", name="Arabic (Egypt)",
        source_strings=2)
    first = localisation_ops.add_string(
        conn, rid(locale), actor=ACTOR, key="charge.start",
        source_text="Start charging")
    second = localisation_ops.add_string(
        conn, rid(locale), actor=ACTOR, key="charge.stop",
        source_text="Stop charging")
    with pytest.raises(StateError) as incomplete:
        localisation_ops.ship_release(
            conn, rid(locale), actor=ACTOR, version="1.0",
            shipped_on=date(2026, 12, 20))
    assert incomplete.value.code == "coverage_incomplete"
    for row, text in ((first, "ابدأ الشحن"), (second, "أوقف الشحن")):
        localisation_ops.translate_string(
            conn, rid(row), actor=ACTOR, translated_text=text,
            translator="Layla")
        localisation_ops.review_string(conn, rid(row), actor=ACTOR)
    stats = localisation_ops.coverage(conn, rid(locale))
    assert stats["coverage_permille"] == 1000
    release = localisation_ops.ship_release(
        conn, rid(locale), actor=ACTOR, version="1.0",
        shipped_on=date(2026, 12, 20))
    assert release["status"] == "shipped"


def test_localisation_cli(db_path: Path) -> None:
    locale = cli_json(
        db_path, "locale", "add", "--code", "ar-EG",
        "--name", "Arabic", "--source-strings", "120")
    assert locale["status"] == "draft"
