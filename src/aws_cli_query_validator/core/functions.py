"""The built-in functions of JMESPath: what each one takes and what it gives back."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from aws_cli_query_validator.core.shapes import (
    ListOf,
    MapOf,
    Record,
    Scalar,
    Shape,
    Unknown,
    join,
)

TEXT, NUMBER, BOOLEAN = Scalar("string"), Scalar("number"), Scalar("boolean")


@dataclass(frozen=True, slots=True)
class Function:
    """The kinds each argument may have, and the result for the shapes of the arguments.

    A kind is ``string``, ``number``, ``object``, ``array``, ``array-string``, ``array-number``,
    ``any`` or ``expref``. For an ``expref`` the result gets what ``&...`` gives for one item.
    """

    arguments: tuple[tuple[str, ...], ...]
    result: Callable[[Sequence[Shape]], Shape]
    variadic: bool = False


def _always(shape: Shape) -> Callable[[Sequence[Shape]], Shape]:
    return lambda _: shape


def _first(shapes: Sequence[Shape]) -> Shape:
    return shapes[0]


def _item(shape: Shape) -> Shape:
    return shape.item if isinstance(shape, ListOf) else Unknown()


def _one_item(shapes: Sequence[Shape]) -> Shape:
    return _item(shapes[0])


def _not_null(shapes: Sequence[Shape]) -> Shape:
    result = shapes[0]
    for shape in shapes[1:]:
        result = join(result, shape)
    return result


def _reverse(shapes: Sequence[Shape]) -> Shape:
    return shapes[0] if isinstance(shapes[0], ListOf) or shapes[0] == TEXT else Unknown()


def _to_array(shapes: Sequence[Shape]) -> Shape:
    if isinstance(shapes[0], ListOf):
        return shapes[0]
    return ListOf(shapes[0])


def _values(shapes: Sequence[Shape]) -> Shape:
    return ListOf(shapes[0].value if isinstance(shapes[0], MapOf) else Unknown())


_ANY = ("any",)
_STRING = ("string",)
_NUMBER = ("number",)
_OBJECT = ("object",)
_ARRAY = ("array",)
_NUMBERS = ("array-number",)
_ORDERED = ("array-number", "array-string")
_EXPREF = ("expref",)

FUNCTIONS: dict[str, Function] = {
    "abs": Function((_NUMBER,), _always(NUMBER)),
    "avg": Function((_NUMBERS,), _always(NUMBER)),
    "ceil": Function((_NUMBER,), _always(NUMBER)),
    "contains": Function((("array", "string"), _ANY), _always(BOOLEAN)),
    "ends_with": Function((_STRING, _STRING), _always(BOOLEAN)),
    "floor": Function((_NUMBER,), _always(NUMBER)),
    "join": Function((_STRING, ("array-string",)), _always(TEXT)),
    "keys": Function((_OBJECT,), _always(ListOf(TEXT))),
    "length": Function((("string", "array", "object"),), _always(NUMBER)),
    "map": Function((_EXPREF, _ARRAY), lambda shapes: ListOf(shapes[0])),
    "max": Function((_ORDERED,), _one_item),
    "max_by": Function((_ARRAY, _EXPREF), lambda shapes: _item(shapes[0])),
    "merge": Function((_OBJECT,), _always(Unknown()), variadic=True),
    "min": Function((_ORDERED,), _one_item),
    "min_by": Function((_ARRAY, _EXPREF), lambda shapes: _item(shapes[0])),
    "not_null": Function((_ANY,), _not_null, variadic=True),
    "reverse": Function((("array", "string"),), _reverse),
    "sort": Function((_ORDERED,), _first),
    "sort_by": Function((_ARRAY, _EXPREF), _first),
    "starts_with": Function((_STRING, _STRING), _always(BOOLEAN)),
    "sum": Function((_NUMBERS,), _always(NUMBER)),
    "to_array": Function((_ANY,), _to_array),
    "to_number": Function((_ANY,), _always(NUMBER)),
    "to_string": Function((_ANY,), _always(TEXT)),
    "type": Function((_ANY,), _always(TEXT)),
    "values": Function((_OBJECT,), _values),
}

SORTING = frozenset({"sort_by", "max_by", "min_by"})
"""Their ``&...`` has to give text or numbers."""

_PLURALS = {
    "string": "texts",
    "number": "numbers",
    "boolean": "true or false values",
    "null": "nulls",
    "time": "times",
    "list": "lists",
    "object": "objects",
}
_WORDS = {
    "string": "text",
    "number": "a number",
    "boolean": "true or false",
    "null": "null",
    "time": "a time",
    "list": "a list",
    "object": "an object",
}


def kind_of(shape: Shape) -> str | None:
    """Return ``string``, ``number``, ..., ``list`` or ``object``; ``None`` when not known."""
    if isinstance(shape, Scalar):
        return shape.kind
    if isinstance(shape, ListOf):
        return "list"
    return "object" if isinstance(shape, MapOf | Record) else None


def words(kind: str) -> str:
    """Return how a kind is called in a message."""
    return _WORDS[kind]


def fits(kind: str, wanted: tuple[str, ...]) -> bool:
    """Whether a value of this kind can be one of the wanted. A time is printed as either."""
    return kind in wanted or (kind == "time" and ("string" in wanted or "number" in wanted))


def refusal(shape: Shape, allowed: tuple[str, ...]) -> str | None:
    """Return what the argument is when the function cannot take it, else ``None``."""
    kind = kind_of(shape)
    if kind is None or "any" in allowed:
        return None
    if kind != "list":
        return None if fits(kind, allowed) else words(kind)
    if "array" in allowed:
        return None
    items = tuple(a.removeprefix("array-") for a in allowed if a.startswith("array-"))
    if not items:
        return words(kind)
    item = kind_of(_item(shape))
    # A list made by a projection holds no nulls, so a list of nulls is an empty one.
    if item is None or item == "null" or fits(item, items):
        return None
    return f"a list of {_PLURALS[item]}"
