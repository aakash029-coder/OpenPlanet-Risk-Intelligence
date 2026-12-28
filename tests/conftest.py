"""Pytest configuration for the OpenPlanet test suite."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _disable_offline_climate_cube_by_default(monkeypatch):
    """Default CLIMATE_CUBE_ENABLED=0 so mock-Open-Meteo tests stay deterministic
    even when the gitignored climate_cube_11k.parquet file exists locally.
    Cube-specific tests opt in explicitly via monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1").
    """
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "0")


def pytest_addoption(parser):
    parser.addoption(
        "--run-live",
        action="store_true",
        default=False,
        help="Recompute the global-accuracy panel from live ERA5/CMIP6/World Bank/DEM "
             "APIs instead of the committed fixture.",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "live: marks tests that hit live external APIs (use with --run-live).",
    )
