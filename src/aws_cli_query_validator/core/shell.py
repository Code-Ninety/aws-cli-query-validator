"""Reads the commands in a shell script without running anything."""

from dataclasses import dataclass
from typing import Literal

MAX_NESTING = 20
"""How deep commands inside commands are read, as in ``$(... $(...))``."""


@dataclass(frozen=True, slots=True)
class Hole:
    """A place in a word that the shell fills in: a variable, or the output of a command."""

    index: int
    """Which character of the word's ``text`` stands for it (a ``HOLE``)."""
    kind: Literal["variable", "command", "backticks"]
    """``backticks``: a command in backticks inside double quotes."""


@dataclass(frozen=True, slots=True)
class Word:
    """One word as the command receives it, without quotes and backslashes."""

    text: str
    at: tuple[int, ...]
    """For each character of ``text`` its place in the script, and one more for the word's end."""
    holes: tuple[Hole, ...] = ()


@dataclass(frozen=True, slots=True)
class Command:
    """One command with its words. Redirections and their targets are left out."""

    words: tuple[Word, ...]
    closed: bool = True
    """False when the text ends inside a quote or bracket of this command."""


def read_commands(script: str) -> list[Command]:
    """Return every command, also those inside ``$(...)`` and backticks, by the place they begin.

    Comments and the text of here-documents are skipped. Any text is accepted.
    """
    raise NotImplementedError
