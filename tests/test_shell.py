import shlex
import time

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from aws_cli_query_validator.core.query import HOLE
from aws_cli_query_validator.core.shell import MAX_NESTING, Command, Hole, read_commands


def texts(script: str) -> list[list[str]]:
    return [[word.text for word in command.words] for command in read_commands(script)]


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("", []),
        ("\n \t\n", []),
        ("a b  c\n", [["a", "b", "c"]]),
        ("a\nb", [["a"], ["b"]]),
        ("a\r\nb\r\n", [["a"], ["b"]]),
        ("a 'b c' d", [["a", "b c", "d"]]),
        ("a 'b\nc'", [["a", "b\nc"]]),
        ("a ''", [["a", ""]]),
        ('a ""', [["a", ""]]),
        ("a b'c'\"d\"e", [["a", "bcde"]]),
        ('a "b\\"c\\\\d\\e"', [["a", 'b"c\\d\\e']]),
        ("a b\\ c \\'", [["a", "b c", "'"]]),
        ("a 'b\\'", [["a", "b\\"]]),
        ("a \\\n  b", [["a", "b"]]),
        ("a \\\r\n  b", [["a", "b"]]),
        ("a b\\\nc", [["a", "bc"]]),
        ('a "b\\\nc"', [["a", "bc"]]),
        ("a $'b\\'c' d", [["a", "b'c", "d"]]),
        ('a $"b" c', [["a", "b", "c"]]),
        ("a # b 'c\nd", [["a"], ["d"]]),
        ("a b#c", [["a", "b#c"]]),
        ("# it's\na", [["a"]]),
        ("a; b && c || d | e & f", [["a"], ["b"], ["c"], ["d"], ["e"], ["f"]]),
        ("(a b); { c; }", [["a", "b"], ["{", "c"], ["}"]]),
        ("a > f b", [["a", "b"]]),
        ("a >f 2>&1 b", [["a", "b"]]),
        ("a &> f b", [["a", "b"]]),
        ("a >> 'f g' < h b", [["a", "b"]]),
        ("a 2>/dev/null b", [["a", "b"]]),
        ("a <<< 'b' c", [["a", "c"]]),
        ("a <<E b\nit's\nE\nc", [["a", "b"], ["c"]]),
        ("a <<'E F'\nx\nE F\nb", [["a"], ["b"]]),
        ("a <<-'E'\n\tit's\n\tE\nc", [["a"], ["c"]]),
        ('a << "E" <<F\nx"\nE\ny"\nF\nc', [["a"], ["c"]]),
        ("a <<E\nnever ends", [["a"]]),
        ("a <<E; b\nx\nE\nc", [["a"], ["b"], ["c"]]),
        ("a b>f c", [["a", "b", "c"]]),
        ("a>f b", [["a", "b"]]),
        ("a '2'>f \\3>f $'4'>f \"5\">f", [["a", "2", "3", "4", "5"]]),
        ("a $'' $\"\"", [["a", "", ""]]),
        ('a "\\$', [["a", "$"]]),
        ('a "\\X"', [["a", "\\X"]]),
        ("a $", [["a", "$"]]),
        ('a "b\\', [["a", "b\\"]]),
        ("a) b", [["a"], ["b"]]),
        ("a $'", [["a", ""]]),
        ("a $'b\\", [["a", "b"]]),
        ("a $ b", [["a", "$", "b"]]),
        ('a "$"', [["a", "$"]]),
        ("if a; then b; fi", [["if", "a"], ["then", "b"], ["fi"]]),
        ("X=1 a", [["X=1", "a"]]),
        ("(( x << 2 ))\na", [["a"]]),
        ("for ((i=(1<<3); i<9; i++)); do a; done", [["for"], ["do", "a"], ["done"]]),
        ("((a b) | c)", [["a", "b"], ["c"]]),
        ("\N{GRINNING FACE} a", [["\N{GRINNING FACE}", "a"]]),
    ],
)
def test_words(script: str, expected: list[list[str]]) -> None:
    assert texts(script) == expected


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("a $b", [["a", "~"]]),
        ("a ${b}c", [["a", "~c"]]),
        ("a ${b:-'}'}c", [["a", "~c"]]),
        ("a ${{ b.c }} d", [["a", "~", "d"]]),
        ("a $1$@$?$#$$", [["a", "~~~~~"]]),
        ('a "b $c d"', [["a", "b ~ d"]]),
        ("a 'b $c'", [["a", "b $c"]]),
        ('a "\\$b"', [["a", "$b"]]),
        ("a $((1 + (2))) b", [["a", "~", "b"]]),
        ("a $(b c) d", [["a", "~", "d"], ["b", "c"]]),
        ('a "$(b "c d")"', [["a", "~"], ["b", "c d"]]),
        ("a=$(b $(c))", [["a=~"], ["b", "~"], ["c"]]),
        ("a `b c` d", [["a", "~", "d"], ["b", "c"]]),
        ("a `b \\\n c`", [["a", "~"], ["b", "c"]]),
        ('a "x `b` y"', [["a", "x ~ y"], ["b"]]),
        ("a <(b c) d", [["a", "~", "d"], ["b", "c"]]),
        ("a >(b c) d", [["a", "~", "d"], ["b", "c"]]),
        ("a `` b", [["a", "~", "b"]]),
        ('a "$((b + \' ))" c', [["a", "~", "c"]]),
        ("a ${b:-''} c", [["a", "~", "c"]]),
        ("a $'\\X'", [["a", "~"]]),
        ("a $'b\\tc'", [["a", "b~c"]]),
        ("(( $(a b) > 0 ))", [["~"], ["a", "b"]]),
        ("a=$((b 'c)') | d)", [["a=~"], ["b", "c)"], ["d"]]),
        ("a=$((b=1 c) | d) e", [["a=~", "e"], ["b=1", "c"], ["d"]]),
        ('a "$((b "$c") | d)"', [["a", "~"], ["b", "~"], ["d"]]),
        ("a $((b - c)) $((b -c)) d", [["a", "~", "~", "d"]]),
    ],
)
def test_places_that_the_shell_fills_in(script: str, expected: list[list[str]]) -> None:
    assert texts(script) == [[word.replace("~", HOLE) for word in words] for words in expected]


