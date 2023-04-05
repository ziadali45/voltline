"""Output rendering: JSON for machines, aligned text for operators.

Renderers format only; every derivation (pricing, totals, verdicts)
happens in the domain layer before a record reaches this module.
"""

from __future__ import annotations

import json

from voltline.store import Record


def render_json(payload: object) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, default=str)


def _cell(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, default=str)
    return str(value)


def render_record(record: Record) -> str:
    width = max((len(key) for key in record), default=0)
    lines = []
    for key, value in record.items():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            lines.append(f"{key}:")
            lines.append(render_table(value))  # type: ignore[arg-type]
        elif isinstance(value, dict):
            lines.append(f"{key}:")
            for sub_key, sub_value in value.items():
                lines.append(f"  {sub_key}: {_cell(sub_value)}")
        else:
            lines.append(f"{key:<{width}}  {_cell(value)}")
    return "\n".join(lines)


def render_table(rows: list[Record]) -> str:
    if not rows:
        return "(no rows)"
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    widths = {
        column: max(len(column), *(len(_cell(row.get(column))) for row in rows))
        for column in columns
    }
    header = "  ".join(column.ljust(widths[column]) for column in columns)
    divider = "  ".join("-" * widths[column] for column in columns)
    body = [
        "  ".join(_cell(row.get(column)).ljust(widths[column]) for column in columns)
        for row in rows
    ]
    return "\n".join([header, divider, *body])


def render_payload(payload: object) -> str:
    """Text rendering for any command result shape."""
    if isinstance(payload, list):
        return render_table(payload)  # type: ignore[arg-type]
    if isinstance(payload, dict):
        rows = payload.get("rows")
        if isinstance(rows, list):
            summary = {k: v for k, v in payload.items() if k != "rows"}
            parts = [render_table(rows)]  # type: ignore[arg-type]
            if summary:
                parts.append(render_record(summary))
            return "\n".join(parts)
        return render_record(payload)
    return _cell(payload)
