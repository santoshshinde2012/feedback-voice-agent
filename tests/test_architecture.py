"""Dependency direction: domain and application stay inward."""

import ast
from pathlib import Path

ROOT = Path("src/feedback_agent")

FORBIDDEN = {
    "feedback_agent.domain": (
        "feedback_agent.adapters",
        "feedback_agent.api",
        "feedback_agent.application",
        "feedback_agent.bootstrap",
        "feedback_agent.ports",
        "pipecat",
        "fastapi",
        "starlette",
        "openai",
        "sqlite3",
        "httpx",
        "krisp",
    ),
    "feedback_agent.ports": (
        "feedback_agent.adapters",
        "feedback_agent.api",
        "feedback_agent.application",
        "feedback_agent.bootstrap",
        "pipecat",
        "fastapi",
        "starlette",
        "openai",
        "sqlite3",
        "httpx",
    ),
    "feedback_agent.application": (
        "feedback_agent.adapters",
        "feedback_agent.api",
        "feedback_agent.bootstrap",
        "pipecat",
        "fastapi",
        "starlette",
        "openai",
        "sqlite3",
        "httpx",
        "yaml",
    ),
    "feedback_agent.api": (
        "feedback_agent.adapters",
        "feedback_agent.bootstrap",
        "pipecat",
        "openai",
        "sqlite3",
        "httpx",
        "yaml",
    ),
}


def test_inward_imports() -> None:
    violations: list[str] = []
    for path in ROOT.rglob("*.py"):
        module = _module_name(path)
        package = module.rpartition(".")[0]
        rules = _rules_for(module)
        if not rules:
            continue
        for imported in _imports(path, package):
            for banned in rules:
                if imported == banned or imported.startswith(banned + "."):
                    violations.append(f"{module} imports {imported}")
    assert violations == []


def _rules_for(module: str) -> tuple[str, ...]:
    for prefix, rules in FORBIDDEN.items():
        if module == prefix or module.startswith(prefix + "."):
            return rules
    return ()


def _module_name(path: Path) -> str:
    relative = path.relative_to(ROOT.parent)
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _imports(path: Path, package: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module)
        elif isinstance(node, ast.ImportFrom) and node.level > 0:
            parts = package.split(".")
            base = parts[: len(parts) - (node.level - 1)]
            if node.module:
                found.add(".".join([*base, *node.module.split(".")]))
            else:
                found.add(".".join(base))
    return found
