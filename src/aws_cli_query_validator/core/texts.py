"""Finds the shell texts in Markdown and YAML files."""

import itertools
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, TypeAlias

from aws_cli_query_validator.core.query import HOLE

Kind: TypeAlias = Literal["shell", "markdown", "yaml"]


@dataclass(frozen=True, slots=True)
class Piece:
    """A shell text inside a file.

    ``text`` is as long as the part of the file it stands for: its character ``i`` stands at
    ``start + i`` in the file. What does not belong to the script is blanked out, and what a
    template fills in, such as ``{{ x }}``, is made of ``HOLE``.
    """

    start: int
    text: str
    readable: bool = True
    """False for a YAML text in quotes that cannot be read place by place."""


def shell_pieces(content: str, kind: Kind) -> list[Piece]:
    """Return the shell texts of a file in their order. A shell script is one piece."""
    content = _TEMPLATES[kind].sub(lambda found: HOLE * len(found[0]), content)
    if kind == "shell":
        return [Piece(0, content)]
    pieces = _markdown(content) if kind == "markdown" else _Yaml(content).pieces()
    return [piece for piece in pieces if piece.text.strip()]


# What is filled in before a shell sees the text, so also between single quotes.
_BRACES = r"\$?\{\{(?:[^{}\n]|\{[^{}\n]*\}|\}(?!\}))*+\}\}"
_TEMPLATES: dict[Kind, re.Pattern[str]] = {
    # Ansible, Jinja, Helm; GitHub with a dollar.
    "shell": re.compile(_BRACES),
    # Placeholders of a page: <instance-id>.
    "markdown": re.compile(rf"{_BRACES}|(?<!<)<[A-Za-z](?:[\w .:/-]*\w)?>"),
    # CircleCI, GitLab, CloudFormation and Azure Pipelines.
    "yaml": re.compile(
        rf"{_BRACES}|<<[ \t]*[\w.-]+[ \t]*>>|\$\[\[[^\[\]\n]*\]\]|\$\{{[\w.:]+\}}|\$\([\w.]+\)"
    ),
}
_SHELLS = frozenset({"sh", "bash", "zsh", "shell", "console", "shell-session", "terminal"})
_FENCE = re.compile(r"[ \t]*(`{3,}|~{3,})(.*)")
_CALLS_AWS = re.compile(r"^[ \t]*(?:\$ +)?aws(?:[ \t]|\r?$)", re.MULTILINE)
_PROMPTED = re.compile(r"^[ \t]*\$ ", re.MULTILINE)


def _lines(content: str) -> Iterator[tuple[int, str]]:
    """Return each line without its end, with the place where it begins."""
    start = 0
    for line in content.split("\n"):
        yield start, line.removesuffix("\r")
        start += len(line) + 1


def _markdown(content: str) -> Iterator[Piece]:
    fence, language, begin = "", "", 0
    for start, line in _lines(content):
        found = _FENCE.fullmatch(line)
        if not fence:
            if found and not (found[1][0] == "`" and "`" in found[2]):
                fence = found[1]
                language = next(iter(found[2].split()), "").lower()
                begin = min(start + len(line) + 1, len(content))
        elif found and found[1].startswith(fence) and not found[2].strip():
            yield from _block(begin, content[begin:start], language)
            fence = ""
    if fence:
        yield from _block(begin, content[begin:], language)


def _block(start: int, text: str, language: str) -> Iterator[Piece]:
    """Return the script in one fenced block, if it is one."""
    if language not in _SHELLS and (language or not _CALLS_AWS.search(text)):
        return
    yield Piece(start, _prompted_only(text) if _PROMPTED.search(text) else text)


def _prompted_only(text: str) -> str:
    """Blank the output in a console block: keep the lines after a ``$`` and what they go on to."""
    kept = []
    goes_on = False
    for line in text.split("\n"):
        prompt = _PROMPTED.match(line)
        if prompt:
            kept.append(" " * prompt.end() + line[prompt.end() :])
        else:
            kept.append(line if goes_on else " " * len(line))
        goes_on = bool(prompt or goes_on) and line.removesuffix("\r").endswith("\\")
    return "\n".join(kept)


