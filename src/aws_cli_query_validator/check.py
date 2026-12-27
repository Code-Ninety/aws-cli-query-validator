"""Checks a query or a whole script: joins the parts of this package."""

import re
from bisect import bisect_right
from dataclasses import dataclass

from aws_cli_query_validator.answers import (
    NotDescribed,
    answer,
    collected_answer,
    is_collected,
    possible_answer,
)
from aws_cli_query_validator.core.call import Call, Unread, read_call
from aws_cli_query_validator.core.infer import Problem, follow
from aws_cli_query_validator.core.query import QueryError, has_open_hole, parse
from aws_cli_query_validator.core.shapes import Shape
from aws_cli_query_validator.core.shell import Word, read_commands
from aws_cli_query_validator.core.texts import Kind, Piece, shell_pieces

MAX_LENGTH = 2_000_000
"""The longest script that is read, in characters."""
MAX_QUERY = 10_000
"""The longest query that is read, in characters."""


@dataclass(frozen=True, slots=True)
class Finding:
    """One mistake. Lines and columns start at 1."""

    line: int
    column: int
    code: str
    message: str
    names: tuple[str, ...] = ()
    """The names that do exist at this place, the closest first."""


@dataclass(frozen=True, slots=True)
class Skipped:
    """A command with ``--query`` that was not checked, and why."""

    line: int
    column: int
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class Report:
    """What was found in a script, in the order of the text."""

    checked: int
    findings: tuple[Finding, ...]
    skipped: tuple[Skipped, ...]


def check_query(
    service: str, operation: str, query: str, *, collected: bool = True
) -> list[Finding]:
    """Check one query against what ``aws <service> <operation>`` returns.

    ``collected=False`` stands for ``--no-paginate``. Raises ``LookupError`` for a command that
    botocore does not describe.

    >>> [found] = check_query("ec2", "describe-vpcs", "Vpcs[].VpcID")
    >>> found.column, found.code, found.names[0]
    (8, 'unknown-field', 'VpcId')
    """
    shape = collected_answer(service, operation) if collected else answer(service, operation)
    lines = _Lines(query)
    return [_finding(lines, problem.at, problem) for problem in _problems(query, shape)]


def check_script(text: str, kind: Kind = "shell") -> Report:
    r"""Check every ``aws ... --query`` in a script. Nothing in it is run.

    >>> report = check_script("aws ec2 describe-vpcs --query 'Vpcs[].VpcID'\n")
    >>> report.checked, report.findings[0].line, report.findings[0].column
    (1, 1, 39)
    """
    if len(text) > MAX_LENGTH:
        message = f"The script is longer than {MAX_LENGTH} characters."
        raise ValueError(message)
    script = _Script(text)
    for piece in shell_pieces(text, kind):
        script.read(piece)
    return script.report()


_AWS = re.compile(r"\baws\b")
_QUERY_OPTION = re.compile(r"--query(?![\w-])")
_COMPARATORS = ("=", "<", ">")


class _Lines:
    """Turns a place in a text into its line and column."""

    def __init__(self, text: str) -> None:
        self.starts = [0, *(found.end() for found in re.finditer("\n", text))]

    def place(self, at: int) -> tuple[int, int]:
        line = bisect_right(self.starts, at)
        return line, at - self.starts[line - 1] + 1


def _finding(lines: _Lines, at: int, problem: Problem) -> Finding:
    return Finding(*lines.place(at), problem.code, problem.message, problem.names)


def _problems(query: str, shape: Shape) -> tuple[Problem, ...]:
    """Return what is wrong with a query, given the shape of the answer it reads."""
    if len(query) > MAX_QUERY:
        message = f"the query is longer than {MAX_QUERY} characters"
        return (Problem(0, "too-complex", message),)
    try:
        return follow(parse(query), shape).problems
    except QueryError as error:
        return (Problem(error.at, error.code, error.message),)
    except RecursionError:
        # Not from the command; a caller of the library may have used up Python's stack.
        return (Problem(0, "too-complex", "nested too deeply for the stack that is left"),)


def _run_by_shell(query: Word) -> int | None:
    """Return where backticks begin that stand for a value but are run as a command."""
    for hole in query.holes:
        before = query.text[max(hole.index - 80, 0) : hole.index].rstrip()
        if hole.kind == "backticks" and before.endswith(_COMPARATORS):
            return hole.index
    return None


class _Script:
    """Collects what the commands of a script give."""

    def __init__(self, text: str) -> None:
        self.lines = _Lines(text)
        self.checked = 0
        self.findings: list[Finding] = []
        self.skipped: list[Skipped] = []

    def report(self) -> Report:
        findings = sorted(self.findings, key=lambda found: (found.line, found.column))
        skipped = sorted(self.skipped, key=lambda left: (left.line, left.column))
        return Report(self.checked, tuple(findings), tuple(skipped))

    def skip(self, at: int, code: str, message: str) -> None:
        self.skipped.append(Skipped(*self.lines.place(at), code, message))

    def read(self, piece: Piece) -> None:
        if not piece.readable:
            option = _QUERY_OPTION.search(piece.text)
            if option and _AWS.search(piece.text):
                message = "a YAML text in quotes with escapes is not read"
                self.skip(piece.start + option.start(), "yaml-quotes", message)
            return
        for command in read_commands(piece.text):
            call = read_call(command)
            if isinstance(call, Unread):
                self.skip(piece.start + call.at, call.code, call.message)
            elif call is not None:
                self.call(piece.start, call)

    def call(self, start: int, call: Call) -> None:
        """Check one call; ``start`` is where its piece begins in the script."""
        query = call.query
        at = start + query.at[0]
        backticks = _run_by_shell(query)
        if backticks is not None:
            message = (
                "the shell runs what stands in backticks inside double quotes; "
                "put the query in single quotes"
            )
            self.checked += 1
            problem = Problem(backticks, "run-by-shell", message)
            self.findings.append(_finding(self.lines, start + query.at[backticks], problem))
        elif has_open_hole(query.text):
            self.skip(at, "variable", "a part of the query comes from a variable or a command")
        elif "generate-cli-skeleton" in call.options:
            self.skip(at, "skeleton", "--generate-cli-skeleton calls nothing")
        else:
            self.compare(start, call)

    def compare(self, start: int, call: Call) -> None:
        """Compare the query with what the command returns."""
        service, operation = call.service, call.operation
        try:
            if not is_collected(service, operation, call.options, call.output):
                shape = answer(service, operation)
            elif call.open_options:
                shape = possible_answer(service, operation)
            else:
                shape = collected_answer(service, operation)
        except NotDescribed as error:
            self.skip(start + call.query.at[0], "not-described", str(error))
            return
        self.checked += 1
        for problem in _problems(call.query.text, shape):
            place = start + call.query.at[min(problem.at, len(call.query.text))]
            self.findings.append(_finding(self.lines, place, problem))
