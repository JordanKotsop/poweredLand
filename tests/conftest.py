import pytest

from app.db.session import get_engine


@pytest.fixture
def db_engine():
    return get_engine()
