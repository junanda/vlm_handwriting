"""Imports only point inwards: entrypoints -> services -> adapters -> domain."""

import ast
from pathlib import Path

import pytest

from app.config import ROOT

APP = ROOT / "app"
LAYERS = {  # layer: (layers it may import, third-party packages it may not)
    "domain": ({"domain"}, {"fastapi", "starlette", "asyncpg", "aio_pika", "openai", "PIL"}),
    "adapters": ({"adapters", "domain", "config"}, {"fastapi", "starlette"}),
    "services": ({"services", "adapters", "domain", "config"}, {"fastapi", "starlette", "asyncpg", "aio_pika", "openai"}),
    "entrypoints": ({"entrypoints", "services", "adapters", "domain", "config"}, {"openai"}),
}


def imports(path: Path) -> set[str]:
    """Absolute names of everything the file imports, also inside functions."""
    package = path.relative_to(ROOT).parent.parts
    out = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = ".".join(package[:len(package) - node.level + 1]) if node.level else ""
            module = ".".join(filter(None, (base, node.module)))
            out |= {f"{module}.{a.name}" for a in node.names}
    return out


@pytest.mark.parametrize("layer", LAYERS)
def test_layer_only_imports_inwards(layer):
    allowed, banned = LAYERS[layer]
    files = list((APP / layer).rglob("*.py"))
    assert len(files) > 1
    for path in files:
        for name in imports(path):
            top, *rest = name.split(".")
            assert top not in banned, f"{path.relative_to(ROOT)} imports {name}"
            assert top != "app" or rest[0] in allowed, f"{path.relative_to(ROOT)} imports {name}"


def test_pipeline_does_not_know_the_model_client():
    assert "app.adapters.vlm.VLMClient" in imports(APP / "entrypoints" / "worker.py")
    assert not any("vlm" in name for name in imports(APP / "services" / "pipeline.py"))


def test_every_module_is_in_a_layer():
    assert {p.name for p in APP.iterdir() if p.name != "__pycache__"} == {"__init__.py", "config.py", *LAYERS}
