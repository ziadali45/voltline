"""Guard tests: hygiene, editorconfig, README counts, docs examples.

These pin the repository's own claims: no internal notes or secrets in
the tracked tree, .editorconfig rules actually hold, README numbers
match the live parser/registry, and every documented example command
runs green against a fresh database.
"""

from __future__ import annotations

import io
import re
import shlex
import shutil
import subprocess
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

from voltline.cli import build_parser, leaf_commands, main
from voltline.specs import ENTITIES

ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_TRACKED = re.compile(
    r"(^|/)(STATE|TODO|PLAN|NOTES|SCRATCH)\.md$"
    r"|\.env($|\.)|\.log$|__pycache__|\.coverage|htmlcov/"
    r"|\.(db|sqlite|sqlite3)$|\.pyc$|(^|/)\.venv/"
)


def tracked_files() -> list[str]:
    git = shutil.which("git")
    if git is None:
        pytest.skip("git not available")
    result = subprocess.run(
        [git, "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        pytest.skip("not a git checkout")
    return result.stdout.splitlines()


def test_tracked_tree_hygiene() -> None:
    offenders = [
        name
        for name in tracked_files()
        if FORBIDDEN_TRACKED.search(name) and name != ".env.example"
    ]
    assert offenders == []


def test_gitignore_covers_required_patterns() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        ".env",
        ".env.*",
        "*.log",
        "__pycache__/",
        ".pytest_cache/",
        ".ruff_cache/",
        ".mypy_cache/",
        ".coverage",
        "htmlcov/",
        "dist/",
        "build/",
        "*.egg-info/",
        ".venv/",
        "node_modules/",
        ".DS_Store",
        "*.swp",
        "STATE.md",
        "TODO.md",
        "PLAN.md",
        "NOTES.md",
        "SCRATCH.md",
    ):
        assert pattern in gitignore, pattern
    assert "!.env.example" in gitignore


def test_editorconfig_enforced_on_tracked_text() -> None:
    editorconfig = (ROOT / ".editorconfig").read_text(encoding="utf-8")
    for rule in (
        "root = true",
        "end_of_line = lf",
        "insert_final_newline = true",
        "trim_trailing_whitespace = true",
        "indent_style = space",
    ):
        assert rule in editorconfig, rule
    problems: list[str] = []
    for name in tracked_files():
        path = ROOT / name
        if path.suffix not in {
            ".py",
            ".md",
            ".toml",
            ".yml",
            ".yaml",
            ".json",
            ".txt",
            ".cfg",
        } and name not in {".gitignore", ".editorconfig", "LICENSE", "Dockerfile", "Makefile"}:
            continue
        data = path.read_bytes()
        if not data:
            continue
        if b"\r\n" in data:
            problems.append(f"{name}: CRLF line endings")
        if not data.endswith(b"\n"):
            problems.append(f"{name}: missing final newline")
        if path.suffix != ".md":
            for number, line in enumerate(data.decode("utf-8").splitlines(), start=1):
                if line != line.rstrip():
                    problems.append(f"{name}:{number}: trailing whitespace")
                    break
                if "\t" in line and name != "Makefile":
                    problems.append(f"{name}:{number}: tab indentation")
                    break
    assert problems == []


def test_readme_counts_pinned() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{len(ENTITIES)} entity types" in readme
    assert f"{len(leaf_commands(build_parser()))} leaf commands" in readme
    # The architecture and data docs state the same entity count;
    # pinning all three keeps the count from drifting in one doc.
    architecture = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    assert f"{len(ENTITIES)} entities" in architecture
    data = (ROOT / "docs" / "DATA.md").read_text(encoding="utf-8")
    assert f"{len(ENTITIES)} entity tables" in data


def test_docs_linked_from_readme_exist() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)]+)\)", readme)
    local = [link for link in links if not link.startswith("http")]
    assert local, "README should link local docs"
    for link in local:
        assert (ROOT / link).exists(), link


def test_documented_commands_exist() -> None:
    commands_doc = (ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
    leaf = set(leaf_commands(build_parser()))
    # Every entity verb named in the reference must be real.
    for entity in ENTITIES:
        assert f"`{entity.cli_name}`" in commands_doc, entity.cli_name
    for command in (
        "session start",
        "session stop",
        "reservation book",
        "settlement generate",
        "invoice generate",
        "api-key issue",
        "transfer import",
        "backup restore",
        "healthcheck",
        "metrics",
        "report run",
    ):
        assert command in leaf
        assert command in commands_doc


def test_examples_execute_green(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    examples = (ROOT / "docs" / "EXAMPLES.md").read_text(encoding="utf-8")
    lines = [line[2:].strip() for line in examples.splitlines() if line.startswith("$ voltline ")]
    assert len(lines) >= 25
    for line in lines:
        argv = shlex.split(line)[1:]  # drop the program name
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        assert code == 0, f"{line}\nstdout: {out.getvalue()}\nstderr: {err.getvalue()}"


def test_no_todo_or_debug_in_source() -> None:
    offenders: list[str] = []
    for path in sorted((ROOT / "src").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for marker in ("TODO", "FIXME", "XXX", "breakpoint"):
            if re.search(rf"\b{marker}\b", text):
                offenders.append(f"{path.relative_to(ROOT)}: {marker}")
        # print is the CLI's output channel in cli.py only; elsewhere it
        # would be a debug leftover bypassing render/logging. The word
        # boundary keeps names like footprint( from matching.
        if path.name != "cli.py" and re.search(r"\bprint\(", text):
            offenders.append(f"{path.relative_to(ROOT)}: print(")
    assert offenders == []


def test_version_single_source() -> None:
    import voltline

    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{voltline.__version__}"' in pyproject
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"[{voltline.__version__}]" in changelog
