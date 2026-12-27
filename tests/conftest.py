"""Loaded before the tests."""

import signal

import pytest
from hypothesis import settings

# A busy computer is no fault of the code. Tests of speed measure the time themselves.
settings.register_profile("no-deadline", deadline=None)
settings.load_profile("no-deadline")


@pytest.fixture(autouse=True)
def _ctrl_c() -> None:
    """Give Ctrl+C its usual effect: some shells and tools ignore it for what they start."""
    signal.signal(signal.SIGINT, signal.default_int_handler)
