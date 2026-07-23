import pytest

from app.core import registry
from app.core.registry import UnknownPackError


def test_load_unknown_code_raises():
    with pytest.raises(UnknownPackError):
        registry.load("XX")
