"""Knows what each AWS CLI command returns, from the descriptions inside botocore.

Reads only the files of the installed botocore package: no network, no ``~/.aws``, no environment.
"""

from collections.abc import Set as AbstractSet

from aws_cli_query_validator.core.shapes import Shape


class NotDescribed(LookupError):  # noqa: N818 - it is an answer, not a failure
    """botocore does not describe this command, or the AWS CLI answers with something else."""


def answer(service: str, operation: str) -> Shape:
    """Return the shape of the answer to one call, as the AWS CLI prints it without ``--query``.

    Names are those of the command line: ``answer("s3api", "list-buckets")``.
    """
    raise NotImplementedError


def collected_answer(service: str, operation: str) -> Shape:
    """Return the shape after the AWS CLI has collected all pages; ``answer`` if it does not."""
    raise NotImplementedError


def is_collected(
    service: str, operation: str, options: AbstractSet[str], output: str | None
) -> bool:
    """Whether the AWS CLI collects the pages of this call, given its options without dashes."""
    raise NotImplementedError
