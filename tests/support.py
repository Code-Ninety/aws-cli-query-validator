"""Shared by the tests: the official cases, shapes made from data, and jmespath.py as a witness."""

import json
import warnings
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from jmespath.parser import Parser
from jmespath.visitor import TreeInterpreter

from aws_cli_query_validator.core.query import Node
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

OFFICIAL = Path(__file__).parent / "official"


def official_cases() -> list[tuple[Any, dict[str, Any]]]:
    """Each official JMESPath case with the data it is asked of."""
    suites = json.loads((OFFICIAL / "jmespath.json").read_text("utf-8"))
    return [(suite["given"], case) for suite in suites for case in suite["cases"]]


def merged(values: list[Any], where: str = "") -> Shape:
    """The shape that all values have: objects give one record with the names of all of them."""
    if values and all(isinstance(value, dict) for value in values):
        names = sorted({name for value in values for name in value})
        return Record(
            where,
            {
                name: merged([v[name] for v in values if name in v], f"{where}.{name}")
                for name in names
            },
        )
    if values and all(isinstance(value, list) for value in values):
        items = [item for value in values for item in value]
        return ListOf(merged(items, f"{where}[]") if items else Unknown())
    shape: Shape = Unknown()
    for number, value in enumerate(values):
        one = Unknown() if isinstance(value, dict | list) else shape_of(value)
        shape = join(shape, one) if number else one
    return shape


def admits(shape: Shape, value: Any) -> bool:
    """Whether a value can have this shape. ``null`` is possible everywhere."""
    if value is None or isinstance(shape, Unknown):
        return True
    if isinstance(shape, ListOf):
        return isinstance(value, list) and all(admits(shape.item, item) for item in value)
    if isinstance(shape, MapOf):
        return isinstance(value, dict) and all(admits(shape.value, v) for v in value.values())
    if isinstance(shape, Record):
        return isinstance(value, dict) and all(
            name in shape.fields and admits(shape.fields[name], v) for name, v in value.items()
        )
    return shape == Scalar("time") or shape_of(value) == shape


def compiled(query: str) -> Any:
    """The tree of jmespath.py, which is what the AWS CLI works with."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return Parser().parse(query).parsed


def pairs(theirs: Any, ours: Node) -> Iterator[tuple[Any, Node]]:
    """Walk both trees side by side."""
    yield theirs, ours
    if theirs["type"] != "slice":
        for one, other in zip(theirs["children"], ours.children, strict=True):
            yield from pairs(one, other)


class Witness(TreeInterpreter):
    """Runs a query with jmespath.py and remembers what every name in it gave."""

    def __init__(self) -> None:
        super().__init__()
        self.gave: dict[int, list[Any]] = {}

    def visit_field(self, node: Any, value: Any) -> Any:
        result = super().visit_field(node, value)
        self.gave.setdefault(id(node), []).append(result)
        return result
