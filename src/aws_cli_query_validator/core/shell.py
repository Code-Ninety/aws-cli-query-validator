"""Reads the commands in a shell script without running anything."""

import re
from dataclasses import dataclass, field
from typing import Literal

from aws_cli_query_validator.core.query import HOLE

MAX_NESTING = 20
"""How deep commands inside commands are read, as in ``$(... $(...))``."""


@dataclass(frozen=True, slots=True)
class Hole:
    """A place in a word that the shell fills in: a variable, or the output of a command."""

    index: int
    """Which character of the word's ``text`` stands for it (a ``HOLE``)."""
    kind: Literal["variable", "command", "backticks"]
    """``backticks``: a command in backticks inside double quotes."""


@dataclass(frozen=True, slots=True)
class Word:
    """One word as the command receives it, without quotes and backslashes."""

    text: str
    at: tuple[int, ...]
    """For each character of ``text`` its place in the script, and one more for the word's end."""
    holes: tuple[Hole, ...] = ()


@dataclass(frozen=True, slots=True)
class Command:
    """One command with its words. Redirections and their targets are left out."""

    words: tuple[Word, ...]
    closed: bool = True
    """False when the text ends inside a quote or bracket of this command."""


def read_commands(script: str) -> list[Command]:
    """Return every command, also those inside ``$(...)`` and backticks, by the place they begin.

    Comments and the text of here-documents are skipped. Any text is accepted.
    """
    reader = _Reader(script)
    reader.commands(0, None)
    return sorted(reader.found, key=lambda command: command.words[0].at[0])


_BLANKS = " \t\r"
_ENDS_A_WORD = _BLANKS + "\n;&|()<>"
_CONTINUATION = re.compile(r"\\\r?\n")
_REDIRECTION = re.compile(r"<<<|<<-|<<|<>|<&|<|>>|>&|>\||>|&>>|&>")
# Blanks, a line that goes on, a comment, and arithmetic such as ``((x << 2))``. Arithmetic with
# ``$(...)`` in it is read as commands, which finds those inside.
_PASSED_OVER = re.compile(
    r"[ \t\r]+|\\\r?\n|#[^\n]*|\(\((?:[^()\n`$]|\$(?!\()|\([^()\n`]*\))*+\)\)"
)
# Two words side by side are no arithmetic: ``$((aws ...) | jq)`` holds commands.
_COMMANDS_IN_BRACKETS = re.compile(r"\$\(\([ \t]*[A-Za-z_/][\w./=-]*+[ \t]+[\w\"'$/]")
_VARIABLE = re.compile(r"[A-Za-z_]\w*|[0-9@?#$*!-]", re.ASCII)
_ESCAPE = re.compile(
    r"x[0-9a-fA-F]{1,2}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8}|[0-7]{1,3}|c.|.", re.DOTALL
)
_BACKTICK = re.compile(r"\\.|`", re.DOTALL)
_QUOTE = re.compile(r'\\.|"', re.DOTALL)


@dataclass(slots=True)
class _Letters:
    """A word while it is being read."""

    characters: list[str] = field(default_factory=list)
    at: list[int] = field(default_factory=list)
    holes: list[Hole] = field(default_factory=list)
    started: bool = False
    quoted: bool = False
    closed: bool = True

    def add(self, character: str, at: int) -> None:
        self.characters.append(character)
        self.at.append(at)
        self.started = True

    def fill(self, kind: Literal["variable", "command", "backticks"], at: int) -> None:
        self.holes.append(Hole(len(self.characters), kind))
        self.add(HOLE, at)

    def word(self, end: int) -> Word:
        return Word("".join(self.characters), (*self.at, end), tuple(self.holes))


@dataclass(slots=True)
class _Line:
    """The command that is being read."""

    words: list[Word] = field(default_factory=list)
    closed: bool = True
    redirection: str = ""
    """The operator whose target comes next."""
    digits_end: int = -1
    """Where the last word ends if it is digits only, as in ``2>``."""
    documents: list[str] = field(default_factory=list)
    """The delimiters of here-documents whose text has not come yet."""


