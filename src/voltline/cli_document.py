"""Document CLI verbs: register, versions and retention."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb, today_verb
from voltline.domain import document_ops
from voltline.specs_document import DOCUMENT_KINDS

DOCUMENT_VERBS: tuple[Verb, ...] = (
    Verb(
        "document-record",
        "register",
        "register a document",
        document_ops.register_document,
        args=(
            arg("--title", required=True),
            arg("--kind", required=True, choices=DOCUMENT_KINDS),
            arg("--owner", required=True),
            arg("--review-due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "document-record",
        "add-version",
        "add a draft version",
        document_ops.add_version,
        with_id=True,
        args=(arg("--storage-ref", required=True), arg("--checksum", required=True)),
    ),
    Verb(
        "document-version",
        "approve",
        "approve a version",
        document_ops.approve_version,
        with_id=True,
        args=(arg("--approved-on", date_arg, required=True),),
    ),
    Verb(
        "document-record",
        "archive",
        "archive a document",
        document_ops.archive_document,
        with_id=True,
    ),
    Verb(
        "retention-policy",
        "set-policy",
        "set retention policy",
        document_ops.set_retention,
        args=(
            arg("--kind", required=True, choices=DOCUMENT_KINDS),
            arg("--keep-years", int, required=True),
            arg("--disposal", required=True),
        ),
    ),
    today_verb(
        "document-record",
        "reviews-due",
        "documents due review in the horizon",
        document_ops.reviews_due,
        extra=(arg("--within-days", int, default=30),),
    ),
    period_verb(
        "document-record", "report", "documents by kind and status", document_ops.document_report
    ),
    period_verb(
        "document-record", "trend", "document trend vs previous period", document_ops.document_trend
    ),
)
