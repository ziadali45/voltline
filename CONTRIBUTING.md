# Contributing

## Setup

```bash
uv sync --locked
uv run voltline --help
```

Python 3.11+; dependencies are locked in `uv.lock` and installed from
the lockfile in CI. Runtime dependencies must earn their place: every
direct dependency is used (structlog, prometheus-client, sentry-sdk,
jsonschema), and unused ones are removed in the commit that makes them
unused.

## Gates (all must pass)

```bash
uv run pytest --cov=voltline --cov-report=term-missing
uv run ruff check .
uv run mypy
uv run pip-audit
python3 scripts/duplication.py
```

- Coverage floor sits at the measured level in `pyproject.toml` and in
  CI; raise it only to a level the suite actually reaches.
- Duplication ceilings in `scripts/duplication-ceilings.json` ratchet
  down only. The gate refuses to raise them; if your change pushes
  duplication up, extract the shared skeleton instead.
- `.editorconfig` rules (final newline, no trailing whitespace, LF,
  indentation) are enforced by a test over the tracked tree.

## Code rules

- Specs are the one home for record shape: DDL, validation, CLI flags
  and the transfer schema derive from `specs_*.py`. Do not hand-sync a
  second list.
- Typed errors with stable codes; never silently clamp, zero, correct
  or skip. Exit codes: 0 answered, 1 negative/partial, 2 unusable
  input/environment.
- No queries in loops; grouped SQL for reports; one `BEGIN IMMEDIATE`
  transaction per multi-row write, audit row inside it, actor required.
- Exact integer arithmetic for money/energy; `Decimal` only at parsing
  boundaries. No float prices, no float averages.
- Modules stay under ~300 lines; split at real seams. When refactoring,
  delete the replaced code in the same commit.
- Tests assert outcomes (values, error codes, exit codes), seed through
  domain creators, and split by module. Docs examples are executed by
  the suite; README counts are pinned by tests.
- Never commit internal notes, credentials, `.env` files, logs, caches
  or databases. A hygiene test scans the tracked tree.

## Commits

Small, self-contained, green at every step; conventional prefixes
(`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`, `build:`,
`ci:`) where natural. Feature rounds land on a branch, merge with
`--no-ff`, and tag semver milestones. History is never rewritten.
