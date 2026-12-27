"""Follows a query through the shape of an answer and reports what can never work."""

import difflib
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import TYPE_CHECKING

from aws_cli_query_validator.core.functions import (
    BOOLEAN,
    FUNCTIONS,
    SORTING,
    Function,
    fits,
    kind_of,
    refusal,
    words,
)
from aws_cli_query_validator.core.query import HOLE, Node
from aws_cli_query_validator.core.shapes import (
    ListOf,
    MapOf,
    Record,
    Scalar,
    Shape,
    Unknown,
    join,
    shape_of,
)

if TYPE_CHECKING:
    from collections.abc import Callable

MAX_SORTED = 50
"""After so many mistakes in one query the names that do exist are no longer sorted."""

_UNORDERED = frozenset({"boolean", "null", "list", "object"})
_KEYWORDS = frozenset({"true", "false", "null"})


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
    walk = _Walk()
    shape = walk.visit(node, answer)
    return Outcome(shape, tuple(sorted(walk.problems, key=lambda problem: problem.at)))


def closest(name: str, names: "list[str]") -> tuple[str, ...]:
    """Sort names by likeness to ``name``: other capitals first, then likeness, then as given."""
    return _closest(name, tuple(names))


@lru_cache(maxsize=1024)
def _closest(name: str, names: tuple[str, ...]) -> tuple[str, ...]:
    wanted = name.lower()
    matcher = difflib.SequenceMatcher(b=wanted)

    def unlikeness(other: str) -> tuple[bool, float]:
        matcher.set_seq1(other.lower())
        return other.lower() != wanted, -matcher.ratio()

    return tuple(sorted(names, key=unlikeness))


def _is_silent(shape: Shape) -> bool:
    """Whether nothing is to be said about what stands after this value."""
    return isinstance(shape, Unknown) or shape == Scalar("null")


def _hint(node: Node, *, is_value: bool) -> str:
    """Return the advice for a name that was meant as a value of a comparison or a function."""
    if node.source in _KEYWORDS:
        return f"; the value is written `{node.source}`, in backticks"
    if node.source.startswith('"') or is_value:
        return f"; a text is written '{node.value}'"
    return ""


