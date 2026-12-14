"""Check the direction of dependencies across every package boundary."""

import ast
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path("src/feedback_agent")

# Each layer may import itself and these other layers. Only bootstrap wires everything.
ALLOWED = {
    "domain": set(),
    "ports": {"domain"},
    "application": {"domain", "ports"},
    "adapters": {"domain", "ports", "application"},
    "api": {"domain", "ports", "application", "observability"},
}
PROVIDERS = {
    "aiortc",
    "av",
    "dotenv",
    "httpx",
    "krisp",
    "openai",
    "pipecat",
    "sqlite3",
    "websockets",
    "yaml",
}
HTTP_FRAMEWORKS = {"fastapi", "starlette", "uvicorn"}


def test_inward_imports() -> None:
    violations: list[str] = []
    for path in ROOT.rglob("*.py"):
        layer = path.relative_to(ROOT).parts[0]
        if layer not in ALLOWED:
            continue
        package = ".".join(path.parent.relative_to(ROOT.parent).parts)
        for name in _imports(path.read_text(encoding="utf-8"), package):
            if not _permitted(layer, name):
                violations.append(f"{path} imports {name}")
    assert violations == []


def _permitted(layer: str, name: str) -> bool:
    top, _, rest = name.partition(".")
    if top == "feedback_agent":
        target = rest.partition(".")[0]
        return target == layer or target in ALLOWED[layer]
    if top in PROVIDERS:
        return layer == "adapters"
    if top in HTTP_FRAMEWORKS:
        return layer in {"api", "adapters"}
    return True


def _imports(source: str, package: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            found.update(f"{base}.{alias.name}" for alias in node.names)
    return found


def test_aliases_and_relative_imports_cannot_hide_dependencies() -> None:
    for statement in (
        "from feedback_agent import adapters as backend",
        "from .. import adapters",
        "from ..adapters.storage import sqlite",
        "import feedback_agent.adapters.storage as backend",
        "import sqlite3 as db",
    ):
        names = _imports(statement, "feedback_agent.application")
        assert any(not _permitted("application", name) for name in names), statement
    assert _imports("from . import audio", "feedback_agent.domain") == {
        "feedback_agent.domain.audio"
    }
