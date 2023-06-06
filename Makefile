.PHONY: setup test coverage lint typecheck audit duplication check

setup:
	pip install -e .

test:
	pytest -q

coverage:
	pytest --cov=voltline --cov-report=term-missing --cov-fail-under=90

lint:
	ruff check .

typecheck:
	mypy

audit:
	pip-audit

duplication:
	python3 scripts/duplication.py

check: lint typecheck duplication audit coverage
