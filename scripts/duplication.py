#!/usr/bin/env python3
"""Duplication gate: exact duplicate lines, repeated blocks, near-dupes.

Measures Python under ``src/`` and ``tests/``:

- raw duplicate-line %: non-blank lines whose stripped text appears in
  more than one place, over all non-blank lines.
- filtered %: same, excluding pure syntax scaffolding — imports,
  decorators, comments, docstring delimiters, bracket-only lines,
  parameter-declaration fragments, call/raise openers, context managers
  and loop headers. Those repeat in any idiomatic codebase and are not
  copied logic; what remains is duplicated statements and content,
  which is what the ceiling gates on.
- repeated 6-line blocks: distinct normalized blocks occurring 2+ times.
- extra: filtered duplicate line occurrences beyond the first, the
  absolute count that must fall as conversions land.

Ceilings live in ``scripts/duplication-ceilings.json`` and only ratchet
down: ``--update-ceilings`` refuses to raise any of them.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CEILINGS_PATH = ROOT / "scripts" / "duplication-ceilings.json"
BLOCK = 6
NOISE = re.compile(
    r"^("
    r"import |from |@|\)|\]|\}|\(|\[|\{|return$|return None$|pass$|else:$|"
    r"try:$|finally:$|continue$|break$|\"\"\"|'''|#|"
    # parameter-declaration fragments: ``conn: sqlite3.Connection,``
    # (names may carry digits: ``dec11_session: Record,``)
    r"[a-z_][a-z0-9_]*: [\w.\[\], |]+"
    r"(,[ ]*[a-z_][a-z0-9_]*: [\w.\[\], |]+)*,?$|"
    # call / raise / dict openers carrying no arguments on the line
    r"(return )?[a-z_][\w.]*\($|raise [A-Z]\w*\($|return \{$|fields=\($|"
    r"[a-z_]+ = [a-z_][\w.]*\($|"
    # context managers and loop headers are scaffolding, not logic
    r"with [\w.]+\(.*\)( as [a-z_]+)?:$|for [\w, ]+ in [\w.]+:$|"
    r"\)\s*->.*:$"
    r")"
)


def python_files() -> list[Path]:
    files: list[Path] = []
    for base in (ROOT / "src", ROOT / "tests", ROOT / "scripts"):
        files.extend(sorted(base.rglob("*.py")))
    return files


def measure() -> dict[str, object]:
    raw_lines: list[str] = []
    filtered_lines: list[str] = []
    blocks: Counter[tuple[str, ...]] = Counter()
    block_locations: defaultdict[tuple[str, ...], list[str]] = defaultdict(list)
    for path in python_files():
        lines = [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        raw_lines.extend(lines)
        # Parenthesised imports span lines: the opener matches NOISE
        # but continuation lines are bare names. Imports are declared
        # scaffolding above, so the whole block is excluded, not just
        # its first line.
        kept = []
        in_import = False
        for line in lines:
            if in_import:
                if line.endswith(")"):
                    in_import = False
                continue
            if re.match(r"^(from|import) ", line) and "import (" in line \
                    and not line.endswith(")"):
                in_import = True
                continue
            if not NOISE.match(line) and len(line) > 3:
                kept.append(line)
        filtered_lines.extend(kept)
        for index in range(len(kept) - BLOCK + 1):
            block = tuple(kept[index:index + BLOCK])
            blocks[block] += 1
            block_locations[block].append(f"{path.relative_to(ROOT)}:{index + 1}")

    def duplicate_stats(lines: list[str]) -> tuple[float, int]:
        counts = Counter(lines)
        extra = sum(count - 1 for count in counts.values() if count > 1)
        duplicated = sum(count for count in counts.values() if count > 1)
        percent = 100.0 * duplicated / len(lines) if lines else 0.0
        return percent, extra

    raw_percent, _ = duplicate_stats(raw_lines)
    filtered_percent, extra = duplicate_stats(filtered_lines)
    repeated = {block: n for block, n in blocks.items() if n > 1}
    return {
        "files": len(python_files()),
        "lines": len(raw_lines),
        "raw_percent": round(raw_percent, 2),
        "filtered_percent": round(filtered_percent, 2),
        "extra": extra,
        "repeated_blocks": len(repeated),
        "worst_blocks": [
            {"count": n, "locations": block_locations[block][:4],
             "first_line": block[0]}
            for block, n in sorted(repeated.items(), key=lambda kv: -kv[1])[:5]
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update-ceilings", action="store_true",
                        help="ratchet ceilings down to the measured level")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = measure()
    ceilings = (
        json.loads(CEILINGS_PATH.read_text(encoding="utf-8"))
        if CEILINGS_PATH.exists() else None
    )
    if args.update_ceilings:
        proposed = {
            "filtered_percent": result["filtered_percent"],
            "repeated_blocks": result["repeated_blocks"],
            "extra": result["extra"],
        }
        if ceilings is not None:
            for key, value in proposed.items():
                if value > ceilings[key]:
                    print(f"refusing to raise ceiling {key}: "
                          f"{ceilings[key]} -> {value}", file=sys.stderr)
                    return 1
        CEILINGS_PATH.write_text(json.dumps(proposed, indent=2) + "\n",
                                 encoding="utf-8")
        print(f"ceilings set: {proposed}")
        return 0
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"files={result['files']} lines={result['lines']} "
              f"raw={result['raw_percent']}% filtered={result['filtered_percent']}% "
              f"extra={result['extra']} repeated_blocks={result['repeated_blocks']}")
        for block in result["worst_blocks"]:  # type: ignore[union-attr]
            print(f"  x{block['count']} {block['locations']} {block['first_line']!r}")
    if ceilings is None:
        print("no ceilings file yet; run --update-ceilings", file=sys.stderr)
        return 1
    failures = [
        key for key in ("filtered_percent", "repeated_blocks", "extra")
        if result[key] > ceilings[key]  # type: ignore[operator]
    ]
    if failures:
        print(f"duplication above ceiling: {failures} (ceilings {ceilings})",
              file=sys.stderr)
        return 1
    print(f"within ceilings {ceilings}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
