.PHONY: setup test coverage lint typecheck audit duplication check

setup:
	uv sync --locked

test:
	uv run pytest -q

coverage:
	uv run pytest --cov=voltline --cov-report=term-missing --cov-fail-under=90

lint:
	uv run ruff check .

typecheck:
	uv run mypy

audit:
	uv run pip-audit

duplication:
	python3 scripts/duplication.py

check: lint typecheck duplication audit coverage
