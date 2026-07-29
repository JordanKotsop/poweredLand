"""Pin the architecture's most valuable invariant: app/core never statically
imports app/packs, the Anthropic SDK, or app/query. Country facts must only ever
reach core through the pack contract (app.core.pack.CountryPack) via
app.core.registry's dynamic import_module lookup -- never a static
`from app.packs import ...`; LLM access must stay behind an injected boundary.
"""
from __future__ import annotations

from pathlib import Path

_CORE_ROOT = Path(__file__).resolve().parent.parent.parent / "app" / "core"
_FORBIDDEN = (
    "from app.packs",
    "import app.packs",
    "from app import packs",
    "import anthropic",
    "from anthropic",
    "from app.query",
    "import app.query",
    "from app import query",
)


def test_core_never_statically_imports_packs():
    violations = []
    for path in sorted(_CORE_ROOT.rglob("*.py")):
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            stripped = line.strip()
            if any(stripped.startswith(f) for f in _FORBIDDEN):
                violations.append(f"{path.relative_to(_CORE_ROOT.parent.parent)}:{lineno}: {stripped}")
    assert not violations, "app/core must not import app/packs directly:\n" + "\n".join(violations)
