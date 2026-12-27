"""Commands that stand inside ``${...}`` and ``$((...))``."""

import pytest

from aws_cli_query_validator.core.shell import read_commands


def read(script: str) -> list[tuple[str, bool]]:
    return [
        (" ".join(word.text for word in command.words).replace("\ufffc", "~"), command.closed)
        for command in read_commands(script)
    ]


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("a ${b:-$(c d)} e", [("a ~ e", True), ("c d", True)]),
        ('a ${b:-"$(c d)"} e', [("a ~ e", True), ("c d", True)]),
        ('a "${b:-$(c)}" e', [("a ~ e", True), ("c", True)]),
        ('a "${b:-"x}"}" e', [("a ~ e", True)]),
        ("a ${b:-'}'} e; f", [("a ~ e", True), ("f", True)]),
        ('a "${b:-it\'s}" e; f', [("a ~ e", True), ("f", True)]),
        ("a ${b:-\\}} e", [("a ~ e", True)]),
        ("a ${b:-${c:-$(d)}} e", [("a ~ e", True), ("d", True)]),
        ("a $(( $(c) + (2) )) e", [("a ~ e", True), ("c", True)]),
        ("a $(( $((1)) + 2 )) e", [("a ~ e", True)]),
        ('a ${b:-"$(c \'d)"}', [("a ~", False), ('c d)"}', False)]),
        ('a ${b:-"c', [("a ~", False)]),
        ("a ${b:-'c", [("a ~", False)]),
        ("a ${b:-$(c", [("a ~", False), ("c", True)]),
        ("a $((1 + (2)", [("a ~", False)]),
    ],
)
def test_commands_inside_brackets(script: str, expected: list[tuple[str, bool]]) -> None:
    assert read(script) == expected


@pytest.mark.parametrize(
    "script",
    [
        "$(" * 30 + 'a ${b:-"}"} c' + ")" * 30 + "; d",
        "$(" * 30 + "a ${b:-$(c)}" + ")" * 30 + "; d",
        '${a:-"' * 40 + '"}' * 40 + "; d",
    ],
)
def test_reading_goes_on_after_the_deepest_level(script: str) -> None:
    assert read(script)[-1] == ("d", True)
