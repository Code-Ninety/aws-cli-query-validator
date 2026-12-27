"""The command: reads files, prints what is found, answers with an exit code."""

from collections.abc import Sequence
from typing import BinaryIO, TextIO

NOTHING_FOUND, FOUND, COULD_NOT_RUN = 0, 1, 2
MAX_BYTES = 8_000_000


def run(arguments: Sequence[str], stdin: BinaryIO, stdout: TextIO, stderr: TextIO) -> int:
    """Run the command and return its exit code. Wrong arguments leave through ``SystemExit``."""
    raise NotImplementedError
