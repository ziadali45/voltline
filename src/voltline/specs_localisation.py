"""Localisation specs: locales, translations and releases.

Driver-facing text is translated per locale; coverage is
measured against the source catalogue before a release ships.
"""

from __future__ import annotations

from voltline.spec import day, entity, integer, ref_to, status, text

LOCALE_STATUSES = ("draft", "live", "retired")
TRANSLATION_STATUSES = ("pending", "translated", "reviewed", "stale")
RELEASE_STATUSES = ("planned", "shipped", "rolled_back")

LOCALE = entity(
    "locale",
    "locales",
    "A language and region the product speaks.",
    status(LOCALE_STATUSES, "draft"),
    text("code", required=True, max_length=16, unique=True),
    text("name", required=True, max_length=120),
    integer("source_strings", required=True, minimum=1),
)

TRANSLATION = entity(
    "translation",
    "translations",
    "One translated string in a locale.",
    ref_to("locale"),
    status(TRANSLATION_STATUSES, "pending"),
    text("key", required=True, max_length=200, indexed=True),
    text("source_text", required=True, max_length=1000),
    text("translated_text", max_length=1000, protected=True),
    text("translator", max_length=120, protected=True),
)

LOCALE_RELEASE = entity(
    "locale_release",
    "locale_releases",
    "A shipped bundle of translations.",
    ref_to("locale"),
    status(RELEASE_STATUSES, "planned"),
    text("version", required=True, max_length=40),
    day("shipped_on", protected=True),
    integer("coverage_permille", protected=True),
)

LOCALISATION_ENTITIES = (LOCALE, TRANSLATION, LOCALE_RELEASE)
