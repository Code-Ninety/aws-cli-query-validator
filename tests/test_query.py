import re
import time
import warnings
from typing import Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from jmespath.exceptions import JMESPathError

from aws_cli_query_validator.core.query import (
    HOLE,
    MAX_DEPTH,
    Node,
    QueryError,
    has_open_hole,
    parse,
)
from support import compiled, official_cases, pairs

WHOLE_PIECES = [
    "[]",
    "[?",
    "||",
    "&&",
    "==",
    "'a'",
    '"c"',
    "`1`",
    "`[1]`",
    "length(",
    "sort_by(",
    ",&",
    "[0]",
    "[*]",
    "[1:2]",
    ".a",
]
PIECES = st.sampled_from([*"abc.*@&|!<>=[](){},:'\"`\\-01 \n\N{GRINNING FACE}", *WHOLE_PIECES])
QUERIES = st.lists(PIECES, max_size=14).map("".join) | st.text(max_size=20)


def refused(query: str) -> bool:
    try:
        compiled(query)
    except JMESPathError:
        return True
    return False


def walk(node: Node) -> list[Node]:
    return [node, *(below for child in node.children for below in walk(child))]


def test_official_cases_are_accepted_and_refused_as_the_committee_says() -> None:
    wrong = []
    for _, case in official_cases():
        try:
            parse(case["expression"])
            result = None
        except QueryError as error:
            result = error.code
        if result != ("syntax" if case.get("error") == "syntax" else None):
            wrong.append((case["expression"], result))
    assert not wrong


def check_places(query: str) -> None:
    """Every name and literal stands where the tree says; the tree is that of jmespath.py."""
    for theirs, ours in pairs(compiled(query), parse(query)):
        assert ours.kind == theirs["type"]
        assert 0 <= ours.at <= len(query)
        if ours.kind == "slice":
            assert ours.value == tuple(theirs["children"])
            assert ours.children == ()
        else:
            assert ours.value == theirs.get("value")
        if ours.kind in {"field", "literal", "key_val_pair", "function_expression"}:
            assert ours.source
            assert query.startswith(ours.source, ours.at)
            if ours.kind != "literal":
                again = parse(ours.source)
                assert (again.kind, again.value) == ("field", ours.value)
            else:
                assert parse(ours.source).value == ours.value
        else:
            assert ours.source == ""


def test_places_in_the_official_cases() -> None:
    for _, case in official_cases():
        if case.get("error") != "syntax":
            check_places(case["expression"])


@given(QUERIES)
@example("a.b[?c=='d'].\"e f\" | [0]")
@example("'x'")
@example('"x"')
@example("a.'b\\'c'")
@example("X.Xa")
def test_accepts_and_refuses_what_jmespath_does(query: str) -> None:
    if not refused(query):
        check_places(query)
        return
    with pytest.raises(QueryError) as caught:
        parse(query)
    assert caught.value.code == "syntax"
    assert caught.value.message
    assert 0 <= caught.value.at <= len(query)


@pytest.mark.parametrize(
    ("query", "names"),
    [
        ("Vpcs[].VpcId", [("Vpcs", 0), ("VpcId", 7)]),
        ("a[?b=='c'].d", [("a", 0), ("b", 3), ("c", 6), ("d", 11)]),
        ("a[?b].c[?d].e", [("a", 0), ("b", 3), ("c", 6), ("d", 9), ("e", 12)]),
        (" sort_by( a , &b )", [("sort_by", 1), ("a", 10), ("b", 15)]),
        ('{X:a, "Y z": b}', [("X", 1), ("a", 3), ("Y z", 6), ("b", 13)]),
        ("a.a.a", [("a", 0), ("a", 2), ("a", 4)]),
        ("*.a || `1`", [("a", 2), (1, 7)]),
        ("a\n.b", [("a", 0), ("b", 3)]),
        ("X.Xa", [("X", 0), ("Xa", 2)]),
    ],
)
def test_places_of_names(query: str, names: list[tuple[Any, int]]) -> None:
    found = [(node.value, node.at) for node in walk(parse(query)) if node.source]
    assert sorted(found, key=lambda pair: pair[1]) == names


