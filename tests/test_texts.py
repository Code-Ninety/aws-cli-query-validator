import time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from aws_cli_query_validator.core.texts import Kind, Piece, shell_pieces


def found(content: str, kind: Kind) -> list[str]:
    """The words of each piece, which must stand in the file where the piece says."""
    pieces = shell_pieces(content, kind)
    for piece in pieces:
        there = content[piece.start : piece.start + len(piece.text)]
        assert len(there) == len(piece.text)
        assert all(ours in (theirs, " ") for ours, theirs in zip(piece.text, there, strict=True))
    return [" ".join(piece.text.split()) for piece in pieces if piece.readable]


def test_a_shell_script_is_one_piece() -> None:
    assert shell_pieces("a\nb", "shell") == [Piece(0, "a\nb")]


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("aws a\n", []),
        ("```sh\na\n```\n", ["a"]),
        ("```bash\na\nb\n```\n", ["a b"]),
        ("x\n\n```console\n$ a\nout it's\n$ b \\\n  c\nout\n```\n", ["a b \\ c"]),
        ("~~~ shell\na\n~~~\n", ["a"]),
        ("````sh\na\n```\nb\n````\n", ["a ``` b"]),
        ("```sh\na\n```\n```zsh\nb\n```\n", ["a", "b"]),
        ("- x\n\n  ```sh\n  a\n  ```\n", ["a"]),
        ("```python\naws a\n```\n", []),
        ("```\naws a\n```\n", ["aws a"]),
        ("```\n$ aws a\nout\n```\n", ["aws a"]),
        ("```\nout\n```\n", []),
        ("```sh\nno end", ["no end"]),
        ("```SH\na\n```\n", ["a"]),
        ("```sh title=x\na\n```\n", ["a"]),
        ("```sh\r\na\r\n```\r\n", ["a"]),
        ("```sh\n```\n", []),
    ],
)
def test_markdown(content: str, expected: list[str]) -> None:
    assert found(content, "markdown") == expected


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("run: aws a\n", ["aws a"]),
        ("- run: aws a # it's\n", ["aws a # it's"]),
        ("- aws a\n- aws b\n", ["aws a", "aws b"]),
        ("run: |\n  aws a\n  aws b\nname: c\n", ["aws a aws b", "c"]),
        ("- run: |-\n    aws a\n\n    aws b\n  name: c\n", ["aws a aws b", "c"]),
        ("- |\n  aws a\n- aws b\n", ["aws a", "aws b"]),
        ("run: |2  # x\n  aws a\n", ["aws a"]),
        ('run: "aws a"\n', ["aws a"]),
        ("run: 'aws a'\n", ["aws a"]),
        ("run: aws a\n  --b c\nname: d\n", ["aws a --b c", "d"]),
        ("a:\n  b:\n    - aws c\n", ["aws c"]),
        ("UserData:\n  Fn::Sub: |\n    aws a\n", ["aws a"]),
        ("a: &x {b: aws c}\n", []),
        ("run: |\r\n  aws a\r\n  aws b\r\n", ["aws a aws b"]),
        ("# run: aws a\n", []),
        ("", []),
    ],
)
def test_yaml(content: str, expected: list[str]) -> None:
    assert found(content, "yaml") == expected


def test_a_folded_text_is_one_line_and_a_literal_one_is_not() -> None:
    [folded] = shell_pieces("run: >\n  aws a\n  --b\n", "yaml")
    [literal] = shell_pieces("run: |\n  aws a\n  --b\n", "yaml")
    assert "\n" not in folded.text.strip()
    assert "\n" in literal.text.strip()


@pytest.mark.parametrize(
    "content", ['run: "aws a --query \\"b\\""\n', "run: 'aws a --query ''b'''\n"]
)
def test_quotes_with_escapes_are_named_as_unreadable(content: str) -> None:
    [piece] = shell_pieces(content, "yaml")
    assert not piece.readable
    assert "--query" in piece.text
    assert content.startswith(piece.text[:4], piece.start)


PIECES = st.sampled_from(
    [*"ab \n\t\r'\"`~|>-:#{}&\\$", "```", "```sh\n", "\n```\n", "run: |\n  ", "- ", "aws a", "$ "]
)


@given(
    st.lists(PIECES, max_size=25).map("".join) | st.text(), st.sampled_from(["markdown", "yaml"])
)
def test_any_text_is_read_and_every_piece_has_its_place(content: str, kind: Kind) -> None:
    found(content, kind)
    starts = [piece.start for piece in shell_pieces(content, kind)]
    assert starts == sorted(starts)


@pytest.mark.slow
@pytest.mark.parametrize("kind", ["markdown", "yaml"])
@pytest.mark.parametrize(
    "line",
    [
        "```sh\n",
        "a: |\n",
        "- - - - ",
        " ",
        "\n",
        "a: b\n",
        "a: ",
        "`",
        "- run: 'a\n",
        '"',
        "$ a \\\n",
    ],
)
def test_long_texts_are_read_in_time(line: str, kind: Kind) -> None:
    content = line * (1_000_000 // len(line))
    start = time.process_time()
    shell_pieces(content, kind)
    assert time.process_time() - start < 5
