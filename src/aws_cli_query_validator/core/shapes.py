"""What is known about a value before it exists: a string, a list of objects, an object with fields.

``Unknown`` stands for everything that is not known. Nothing is ever reported about it.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, TypeAlias


@dataclass(frozen=True, slots=True)
class Unknown:
    """A value nothing is known about."""


@dataclass(frozen=True, slots=True)
class Scalar:
    """A plain value. ``time`` is a point in time, which the AWS CLI may print as text or number."""

    kind: Literal["string", "number", "boolean", "null", "time"]


@dataclass(frozen=True, slots=True)
class ListOf:
    """A list whose items all have one shape."""

    item: "Shape"


@dataclass(frozen=True, slots=True)
class MapOf:
    """An object with free names, such as tags by name, whose values all have one shape."""

    value: "Shape"


@dataclass(frozen=True, slots=True, eq=False)
class Record:
    """An object with fixed names. Two records are equal only when they are the same one."""

    where: str
    """How to reach it in the answer, such as ``Reservations[].Instances[]``; empty at the top."""
    fields: Mapping[str, "Shape"]
    left_out: frozenset[str] = field(default=frozenset())
    """Names that AWS returns but the AWS CLI drops when it collects the pages of an answer."""


Shape: TypeAlias = Unknown | Scalar | ListOf | MapOf | Record


# true and false are numbers to Python, so they are asked for first.
_SCALARS: tuple[tuple[type, Scalar], ...] = (
    (type(None), Scalar("null")),
    (bool, Scalar("boolean")),
    (int, Scalar("number")),
    (float, Scalar("number")),
    (str, Scalar("string")),
)


def shape_of(value: object) -> Shape:
    """Return the shape of a JSON value, such as the text between backticks in a query.

    The items of a list are joined with ``join``; an empty list is ``ListOf(Unknown())``.
    A number is ``int`` or ``float``. Objects become a ``Record`` with an empty ``where``.
    """
    if isinstance(value, list):
        item: Shape = Scalar("null")
        for one in value:
            item = join(item, shape_of(one))
        return ListOf(item if value else Unknown())
    if isinstance(value, dict):
        return Record("", {name: shape_of(one) for name, one in value.items()})
    for kind, scalar in _SCALARS:
        if isinstance(value, kind):
            return scalar
    return Unknown()


def join(first: Shape, second: Shape) -> Shape:
    """Return a shape that both fit: the same shape when they are equal, else ``Unknown``.

    ``null`` joined with anything gives the other one. Lists and maps join their contents.
    """
    if first in (second, Scalar("null")):
        return second
    if second == Scalar("null"):
        return first
    if isinstance(first, ListOf) and isinstance(second, ListOf):
        return ListOf(join(first.item, second.item))
    if isinstance(first, MapOf) and isinstance(second, MapOf):
        return MapOf(join(first.value, second.value))
    return Unknown()
