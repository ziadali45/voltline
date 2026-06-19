"""Localisation operations: strings, review, coverage, releases.

Coverage counts reviewed strings against the source catalogue;
a locale goes live only at full reviewed coverage.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    apply_many,
    as_int,
    grouped_counts,
    insert,
    load,
    permille_of,
    require_text,
)
from voltline.domain.family import (
    grouped_sum,
    load_in_status,
    move_record,
    refuse_when,
    require_unique,
)
from voltline.errors import StateError, ValidationError
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def add_locale(conn: sqlite3.Connection, *, actor: str, code: str,
               name: str, source_strings: int) -> Record:
    """Register a locale with its source catalogue size."""
    refuse_when(source_strings < 1, "a catalogue has at least one string",
                code="bad_source_strings", error=ValidationError)
    locale_code = require_text(code, "a locale carries its code",
                               code="blank_locale_code").lower()
    locale_name = require_text(name, "a locale carries its name",
                               code="blank_locale_name")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM locales WHERE code = ?",
            (locale_code,)).fetchone()
        if clash is not None:
            raise StateError(f"locale {locale_code} already exists",
                             code="locale_exists")
        return insert(conn, "locale", actor, status="draft",
                      code=locale_code, name=locale_name,
                      source_strings=source_strings)


def add_string(conn: sqlite3.Connection, locale_id: int, *,
               actor: str, key: str, source_text: str) -> Record:
    """Add a source string awaiting translation."""
    string_key = require_text(key, "a string carries its key",
                              code="blank_string_key")
    stated_source = require_text(source_text,
                                 "a string states its source",
                                 code="blank_source_text")
    with transaction(conn):
        load(conn, "locale", locale_id)
        require_unique(conn, "translation", f"key {string_key} already present",
                    code="translation_key_exists", locale_id=locale_id, key=string_key)
        return insert(conn, "translation", actor, locale_id=locale_id,
                      status="pending", key=string_key,
                      source_text=stated_source)


def translate_string(conn: sqlite3.Connection, translation_id: int, *,
                     actor: str, translated_text: str,
                     translator: str) -> Record:
    """Record a translation for review."""
    stated = require_text(translated_text,
                          "a translation states its text",
                          code="blank_translation")
    named_translator = require_text(
        translator, "a translation names its translator",
        code="blank_translator")
    with transaction(conn):
        load_in_status(conn, "translation", translation_id, ("pending", "stale"),
                    f"cannot translate translation {translation_id} while it is" " {status}"
                    " (allowed: pending, stale)", code="invalid_state")
        return apply(conn, "translation", translation_id, actor,
                     status="translated", translated_text=stated,
                     translator=named_translator)


def review_string(conn: sqlite3.Connection, translation_id: int, *, actor: str) -> Record:
    """Mark a translated string reviewed."""
    return move_record(conn, "translation", translation_id, actor, ("translated",), "reviewed",
                f"cannot review translation {translation_id} while it is" " {status} (allowed:"
                " translated)", code="invalid_state")


def coverage(conn: sqlite3.Connection, locale_id: int) -> Record:
    """Reviewed coverage of a locale against its catalogue."""
    locale = load(conn, "locale", locale_id)
    rows = grouped_rows(conn, "translation", "status", filters={"locale_id": locale_id})
    reviewed = grouped_sum(rows, "status", "reviewed", "n")
    return {"locale_id": locale_id, "code": locale["code"],
            "source_strings": as_int(locale, "source_strings"),
            "reviewed": reviewed,
            "coverage_permille": permille_of(
                reviewed, as_int(locale, "source_strings")),
            "by_status": grouped_counts(rows)}


def ship_release(conn: sqlite3.Connection, locale_id: int, *,
                 actor: str, version: str,
                 shipped_on: date) -> Record:
    """Ship a locale release at full reviewed coverage."""
    release_version = require_text(version,
                                   "a release carries its version",
                                   code="blank_release_version")
    with transaction(conn):
        locale = load(conn, "locale", locale_id)
        stats = coverage(conn, locale_id)
        if stats["coverage_permille"] != 1000:
            raise StateError(
                f"coverage {stats['coverage_permille']} permille"
                " below full", code="coverage_incomplete")
        release = insert(conn, "locale_release", actor,
                         locale_id=locale_id, status="shipped",
                         version=release_version,
                         shipped_on=shipped_on.isoformat(),
                         coverage_permille=1000)
        if locale["status"] == "draft":
            apply(conn, "locale", locale_id, actor, status="live")
        return release


def mark_stale(conn: sqlite3.Connection, locale_id: int, *, actor: str) -> Record:
    """Mark reviewed strings stale after a source change."""
    with transaction(conn):
        load(conn, "locale", locale_id)
        rows = conn.execute(
            "SELECT id FROM translations WHERE locale_id = ?"
            " AND status = 'reviewed'", (locale_id,)).fetchall()
        apply_many(conn, "translation",
                   [int(row["id"]) for row in rows], actor,
                   status="stale")
        return {"locale_id": locale_id, "stale": len(rows)}
