"""Document specs: register, versions and retention policies.

Controlled documents carry versions with one current version,
and retention policies state how long each class is kept before
review or disposal.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

DOCUMENT_STATUSES = ("draft", "current", "superseded", "archived")
DOCUMENT_KINDS = ("policy", "procedure", "contract", "certificate",
                  "manual", "record")
VERSION_STATUSES = ("draft", "approved", "superseded")

DOCUMENT_RECORD = entity(
    "document_record", "document_records",
    "A controlled document in the register.",
    status(DOCUMENT_STATUSES, "draft"),
    text("title", required=True, max_length=200),
    enum("kind", DOCUMENT_KINDS, required=True, indexed=True),
    text("owner", required=True, max_length=120),
    integer("current_version", default=0, minimum=0, protected=True),
    day("review_due_on", required=True, indexed=True))

DOCUMENT_VERSION = entity(
    "document_version", "document_versions",
    "One version of a controlled document.",
    ref_to("document_record"), status(VERSION_STATUSES, "draft"),
    integer("version", required=True, minimum=1),
    text("storage_ref", required=True, max_length=300),
    text("checksum", required=True, max_length=128),
    day("approved_on", protected=True))

RETENTION_POLICY = entity(
    "retention_policy", "retention_policies",
    "How long a document class is kept.",
    status(("active", "retired"), "active"),
    enum("kind", DOCUMENT_KINDS, required=True, indexed=True),
    integer("keep_years", required=True, minimum=1),
    text("disposal", required=True, max_length=200))

DOCUMENT_ENTITIES = (DOCUMENT_RECORD, DOCUMENT_VERSION,
                     RETENTION_POLICY)
