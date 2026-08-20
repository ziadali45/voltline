"""Localisation CLI verbs: locales, strings, releases."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg
from voltline.domain import localisation_ops

LOCALISATION_VERBS: tuple[Verb, ...] = (
    Verb(
        "locale",
        "add",
        "register a locale",
        localisation_ops.add_locale,
        args=(
            arg("--code", required=True),
            arg("--name", required=True),
            arg("--source-strings", int, required=True),
        ),
    ),
    Verb(
        "locale",
        "add-string",
        "add a source string",
        localisation_ops.add_string,
        with_id=True,
        args=(arg("--key", required=True), arg("--source-text", required=True)),
    ),
    Verb(
        "translation",
        "translate",
        "translate a string",
        localisation_ops.translate_string,
        with_id=True,
        args=(arg("--translated-text", required=True), arg("--translator", required=True)),
    ),
    Verb(
        "translation",
        "review",
        "review a translation",
        localisation_ops.review_string,
        with_id=True,
    ),
    Verb("locale", "coverage", "locale coverage", localisation_ops.coverage, with_id=True),
    Verb(
        "locale",
        "ship",
        "ship a locale release",
        localisation_ops.ship_release,
        with_id=True,
        args=(arg("--version", required=True), arg("--shipped-on", date_arg, required=True)),
    ),
    Verb("locale", "mark-stale", "mark strings stale", localisation_ops.mark_stale, with_id=True),
)
