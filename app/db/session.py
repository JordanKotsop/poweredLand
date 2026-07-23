from __future__ import annotations

import os

from sqlalchemy import Engine, create_engine

_DEFAULT_URL = "postgresql+psycopg://rtb:rtb@localhost:5432/rtb"


def get_engine() -> Engine:
    return create_engine(os.environ.get("DATABASE_URL", _DEFAULT_URL))
