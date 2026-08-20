"""Data import CLI verbs: jobs, errors, mappings."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, bool_arg, date_arg, period_verb
from voltline.domain import dataimport_ops
from voltline.specs_dataimport import SOURCES

DATAIMPORT_VERBS: tuple[Verb, ...] = (
    Verb(
        "import-job",
        "queue",
        "queue an import",
        dataimport_ops.queue_import,
        args=(
            arg("--source", required=True, choices=SOURCES),
            arg("--filename", required=True),
            arg("--received-on", date_arg, required=True),
        ),
    ),
    Verb(
        "import-job",
        "start",
        "start an import",
        dataimport_ops.start_import,
        with_id=True,
        args=(arg("--total-rows", int, required=True),),
    ),
    Verb(
        "import-job",
        "row-error",
        "record a row error",
        dataimport_ops.record_row_error,
        with_id=True,
        args=(arg("--row-number", int, required=True), arg("--message", required=True)),
    ),
    Verb(
        "import-job",
        "finish",
        "finish an import",
        dataimport_ops.finish_import,
        with_id=True,
        args=(arg("--imported-rows", int, required=True),),
    ),
    Verb(
        "import-error",
        "resolve",
        "resolve a row error",
        dataimport_ops.resolve_error,
        with_id=True,
        args=(arg("--fixed", bool_arg, default=True),),
    ),
    Verb(
        "field-mapping",
        "map",
        "map a source column",
        dataimport_ops.map_field,
        args=(
            arg("--source", required=True, choices=SOURCES),
            arg("--source-column", required=True),
            arg("--target-field", required=True),
        ),
    ),
    period_verb("import-job", "report", "imports in a period", dataimport_ops.import_report),
    period_verb(
        "import-job", "trend", "import trend vs previous period", dataimport_ops.import_trend
    ),
)
