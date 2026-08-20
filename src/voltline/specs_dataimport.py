"""Data import specs: import jobs, row errors and mappings.

Partner and legacy data arrives as files; each import is a job
with row-level errors kept for correction and re-run.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

JOB_STATUSES = ("queued", "running", "completed", "failed", "partial")
ERROR_STATUSES = ("open", "fixed", "ignored")
SOURCES = ("partner", "legacy", "manual", "migration")

IMPORT_JOB = entity(
    "import_job",
    "import_jobs",
    "A bulk data import from a file.",
    status(JOB_STATUSES, "queued"),
    enum("source", SOURCES, required=True, indexed=True),
    text("filename", required=True, max_length=300),
    day("received_on", required=True, indexed=True),
    integer("total_rows", default=0, minimum=0, protected=True),
    integer("imported_rows", default=0, minimum=0, protected=True),
    integer("error_rows", default=0, minimum=0, protected=True),
)

IMPORT_ERROR = entity(
    "import_error",
    "import_errors",
    "A row that failed to import.",
    ref_to("import_job"),
    status(ERROR_STATUSES, "open"),
    integer("row_number", required=True, minimum=1),
    text("message", required=True, max_length=500),
)

FIELD_MAPPING = entity(
    "field_mapping",
    "field_mappings",
    "A source column mapped to a target field.",
    enum("source", SOURCES, required=True, indexed=True),
    text("source_column", required=True, max_length=200),
    text("target_field", required=True, max_length=200),
)

DATAIMPORT_ENTITIES = (IMPORT_JOB, IMPORT_ERROR, FIELD_MAPPING)
