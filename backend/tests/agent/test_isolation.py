"""ai/ must never import from backend/ and must never touch the database or the settings itself."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

AI_DIR = Path(__file__).resolve().parents[3] / "ai"
AI_FILES = sorted(AI_DIR.rglob("*.py"))

# Top-level modules that belong to the backend (the package is called "app"; "backend" is the folder).
BACKEND_MODULES = {"app", "backend", "tests"}
# Libraries that would let ai/ reach a database or a secret on its own.
FORBIDDEN_MODULES = {"psycopg", "psycopg2", "asyncpg", "pydantic_settings", "dotenv"}


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.add(node.module.split(".")[0])
    return modules


def test_there_are_ai_files_to_check() -> None:
    assert len(AI_FILES) >= 8


@pytest.mark.parametrize("path", AI_FILES, ids=lambda p: str(p.relative_to(AI_DIR.parent)))
def test_ai_does_not_import_from_backend(path: Path) -> None:
    assert not imported_modules(path) & BACKEND_MODULES


@pytest.mark.parametrize("path", AI_FILES, ids=lambda p: str(p.relative_to(AI_DIR.parent)))
def test_ai_has_no_database_driver_or_settings_loader(path: Path) -> None:
    assert not imported_modules(path) & FORBIDDEN_MODULES


@pytest.mark.parametrize("path", AI_FILES, ids=lambda p: str(p.relative_to(AI_DIR.parent)))
def test_ai_never_creates_an_engine_or_reads_the_environment(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    assert "create_engine" not in source and "os.environ" not in source and "getenv" not in source


def test_only_the_query_service_imports_ai() -> None:
    backend_app = AI_DIR.parent / "backend" / "app"
    importers = {
        str(p.relative_to(backend_app))
        for p in backend_app.rglob("*.py")
        if "ai" in imported_modules(p)
    }
    assert importers == {"services/query_service.py"}