class _Walk:
    """Follows a query part by part and collects the problems."""

    def __init__(self) -> None:
        self.problems: list[Problem] = []

    def visit(self, node: Node, shape: Shape) -> Shape:
        visit: Callable[[Node, Shape], Shape] = getattr(self, f"_{node.kind}")
        return visit(node, shape)

    def _report(self, at: int, code: str, message: str, names: tuple[str, ...] = ()) -> Unknown:
        self.problems.append(Problem(at, code, message, names))
        return Unknown()

    def _closest(self, name: str, names: Iterable[str]) -> tuple[str, ...]:
        if len(self.problems) < MAX_SORTED:
            return closest(name, list(names))
        return tuple(names)

    def _identity(self, _: Node, shape: Shape) -> Shape:
        return shape

    _current = _identity

    def _field(self, node: Node, shape: Shape) -> Shape:
        name = str(node.value)
        if _is_silent(shape):
            return Unknown()
        if isinstance(shape, MapOf):
            return shape.value
        if isinstance(shape, Record):
            if name in shape.fields:
                return shape.fields[name]
            names = self._closest(name, shape.fields)
            if name in shape.left_out:
                message = (
                    f'"{name}" is left out when the AWS CLI collects all pages; '
                    "--no-paginate keeps it"
                )
                return self._report(node.at, "left-out-by-paging", message, names)
            where = shape.where or "the answer"
            message = f'"{name}" is not in {where}'
            return self._report(node.at, "unknown-field", message, names)
        message = f'"{name}" gives nothing here: it stands after {words(str(kind_of(shape)))}'
        names = ()
        if isinstance(shape, ListOf) and isinstance(shape.item, Record):
            names = self._closest(name, shape.item.fields)
            if name in shape.item.fields:
                message += f"; write [].{name}"
        return self._report(node.at, "not-an-object", message, names)

    def _chain(self, node: Node, shape: Shape) -> Shape:
        for child in node.children:
            shape = self.visit(child, shape)
        return shape

    _subexpression = _pipe = _index_expression = _chain

    def _not_a_list(self, at: int, sign: str, shape: Shape) -> Unknown:
        if _is_silent(shape):
            return Unknown()
        message = f"{sign} gives nothing here: it stands after {words(str(kind_of(shape)))}"
        return self._report(at, "not-a-list", message)

    def _index(self, node: Node, shape: Shape) -> Shape:
        if isinstance(shape, ListOf):
            return shape.item
        return self._not_a_list(node.at, f"[{node.value}]", shape)

    def _slice(self, node: Node, shape: Shape) -> Shape:
        if isinstance(node.value, tuple) and node.value[2] == 0:
            return self._report(node.at, "wrong-arguments", "a slice cannot have the step 0")
        if isinstance(shape, ListOf):
            return shape
        return self._not_a_list(node.at, "[:]", shape)

    def _flatten(self, node: Node, shape: Shape) -> Shape:
        left = self.visit(node.children[0], shape)
        if not isinstance(left, ListOf):
            return self._not_a_list(node.children[0].at, "[]", left)
        return left.item if isinstance(left.item, ListOf) else left

    def _projection(self, node: Node, shape: Shape) -> Shape:
        source, right = node.children
        left = self.visit(source, shape)
        if isinstance(left, ListOf):
            return ListOf(self.visit(right, left.item))
        # A flatten or a slice on the left has already said what is wrong.
        self._not_a_list(source.at, "[*]", left)
        return ListOf(self.visit(right, Unknown()))

    def _value_projection(self, node: Node, shape: Shape) -> Shape:
        source, right = node.children
        left = self.visit(source, shape)
        if isinstance(left, MapOf):
            return ListOf(self.visit(right, left.value))
        if not isinstance(left, Record) and not _is_silent(left):
            message = f"* gives nothing here: it stands after {words(str(kind_of(left)))}"
            self._report(source.at, "not-an-object", message)
        return ListOf(self.visit(right, Unknown()))

    def _filter_projection(self, node: Node, shape: Shape) -> Shape:
        source, right, condition = node.children
        left = self.visit(source, shape)
        if not isinstance(left, ListOf):
            self._not_a_list(source.at, "[?...]", left)
            left = ListOf(Unknown())
        before = len(self.problems)
        self.visit(condition, left.item)
        if source.kind == "filter_projection" and isinstance(left.item, ListOf):
            found = self.problems[before:]
            lost = [p for p in found if p.code == "not-an-object" and _AFTER_A_LIST in p.message]
            if lost:
                del self.problems[before:]
                self._report(lost[0].at, "filter-after-filter", _SECOND_FILTER)
                return ListOf(Unknown())
        return ListOf(self.visit(right, left.item))

    def _advise(self, node: Node, *, is_value: bool) -> None:
        """After a side of a comparison or an argument was visited: a text may be meant."""
        if node.kind == "field" and self.problems:
            problem = self.problems[-1]
            if problem.at == node.at and problem.code == "unknown-field":
                hint = _hint(node, is_value=is_value)
                self.problems[-1] = replace(problem, message=problem.message + hint)

    def _comparator(self, node: Node, shape: Shape) -> Shape:
        first, second = node.children
        left = kind_of(self.visit(first, shape))
        self._advise(first, is_value=False)
        right = kind_of(self.visit(second, shape))
        self._advise(second, is_value=True)
        if node.value in ("eq", "ne"):
            wrong = _never_equal(left, right)
        else:
            wrong = _without_order(left, right)
        if wrong:
            self._report(first.at, "wrong-comparison", wrong)
        return BOOLEAN

    def _either(self, node: Node, shape: Shape) -> Shape:
        first, second = node.children
        return join(self.visit(first, shape), self.visit(second, shape))

    _or_expression = _and_expression = _either

    def _not_expression(self, node: Node, shape: Shape) -> Shape:
        self.visit(node.children[0], shape)
        return BOOLEAN

    def _multi_select_list(self, node: Node, shape: Shape) -> Shape:
        items = [self.visit(child, shape) for child in node.children]
        item = items[0]
        for other in items[1:]:
            item = join(item, other)
        return ListOf(item)

    def _multi_select_dict(self, node: Node, shape: Shape) -> Shape:
        fields = {str(child.value): self.visit(child, shape) for child in node.children}
        return Record("the object made with {...}", fields)

    def _key_val_pair(self, node: Node, shape: Shape) -> Shape:
        return self.visit(node.children[0], shape)

    def _literal(self, node: Node, _: Shape) -> Shape:
        if node.source.startswith("`") and HOLE in node.source:
            return Unknown()
        return shape_of(node.value)

    def _expref(self, node: Node, _: Shape) -> Shape:
        # Only a function can use it, and there it is visited item by item.
        self.visit(node.children[0], Unknown())
        return Unknown()

    def _function_expression(self, node: Node, shape: Shape) -> Shape:
        name = str(node.value)
        function = FUNCTIONS.get(name)
        if function is None:
            message = f"there is no function {name}()"
            names = self._closest(name, FUNCTIONS)
            return self._report(node.at, "unknown-function", message, names)
        wrong = _wrong_call(name, function, node.children)
        if wrong:
            return self._report(node.at, "wrong-arguments", wrong)
        return self._call(node, name, function, shape)

    def _call(self, node: Node, name: str, function: Function, shape: Shape) -> Shape:
        """Visit the arguments, those with & last: they are asked of the items of the list."""
        kinds = function.arguments + function.arguments[-1:] * len(node.children)
        arguments = list(zip(node.children, kinds, strict=False))
        shapes: list[Shape] = [Unknown()] * len(arguments)
        item: Shape = Unknown()
        good = True
        for number, (child, allowed) in enumerate(arguments):
            if allowed == ("expref",):
                continue
            shapes[number] = self.visit(child, shape)
            self._advise(child, is_value=number > 0)
            what = refusal(shapes[number], allowed)
            if what:
                message = f"argument {number + 1} of {name}() cannot be {what}"
                self._report(node.at, "wrong-arguments", message)
                good = False
            elif allowed == ("array",):
                array = shapes[number]
                item = array.item if isinstance(array, ListOf) else Unknown()
        for number, (child, allowed) in enumerate(arguments):
            if allowed != ("expref",):
                continue
            shapes[number] = self.visit(child.children[0], item)
            key = kind_of(shapes[number])
            if name in SORTING and key and not fits(key, ("string", "number")):
                message = f"{name}() cannot sort by {words(key)}"
                self._report(node.at, "wrong-arguments", message)
                good = False
        return function.result(shapes) if good else Unknown()