@pytest.mark.parametrize(
    ("query", "at"),
    [("a.b[]", 2), ("a[?b=='c'][0]", 6), ("[0]", 0), ("a[?b=='c'].d[*]", 11), ("a | [0]", 0)],
)
def test_a_part_without_a_name_stands_at_the_last_name(query: str, at: int) -> None:
    assert parse(query).at == at


@pytest.mark.parametrize(
    ("query", "at", "message"),
    [
        ("", 0, "the query is empty"),
        ("a.", 2, "the query ends too early"),
        ("a[?b=='c'", 9, "the query ends too early"),
        ("a[?b='c']", 4, "a comparison is written =="),
        ("a-b", 1, "a name with - in it needs double quotes"),
        ("a['b]", 2, "' is opened here and not closed"),
        ("a#b", 1, "# has no meaning here"),
        ('"\\x"', 0, 'the text in " is not valid JSON'),
        ("a b", 2, "'b' does not fit here"),
        ("a[*]]", 4, "']' does not fit here"),
        ("a 'b\\'c'", 2, "'b\\'c' does not fit here"),
        ('a "b"', 2, '"b" does not fit here'),
        ("a `1`", 2, "`1` does not fit here"),
        ('a[?b==`"\\x"`]', 6, "the text in ` is not valid JSON"),
        (f"a[{'9' * 5000}]", 0, "a number is too long"),
    ],
)
def test_what_is_wrong_and_where(query: str, at: int, message: str) -> None:
    with pytest.raises(QueryError) as error:
        parse(query)
    assert (error.value.at, error.value.message, error.value.code) == (at, message, "syntax")
    assert str(error.value) == message


@pytest.mark.parametrize(
    "query",
    [
        "a" + "[*]" * 3000,
        "!" * 9000 + "a",
        "[" * 9000,
        "(" * 4000 + "a" + ")" * 4000,
        "{a:" * 3000 + "b" + "}" * 3000,
        "a" + "[?a" * 3000 + "]" * 3000,
        "a" + "|a" * 4000,
        "a" + "||a" * 3000,
        "abs(" * 2000 + "a" + ")" * 2000,
    ],
)
def test_refuses_what_is_nested_too_deeply(query: str) -> None:
    start = time.process_time()
    with pytest.raises(QueryError, match=rf"^nested deeper than {MAX_DEPTH} levels$") as error:
        parse(query)
    assert (error.value.code, error.value.at) == ("too-complex", 0)
    assert time.process_time() - start < 60


def test_reads_what_is_nested_almost_as_deeply_as_allowed() -> None:
    assert parse("a" + "[*]" * (MAX_DEPTH - 10)).kind == "projection"
    assert parse("a" + ".a" * 5000).kind == "subexpression"
    assert parse("[" + ", ".join(["a"] * 3000) + "]").kind == "multi_select_list"


def test_how_deep_a_literal_may_be() -> None:
    for begin, end in ("[", "]"), ('{"a": ', "}"):
        assert parse(f"`{begin * MAX_DEPTH}1{end * MAX_DEPTH}`").kind == "literal"
        with pytest.raises(QueryError, match=r"^nested deeper"):
            parse(f"`{begin * (MAX_DEPTH + 1)}1{end * (MAX_DEPTH + 1)}`")


def test_old_literals_are_read_without_a_warning() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert parse("a[?b==`c`]").children[2].children[1].value == "c"


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("a[?b=='~'].c", False),
        ("a[?b==`~`].c", False),
        ("a[?b=='x~y'].c", False),
        ("a[?b=='it\\'s ~'].c", False),
        ("a.b", False),
        ("", False),
        ("a[~].b", True),
        ("~", True),
        ("a.~", True),
        ('a."~"', True),
        ("a[?b=='c'].~", True),
        ("a[?b==\"it's\" && c=='~'].d", False),
        ("'~' ~ '~'", True),
        ("X[?b=='~'].X", False),
        ("'open ~", False),
        ('a[?b==`["c", ~]`].d', True),
        ('a[?b==`"~"`].c', False),
        ("a[?b==`x\\`~`].c", False),
    ],
)
def test_open_holes(query: str, expected: bool) -> None:
    assert has_open_hole(query.replace("~", HOLE)) is expected


@given(QUERIES)
def test_a_query_without_a_hole_has_no_open_one(query: str) -> None:
    assert not has_open_hole(re.sub(HOLE, "", query))
