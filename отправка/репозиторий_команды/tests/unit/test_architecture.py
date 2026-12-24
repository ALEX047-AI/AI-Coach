"""Направления зависимостей из docs/ARCHITECTURE.md."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parents[2] / "src" / "ai_coach"
HEAVY = {"PySide6", "pyqtgraph", "cv2", "mediapipe", "sqlite3", "httpx", "keyring"}


def imports(package: str) -> set[str]:
    out: set[str] = set()
    for f in (SRC / package).rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                out |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                out |= {f"{node.module}.{a.name}" for a in node.names} | {node.module}
    return out


def internal(package: str) -> set[str]:
    names = {i.split(".")[1] for i in imports(package) if i.startswith("ai_coach.")}
    return {n for n in names if (SRC / n).is_dir()} - {package}


def test_domain_depends_on_nothing():
    assert internal("domain") == set()


@pytest.mark.parametrize(
    ("package", "allowed"),
    [
        ("biomechanics", {"domain"}),
        ("exercises", {"domain", "biomechanics"}),
        ("feedback", {"domain"}),
        ("storage", {"domain", "vision", "infrastructure"}),
    ],
)
def test_core_layers(package, allowed):
    assert internal(package) <= allowed


@pytest.mark.parametrize("package", ["domain", "biomechanics", "exercises", "feedback", "workouts", "analytics"])
def test_core_has_no_heavy_libraries(package):
    assert not {i.split(".")[0] for i in imports(package)} & HEAVY


def test_only_ui_uses_qt():
    for package in [p.name for p in SRC.iterdir() if (p / "__init__.py").exists() and p.name != "ui"]:
        assert not {i for i in imports(package) if i.startswith(("PySide6", "pyqtgraph"))}, package


def test_no_cycles_between_packages():
    graph = {p.name: internal(p.name) for p in SRC.iterdir() if (p / "__init__.py").exists()}
    done: set[str] = set()
    while ready := [n for n, deps in graph.items() if n not in done and deps <= done]:
        done |= set(ready)
    assert set(graph) == done, {n: graph[n] - done for n in graph.keys() - done}


def test_exercise_library_document_is_current():
    import subprocess
    import sys

    root = SRC.parents[1]
    p = subprocess.run(
        [sys.executable, str(root / "scripts" / "build_exercise_docs.py"), "--check"],
        capture_output=True,
        check=False,
    )
    assert p.returncode == 0
