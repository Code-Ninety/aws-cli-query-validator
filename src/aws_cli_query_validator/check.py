"""Checks a query or a whole script: joins the parts of this package."""

from dataclasses import dataclass

from aws_cli_query_validator.core.texts import Kind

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
    raise NotImplementedError


def check_script(text: str, kind: Kind = "shell") -> Report:
    r"""Check every ``aws ... --query`` in a script. Nothing in it is run.

    >>> report = check_script("aws ec2 describe-vpcs --query 'Vpcs[].VpcID'\n")
    >>> report.checked, report.findings[0].line, report.findings[0].column
    (1, 1, 39)
    """
    raise NotImplementedError
