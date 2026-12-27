"""Reads a JMESPath query with the parser of the AWS CLI and finds the place of every name in it."""

from dataclasses import dataclass

MAX_DEPTH = 250
"""How deep the parts of a query may be nested."""

HOLE = "\ufffc"
"""Stands in a text where the shell puts in something that is not known, such as a variable."""


@dataclass(frozen=True, slots=True)
class Node:
    """One part of a query.

    ``kind`` and ``children`` are those of jmespath.py: ``field``, ``subexpression``, ``projection``
    and so on. The one change: a ``slice`` has no children, its three
    numbers are its ``value``.
    """

    kind: str
    at: int
    """Where its own name or literal begins. For a part without one: where the last name or literal
    in it begins, or else the last one before it, or 0."""
    value: object = None
    """The name, the literal's value, the comparator (``eq``, ``lt``, ...) or the index."""
    children: tuple["Node", ...] = ()
    source: str = ""
    """The name or literal as it is written, with its quotes."""


class QueryError(Exception):
    """The text is not a JMESPath expression, or it is nested too deeply."""

    def __init__(self, message: str, at: int, code: str = "syntax") -> None:
        """Keep what is wrong, where (counted from 0) and the code of the finding."""
        super().__init__(message)
        self.message = message
        self.at = at
        self.code = code


def parse(query: str) -> Node:
    """Return the query as a tree. Raise ``QueryError`` exactly when jmespath.py refuses it.

    A query that is nested deeper than ``MAX_DEPTH`` is refused with the code ``too-complex``.
    """
    raise NotImplementedError


def has_open_hole(query: str) -> bool:
    """Whether a ``HOLE`` stands outside the literals ``'...'`` and those in backticks."""
    raise NotImplementedError
