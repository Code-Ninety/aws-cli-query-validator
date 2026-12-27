import pytest
from hypothesis import given
from hypothesis import strategies as st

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
from support import admits

TEXT, NUMBER, NULL = Scalar("string"), Scalar("number"), Scalar("null")
JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=3),
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=2), inner, max_size=3)
    ),
    max_leaves=12,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, NULL),
        (True, Scalar("boolean")),
        (0, NUMBER),
        (1.5, NUMBER),
        ("", TEXT),
        ([], ListOf(Unknown())),
        ([1, 2], ListOf(NUMBER)),
        ([None, 2, None], ListOf(NUMBER)),
        ([1, "a"], ListOf(Unknown())),
        ([[1], ["a"]], ListOf(ListOf(Unknown()))),
        (object(), Unknown()),
    ],
)
def test_shape_of(value: object, expected: Shape) -> None:
    assert shape_of(value) == expected


def test_shape_of_an_object() -> None:
    shape = shape_of({"a": 1, "b": ["x"]})
    assert isinstance(shape, Record)
    assert dict(shape.fields) == {"a": NUMBER, "b": ListOf(TEXT)}
    assert shape.where == ""
    assert not shape.left_out


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (TEXT, TEXT, TEXT),
        (TEXT, NUMBER, Unknown()),
        (NULL, NUMBER, NUMBER),
        (NUMBER, NULL, NUMBER),
        (NULL, NULL, NULL),
        (NULL, Unknown(), Unknown()),
        (TEXT, ListOf(TEXT), Unknown()),
        (ListOf(TEXT), ListOf(NULL), ListOf(TEXT)),
        (ListOf(TEXT), ListOf(NUMBER), ListOf(Unknown())),
        (MapOf(NUMBER), MapOf(NUMBER), MapOf(NUMBER)),
        (MapOf(NUMBER), MapOf(TEXT), MapOf(Unknown())),
        (MapOf(TEXT), ListOf(TEXT), Unknown()),
        (MapOf(NULL), MapOf(TEXT), MapOf(TEXT)),
        (MapOf(TEXT), MapOf(NULL), MapOf(TEXT)),
    ],
)
def test_join(first: Shape, second: Shape, expected: Shape) -> None:
    assert join(first, second) == expected


def test_two_records_join_only_when_they_are_the_same() -> None:
    one, other = Record("a", {"x": TEXT}), Record("a", {"x": TEXT})
    assert join(one, one) is one
    assert join(one, other) == Unknown()
    assert join(ListOf(one), ListOf(one)) == ListOf(one)


@given(st.lists(JSON, max_size=4))
def test_every_value_fits_its_shape_and_the_joined_one(values: list[object]) -> None:
    shape: Shape = NULL
    for value in values:
        assert admits(shape_of(value), value)
        shape = join(shape, shape_of(value))
    assert all(admits(shape, value) for value in values)
