"""Finds the AWS CLI in the words of a command and takes its arguments apart."""

from dataclasses import dataclass

from aws_cli_query_validator.core.shell import Command, Word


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
    raise NotImplementedError