_DASHES = re.compile(r"[ \t]*(?:-(?:[ \t]+|$))*")
_KEY = re.compile(r"""(?:(?:"[^"]*"|'[^']*')[ \t]*|(?:[^:'"{}\[\]|#]|:(?!\s|$))++):(?:[ \t]+|$)""")
_PROPERTIES = re.compile(r"(?:[&!]\S*(?:[ \t]+|$))*")
_BLOCK = re.compile(r"([|>])[-+0-9]*(?:[ \t]+(?:#.*)?)?")


def _past(pattern: re.Pattern[str], line: str, column: int) -> int:
    """Return the column after what the pattern matches at this one."""
    found = pattern.match(line, column)
    return found.end() if found else column


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


class _Yaml:
    """Reads the texts of a YAML file line by line. Lists and mappings in brackets are not read."""

    def __init__(self, content: str) -> None:
        self.content = content
        self.lines = list(_lines(content))
        self.next = 0
        self.unclosed: set[str] = set()

    def pieces(self) -> Iterator[Piece]:
        while self.next < len(self.lines):
            start, line = self.lines[self.next]
            self.next += 1
            yield from self.value(start, line)

    def value(self, start: int, line: str) -> Iterator[Piece]:
        """Return the text that begins on this line."""
        column = _past(_DASHES, line, 0)
        # The column the further lines of the text must be indented beyond.
        parent = line[:column].rfind("-")
        if key := _KEY.match(line, column):
            parent, column = column, key.end()
        elif parent < 0:
            parent = _indent(line) - 1
        column = _past(_PROPERTIES, line, column)
        value = line[column:]
        if not value or value[0] in "#{[*":
            return
        if block := _BLOCK.fullmatch(value):
            yield from self.block(parent, folded=block[1] == ">")
        elif value[0] in "'\"" and value[0] not in self.unclosed:
            yield from self.quoted(start + column, value[0])
        else:
            yield self.plain(start + column, start + len(line), parent)

    def block(self, parent: int, *, folded: bool) -> Iterator[Piece]:
        first = self.next
        last = first - 1
        while self.next < len(self.lines):
            line = self.lines[self.next][1]
            if line.strip():
                if _indent(line) <= parent:
                    break
                last = self.next
            self.next += 1
        if last >= first:
            begin = self.lines[first][0]
            end = self.lines[last][0] + len(self.lines[last][1])
            text = self.content[begin:end]
            yield Piece(begin, _fold(text) if folded else text)

    def plain(self, begin: int, end: int, parent: int) -> Piece:
        while self.next < len(self.lines):
            start, line = self.lines[self.next]
            text = line.strip()
            if not text or text.startswith("#") or _indent(line) <= parent:
                break
            end = start + len(line)
            self.next += 1
        return Piece(begin, _fold(self.content[begin:end]))

    def quoted(self, opening: int, quote: str) -> Iterator[Piece]:
        pattern = r"''|'" if quote == "'" else r'\\.|"'
        escaped = False
        for found in re.compile(pattern, re.DOTALL).finditer(self.content, opening + 1):
            if found[0] != quote:
                escaped = True
                continue
            while self.next < len(self.lines) and self.lines[self.next][0] <= found.start():
                self.next += 1
            if escaped:
                yield Piece(opening, self.content[opening : found.end()], readable=False)
            else:
                yield Piece(opening + 1, _fold(self.content[opening + 1 : found.start()]))
            return
        # Never closed: do not look for the end of this kind of quote again.
        self.unclosed.add(quote)


def _fold(text: str) -> str:
    """Join the lines of a folded text with blanks; an empty line still ends a command."""
    lines = text.split("\n")
    parts = [lines[0]]
    for before, line in itertools.pairwise(lines):
        parts.append(" " if before.strip() and line.strip() else "\n")
        parts.append(line)
    return "".join(parts)