def test_what_fills_a_place() -> None:
    [command, *_] = read_commands('a "$b `c` $(d) ${e}" `f`')
    holes = [Hole(0, "variable"), Hole(2, "backticks"), Hole(4, "command"), Hole(6, "variable")]
    assert command.words[1].text == f"{HOLE} {HOLE} {HOLE} {HOLE}"
    assert command.words[1].holes == tuple(holes)
    assert command.words[2].holes == (Hole(0, "command"),)


def test_where_every_character_stands() -> None:
    script = 'a  \'b c\'"d\\"e" \\\n  f$g'
    [command] = read_commands(script)
    assert [word.at for word in command.words] == [
        (0, 1),
        (4, 5, 6, 9, 11, 12, 14),
        (19, 20, 22),
    ]


def test_where_what_the_shell_changes_stands() -> None:
    script = "$ $'\\'\\t' \\b $((1)) $'c' a\\"
    [command] = read_commands(script)
    places = [(0, 1), (5, 6, 9), (11, 12), (13, 19), (22, 24), (25, 27)]
    assert [word.at for word in command.words] == places
    assert [hole.kind for word in command.words for hole in word.holes] == ["variable"] * 2


@pytest.mark.parametrize(
    "script",
    [
        "a # b",
        "a <<E\nb",
        "a 'b",
        'a "b',
        'a "b\\\\',
        "a $'b",
        "a $'\\c",
        "a $",
        "a ${b",
        'a ${b:-"c',
        "a $((1",
        "a $(b",
        "a <",
        "a $(b # c",
        "a $(b <<E\nc",
        "a b",
    ],
)
@pytest.mark.parametrize("after", ["", " c'\"\nE\nd", "\n) } '\" # $("])
def test_between_backticks_a_text_is_read_as_if_it_stood_alone(script: str, after: str) -> None:
    alone = read_commands(" " + script)
    inside = [
        command
        for command in read_commands(f"`{script}`{after}")
        if 0 < command.words[0].at[0] <= len(script)
    ]
    assert inside == alone


@pytest.mark.parametrize(
    ("begin", "end"),
    [("a $(", ")"), ('a "$(', ')"'), ("a <(", ")"), ("a ${b:-$(", ")}"), ('a ${b:-"$(', ')"}')],
)
def test_how_deep_commands_are_read(begin: str, end: str) -> None:
    levels = MAX_NESTING // 2 if '-"' in begin else MAX_NESTING
    for depth in (levels - 1, levels, levels + 1, levels + 9):
        script = f"{begin * depth}a x{end * depth}; b"
        commands = texts(script)
        assert commands[-1] == ["b"], script
        assert len(commands) == min(depth, levels) + 2, script
        assert all(command.closed for command in read_commands(script))


@pytest.mark.parametrize("before", ["$(b)", "`b`", '${c:-"d"}'])
def test_what_stands_before_does_not_change_how_deep_commands_are_read(before: str) -> None:
    script = "".join(f"a{level} {before} $(" for level in range(MAX_NESTING + 5))
    names = {words[0] for words in texts(script + ")" * (MAX_NESTING + 5))} - {"b"}
    assert names == {f"a{level}" for level in range(MAX_NESTING + 1)}