class _Reader:
    def __init__(self, script: str) -> None:
        self.script = script
        self.end = len(script)
        self.depth = 0
        self.found: list[Command] = []

    def commands(self, pos: int, closer: str | None) -> tuple[int, bool]:
        """Read commands up to ``closer``; return the place after it and whether it was there."""
        line = _Line()
        brackets = 0
        while pos < self.end:
            character = self.script[pos]
            if skip := _PASSED_OVER.match(self.script, pos, self.end):
                pos = skip.end()
            elif (operator := self.redirection(pos)) is not None:
                if line.digits_end == pos:
                    line.words.pop()
                line.redirection = operator
                pos += len(operator)
            elif character == "\n":
                # The here-documents of the line begin here.
                pos = self.skip_documents(pos + 1, line.documents)
                line = self.finish(line)
            elif character in ";&|()":
                line = self.finish(line, documents=line.documents)
                pos += 1
                if character == ")" and not brackets and closer:
                    return pos, True
                brackets = max(brackets + (character == "(") - (character == ")"), 0)
            else:
                pos = self.word(pos, line)
        self.finish(line)
        return pos, closer is None

    def redirection(self, pos: int) -> str | None:
        found = _REDIRECTION.match(self.script, pos, self.end)
        if not found or self.script.startswith(("<(", ">("), pos, self.end):
            return None
        return found[0]

    def finish(self, line: _Line, documents: list[str] | None = None) -> _Line:
        """Keep the command; return an empty one, with the here-documents still to come."""
        if line.words:
            self.found.append(Command(tuple(line.words), line.closed))
        return _Line(documents=documents or [])

    def skip_documents(self, pos: int, documents: list[str]) -> int:
        """Pass over the text of the here-documents that the last line began."""
        for delimiter in documents:
            while pos < self.end:
                found = self.script.find("\n", pos, self.end)
                stop = self.end if found < 0 else found
                text = self.script[pos:stop]
                pos = min(stop + 1, self.end)
                if text.strip() == delimiter:
                    break
        return pos

    def word(self, pos: int, line: _Line) -> int:
        letters = _Letters()
        begin = pos
        while pos < self.end:
            if self.script.startswith(("<(", ">("), pos, self.end):
                pos = self.substitution(pos, pos + 2, letters)
            elif self.script[pos] in _ENDS_A_WORD:
                break
            else:
                pos = self.piece(pos, letters)
        line.closed = line.closed and letters.closed
        if not letters.started:
            return pos
        if line.redirection:
            if line.redirection in ("<<", "<<-"):
                line.documents.append("".join(letters.characters).strip())
            line.redirection = ""
            return pos
        line.words.append(letters.word(pos))
        digits = not letters.quoted and self.script[begin:pos].isdigit()
        line.digits_end = pos if digits else -1
        return pos

    def piece(self, pos: int, letters: _Letters) -> int:
        """Read what begins at ``pos`` outside quotes."""
        character = self.script[pos]
        if character == "\\":
            return self.backslash(pos, letters)
        if character == "'":
            return self.single_quotes(pos + 1, letters)
        if character == '"':
            return self.double_quotes(pos + 1, letters)
        if character == "`":
            return self.backticks(pos, letters, "command")
        if character == "$":
            return self.dollar(pos, letters, quoted=False)
        letters.add(character, pos)
        return pos + 1

    def backslash(self, pos: int, letters: _Letters) -> int:
        if skip := _CONTINUATION.match(self.script, pos, self.end):
            return skip.end()
        letters.quoted = True
        if pos + 1 >= self.end:
            return pos + 1
        letters.add(self.script[pos + 1], pos + 1)
        return pos + 2

    def single_quotes(self, pos: int, letters: _Letters) -> int:
        letters.started = letters.quoted = True
        found = self.script.find("'", pos, self.end)
        stop = self.end if found < 0 else found
        for at in range(pos, stop):
            letters.add(self.script[at], at)
        if found < 0:
            letters.closed = False
            return stop
        return stop + 1

    def double_quotes(self, pos: int, letters: _Letters) -> int:
        letters.started = letters.quoted = True
        while pos < self.end:
            character = self.script[pos]
            if character == '"':
                return pos + 1
            if skip := _CONTINUATION.match(self.script, pos, self.end):
                pos = skip.end()
            elif character == "`":
                pos = self.backticks(pos, letters, "backticks")
            elif character == "$":
                pos = self.dollar(pos, letters, quoted=True)
            else:
                if character == "\\" and pos + 1 < self.end and self.script[pos + 1] in '$`"\\':
                    pos += 1
                letters.add(self.script[pos], pos)
                pos += 1
        letters.closed = False
        return pos

    def dollar(self, pos: int, letters: _Letters, *, quoted: bool) -> int:
        after = self.script[pos + 1] if pos + 1 < self.end else ""
        if not quoted and after in ("'", '"'):
            # ``$'...'`` has its own escapes; of ``$"..."`` only the dollar goes.
            return self.ansi_quotes(pos + 2, letters) if after == "'" else pos + 1
        if self.script.startswith("$((", pos, self.end) and not _COMMANDS_IN_BRACKETS.match(
            self.script, pos, self.end
        ):
            letters.fill("variable", pos)
            return self.brackets(pos + 3, "()", 2, letters, quoted=quoted)
        if after == "(":
            return self.substitution(pos, pos + 2, letters)
        if after == "{":
            letters.fill("variable", pos)
            return self.brackets(pos + 2, "{}", 1, letters, quoted=quoted)
        if name := _VARIABLE.match(self.script, pos + 1, self.end):
            letters.fill("variable", pos)
            return name.end()
        letters.add("$", pos)
        return pos + 1

    def ansi_quotes(self, pos: int, letters: _Letters) -> int:
        """Read ``$'...'``."""
        letters.started = letters.quoted = True
        while pos < self.end:
            character = self.script[pos]
            if character == "'":
                return pos + 1
            if character != "\\":
                letters.add(character, pos)
                pos += 1
            elif escape := _ESCAPE.match(self.script, pos + 1, self.end):
                if escape[0] in "'\"\\?":
                    letters.add(escape[0], pos + 1)
                else:
                    letters.fill("variable", pos)
                pos = escape.end()
            else:
                pos += 1
        letters.closed = False
        return pos

    def substitution(self, at: int, pos: int, letters: _Letters) -> int:
        """Read ``$(...)`` or ``<(...)``, whose commands begin at ``pos``."""
        letters.fill("command", at)
        if self.depth >= MAX_NESTING:
            return self.brackets(pos, "()", 1, letters, quoted=False)
        self.depth += 1
        pos, closed = self.commands(pos, ")")
        self.depth -= 1
        letters.closed = letters.closed and closed
        return pos

    def backticks(self, at: int, letters: _Letters, kind: Literal["command", "backticks"]) -> int:
        letters.fill(kind, at)
        stop = next(
            (
                found.start()
                for found in _BACKTICK.finditer(self.script, at + 1, self.end)
                if found[0] == "`"
            ),
            -1,
        )
        if stop < 0:
            letters.closed = False
            stop = self.end
        if self.depth < MAX_NESTING:
            outer, self.end = self.end, stop
            self.depth += 1
            self.commands(at + 1, None)
            self.depth -= 1
            self.end = outer
        return min(stop + 1, self.end)

    def brackets(
        self, pos: int, pair: str, open_now: int, letters: _Letters, *, quoted: bool
    ) -> int:
        """Pass over ``${...}`` or ``$((...))``, reading only the commands inside."""
        while pos < self.end and open_now:
            character = self.script[pos]
            if character == "\\":
                pos = min(pos + 2, self.end)
            elif character == "'" and not quoted:
                pos = self.single_quotes(pos + 1, _Letters()) if letters.closed else self.end
                letters.closed = letters.closed and self.script[pos - 1] == "'"
            elif character == '"':
                pos = self.quotes_in_brackets(pos + 1, letters)
            elif self.script.startswith("$(", pos, self.end) and not self.script.startswith(
                "$((", pos, self.end
            ):
                pos = self.substitution_in_brackets(pos, letters)
            else:
                open_now += (character == pair[0]) - (character == pair[1])
                pos += 1
        letters.closed = letters.closed and not open_now
        return pos

    def quotes_in_brackets(self, pos: int, letters: _Letters) -> int:
        if self.depth < MAX_NESTING:
            inside = _Letters()
            self.depth += 1
            pos = self.double_quotes(pos, inside)
            self.depth -= 1
            letters.closed = letters.closed and inside.closed
            return pos
        for found in _QUOTE.finditer(self.script, pos, self.end):
            if found[0] == '"':
                return found.end()
        letters.closed = False
        return self.end

    def substitution_in_brackets(self, pos: int, letters: _Letters) -> int:
        if self.depth >= MAX_NESTING:
            # Its bracket is counted like any other.
            return pos + 1
        inside = _Letters()
        pos = self.substitution(pos, pos + 2, inside)
        letters.closed = letters.closed and inside.closed
        return pos