_AFTER_A_LIST = "it stands after a list"
_SECOND_FILTER = (
    "this filter is asked of whole lists, because it follows another filter; "
    "write [] after the first one: [?...][]"
)


def _wrong_call(name: str, function: Function, children: tuple[Node, ...]) -> str | None:
    """Return what is wrong with the number of arguments or with the places of ``&``."""
    wanted, given = len(function.arguments), len(children)
    if given < wanted or (given > wanted and not function.variadic):
        at_least = "at least " if function.variadic else ""
        plural = "" if wanted == 1 else "s"
        return f"{name}() takes {at_least}{wanted} argument{plural}, not {given}"
    kinds = function.arguments + function.arguments[-1:] * given
    for number, (child, allowed) in enumerate(zip(children, kinds, strict=False), start=1):
        if (child.kind == "expref") != (allowed == ("expref",)):
            must = "must not" if child.kind == "expref" else "must"
            return f"argument {number} of {name}() {must} begin with &"
    return None


def _never_equal(left: str | None, right: str | None) -> str | None:
    """Return why ``==`` can never hold between the two kinds."""
    if left is None or right is None or "null" in (left, right):
        return None
    if fits(left, (right,)) or fits(right, (left,)):
        return None
    return f"{words(left)} never equals {words(right)}"


def _without_order(left: str | None, right: str | None) -> str | None:
    """Return why the two kinds cannot be compared with ``<`` and its like."""
    for kind in (left, right):
        if kind in _UNORDERED:
            return f"{words(kind)} has no order"
    if {left, right} == {"number", "string"}:
        return "a number and text have no order"
    return None
