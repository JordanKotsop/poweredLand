"""Unit test for power_options' input guard. No DB: the guard must fire
before registry.load()/pack.grid() ever run, so this never touches PostGIS.
"""
import pytest

from app.core.tools import power_options


def test_power_options_rejects_non_positive_target_mw():
    with pytest.raises(ValueError, match="target_mw must be positive"):
        power_options("UK", 57.0, -2.0, 0)


def test_power_options_rejects_negative_target_mw():
    with pytest.raises(ValueError, match="target_mw must be positive"):
        power_options("UK", 57.0, -2.0, -10.0)
