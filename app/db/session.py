from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import Engine, create_engine

_DEFAULT_URL = "postgresql+psycopg://rtb:rtb@localhost:5432/rtb"


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Return a process-wide cached Engine (one pool for repeated pack calls).

    The DATABASE_URL env var is read once, on first call, and then cached.
    If DATABASE_URL changes at runtime (e.g. tests pointing at a different
    database), call `get_engine.cache_clear()` before the next call so the
    new URL takes effect.
    """
    return create_engine(os.environ.get("DATABASE_URL", _DEFAULT_URL))
