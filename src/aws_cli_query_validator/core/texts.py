"""Finds the shell texts in Markdown and YAML files."""

from dataclasses import dataclass
from typing import Literal, TypeAlias

Kind: TypeAlias = Literal["shell", "markdown", "yaml"]


@dataclass(frozen=True, slots=True)
class Piece:
    """A shell text inside a file.

    ``text`` is as long as the part of the file it stands for: its character ``i`` stands at
    ``start + i`` in the file. What does not belong to the script is blanked out.
    """

    start: int
    text: str
    readable: bool = True
    """False for a YAML text in quotes that cannot be read place by place."""


def shell_pieces(content: str, kind: Kind) -> list[Piece]:
    """Return the shell texts of a file in their order. A shell script is one piece."""
    raise NotImplementedError
