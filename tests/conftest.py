"""Loaded before the tests."""

import signal

from hypothesis import settings

# A shell that starts the tests in the background ignores Ctrl+C, and so would every process
# started here. The tests of Ctrl+C need the usual behaviour.
signal.signal(signal.SIGINT, signal.default_int_handler)

# A busy computer is no fault of the code. Tests of speed measure the time themselves.
settings.register_profile("no-deadline", deadline=None)
settings.load_profile("no-deadline")
