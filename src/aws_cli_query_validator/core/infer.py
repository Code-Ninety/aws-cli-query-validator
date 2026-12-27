"""Follows a query through the shape of an answer and reports what can never work."""

from dataclasses import dataclass

from aws_cli_query_validator.core.query import Node
from aws_cli_query_validator.core.shapes import Shape


@dataclass(frozen=True, slots=True)
class Problem:
    """Something in a query that gives nothing or an error, whatever AWS answers."""

    at: int
    code: str
    message: str
    names: tuple[str, ...] = ()
    """The names that do exist at this place, the closest first."""


@dataclass(frozen=True, slots=True)
class Outcome:
    """The shape of the result, and the problems in the order of their place in the query."""

    shape: Shape
    problems: tuple[Problem, ...]


def follow(node: Node, answer: Shape) -> Outcome:
    """Return what the query makes of the answer.

    After a problem the shape goes on as ``Unknown``, so that one mistake is reported once.
    """
    raise NotImplementedError


def closest(name: str, names: "list[str]") -> tuple[str, ...]:
    """Sort names by likeness to ``name``: other capitals first, then likeness, then as given."""
    raise NotImplementedError
