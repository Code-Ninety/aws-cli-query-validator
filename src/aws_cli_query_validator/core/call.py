"""Finds the AWS CLI in the words of a command and takes its arguments apart."""

from collections.abc import Iterator
from dataclasses import dataclass

from aws_cli_query_validator.core.shell import Command, Hole, Word

# The options of the AWS CLI that may stand before the service and the operation.
_WITH_VALUE = frozenset(
    [
        "endpoint-url",
        "output",
        "query",
        "profile",
        "region",
        "color",
        "ca-bundle",
        "cli-read-timeout",
        "cli-connect-timeout",
        "cli-binary-format",
        "cli-error-format",
    ]
)
_WITHOUT_VALUE = frozenset(
    [
        "debug",
        "no-verify-ssl",
        "no-paginate",
        "version",
        "no-sign-request",
        "no-cli-pager",
        "cli-auto-prompt",
        "no-cli-auto-prompt",
    ]
)


@dataclass(frozen=True, slots=True)
class Call:
    """One ``aws <service> <operation> ... --query <query>``."""

    service: str
    operation: str
    query: Word
    options: frozenset[str]
    """The names of all options after the operation, without dashes: ``no-paginate``, ``limit``."""
    output: str | None
    """The value of ``--output``, if it is written there."""


@dataclass(frozen=True, slots=True)
class Unread:
    """A command with ``--query`` that cannot be checked, and why."""

    at: int
    code: str
    message: str


def read_call(command: Command) -> Call | Unread | None:
    """Return the call; ``None`` when the command is not the AWS CLI or has no ``--query``."""
    words = command.words
    aws = next(
        (i for i, word in enumerate(words) if word.text == "aws" or word.text.endswith("/aws")),
        None,
    )
    if aws is None:
        return None
    arguments = _Arguments(words[aws + 1 :])
    if arguments.query is None:
        if arguments.query_at is None:
            return None
        return Unread(arguments.query_at, "unclear-command", "there is nothing after --query")
    at = arguments.query.at[0]
    if not command.closed:
        message = "a quote or bracket of this command is not closed"
        return Unread(at, "not-closed", message)
    names = arguments.names
    if arguments.unclear or len(names) < 2 or any(name.holes for name in names):  # noqa: PLR2004
        message = "the service or the operation is not written out"
        return Unread(at, "unclear-command", message)
    return Call(
        names[0].text,
        names[1].text,
        arguments.query,
        frozenset(arguments.options),
        arguments.output,
    )


class _Arguments:
    """What follows ``aws``, taken apart."""

    def __init__(self, words: tuple[Word, ...]) -> None:
        self.names: list[Word] = []
        """The service and the operation."""
        self.options: set[str] = set()
        self.output: str | None = None
        self.query: Word | None = None
        self.query_at: int | None = None
        self.unclear = False
        rest = iter(words)
        for word in rest:
            if not word.text.startswith("--"):
                if len(self.names) < 2:  # noqa: PLR2004 - service and operation
                    self.names.append(word)
                continue
            self.option(word, rest)

    def option(self, word: Word, rest: Iterator[Word]) -> None:
        name, equals, value = word.text[2:].partition("=")
        if name not in _WITH_VALUE:
            if name not in _WITHOUT_VALUE and len(self.names) < 2:  # noqa: PLR2004
                # It may or may not take the next word as its value.
                self.unclear = True
            self.options.add(name)
            return
        if name == "query":
            self.query_at = word.at[0]
        given = _after(word, len(word.text) - len(value)) if equals else next(rest, None)
        if given is None:
            if name == "query":
                self.query = None
        elif name == "query":
            self.query = given
        elif name == "output":
            self.output = given.text


def _after(word: Word, length: int) -> Word:
    """Return the word without its first ``length`` characters."""
    holes = tuple(Hole(hole.index - length, hole.kind) for hole in word.holes)
    return Word(word.text[length:], word.at[length:], holes)
