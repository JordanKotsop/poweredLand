"""Pack discovery/loading by country code. INVARIANT: knows module paths only,
never country facts."""
from __future__ import annotations

from importlib import import_module

from app.core.pack import CountryPack

_PACK_MODULES: dict[str, str] = {
    "UK": "app.packs.uk",
    # "PL" and "US" stubs are registered in Phase 7.
}


class UnknownPackError(KeyError):
    pass


def load(code: str) -> CountryPack:
    module_path = _PACK_MODULES.get(code.upper())
    if module_path is None:
        raise UnknownPackError(f"No country pack registered for {code!r}")
    module = import_module(module_path)
    pack = module.get_pack()
    if not isinstance(pack, CountryPack):
        raise TypeError(f"{module_path}.get_pack() does not satisfy CountryPack")
    return pack