def test_quotes_below_the_deepest_level() -> None:
    script = f"{'a $(' * (MAX_NESTING + 1)}b ')'{')' * (MAX_NESTING + 1)}; c"
    assert texts(script)[-1] == ["c"]
    assert not any(command.closed for command in read_commands("$(" * 30 + '${b:-"c'))


def test_backticks_count_as_a_level() -> None:
    for depth in (MAX_NESTING - 1, MAX_NESTING):
        script = f"{'a $(' * depth}a `b`{')' * depth}; c"
        assert (["b"] in texts(script)) is (depth < MAX_NESTING)
    for depth in (MAX_NESTING - 2, MAX_NESTING - 1):
        script = f"{'a $(' * depth}a `b $(c)`{')' * depth}; d"
        assert (["c"] in texts(script)) is (depth < MAX_NESTING - 1)


@pytest.mark.parametrize("part", ["$(b)", "`b`", '${c:-"$(b)"}', "${c:-$(b)}", '"`b`"'])
def test_what_stands_side_by_side_is_not_nested(part: str) -> None:
    script = "a " + " ".join([part] * (3 * MAX_NESTING))
    assert len(read_commands(script)) == 3 * MAX_NESTING + 1


def test_commands_stand_in_the_order_of_the_text() -> None:
    script = "a $(b) 'x' $(c $(d)); e `f`\ng"
    assert [words[0] for words in texts(script)] == list("abcdefg")


@pytest.mark.parametrize(
    ("script", "closed"),
    [
        ("a 'b", False),
        ('a "b', False),
        ("a $(b", False),
        ("a ${b", False),
        ("a `b", False),
        ("a $'b", False),
        ("a $((1", False),
        ('a "$(b")', False),
        ("a 'b'", True),
        ("a \\", True),
    ],
)
def test_a_quote_that_is_not_closed(script: str, closed: bool) -> None:
    assert read_commands(script)[0].closed is closed


def test_only_the_command_that_holds_the_open_quote_is_unclosed() -> None:
    commands = read_commands("a 'b'\nc d\ne 'f\ng")
    assert [command.closed for command in commands] == [True, True, False]


WORDS = st.text(st.sampled_from("ab \"'\\\n$`#;&|<>(){}*\N{GRINNING FACE}"), min_size=1, max_size=8)


@given(st.lists(WORDS, min_size=1, max_size=5))
def test_reads_what_python_has_quoted_for_the_shell(words: list[str]) -> None:
    script = shlex.join(words)
    [command] = read_commands(script)
    assert [word.text for word in command.words] == words
    assert command.closed
    for word in command.words:
        assert not word.holes
        assert [script[at] for at in word.at[:-1]] == list(word.text)


PIECES = st.sampled_from(
    [
        *"ab \n\t\r'\"`$(){}<>&|;#\\=-",
        "$(",
        "${",
        "$((",
        "<<E\n",
        "\nE\n",
        "\\\n",
        "aws ",
        "$'",
        HOLE,
    ]
)
SCRIPTS = st.lists(PIECES, max_size=25).map("".join)


def sound(command: Command, script: str) -> None:
    assert command.words
    for word in command.words:
        assert len(word.at) == len(word.text) + 1
        assert list(word.at) == sorted(word.at)
        assert all(0 <= at <= len(script) for at in word.at)
        assert [word.text[hole.index] for hole in word.holes] == [HOLE] * len(word.holes)
        filled = {hole.index for hole in word.holes}
        for index, character in enumerate(word.text):
            assert index in filled or script[word.at[index]] == character


@given(SCRIPTS | st.text(max_size=30))
@example("$'\\")
@example("a <<")
@example('"$(`')
def test_any_text_is_read(script: str) -> None:
    commands = read_commands(script)
    begins = [command.words[0].at[0] for command in commands]
    assert begins == sorted(begins)
    for command in commands:
        sound(command, script)


@pytest.mark.slow
@pytest.mark.parametrize(
    "script",
    [
        "a " * 225_000,
        "a\n" * 225_000,
        "'" * 499_999,
        '"' * 499_999,
        "`" * 499_999,
        "$(" * 125_000,
        '"$(' * 125_000,
        "`$(" * 125_000,
        "${" * 125_000,
        "$((" * 125_000,
        "(" * 499_999,
        "<(" * 125_000,
        "\\" * 499_999,
        "a <<E\n" * 25_000,
        "a <<E <<E <<E\n" * 25_000,
        "$" * 499_999,
        "#" * 499_999,
    ],
    ids=lambda script: script[:8],
)
def test_long_and_deeply_nested_texts_are_read_in_time(script: str) -> None:
    start = time.process_time()
    read_commands(script)
    assert time.process_time() - start < 30


def test_reading_stops_at_the_deepest_level() -> None:
    script = "a $(" * 200 + "b" + ")" * 200
    assert 10 < len(read_commands(script)) < 50
