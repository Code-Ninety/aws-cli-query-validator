"""Prints how the tool does on what AWS and jmespath.py publish: ``python tests/score.py``.

The exit code is 1 when a line is not as the first page of the project says.
"""

import re
import sys
from importlib.metadata import version

from aws_cli_query_validator import check_script
from aws_cli_query_validator.answers import answer
from aws_cli_query_validator.core.infer import follow
from aws_cli_query_validator.core.query import QueryError, parse
from support import admits, merged, official_cases
from test_answers import IN_ITS_OWN_WAY, on_the_command_line, shipped_queries
from test_check import examples, for_sh

KNOWN_MISTAKES = [("directconnect/describe-loa.rst", '"loa" is not in the answer')] * 2


def main() -> int:
    """Count and print. Every number is worked out here, none is written down."""
    good = [grammar(), results(), own_queries(), added_letters(), example_pages()]
    return 0 if all(good) else 1


def line(what: str, right: int, total: int) -> bool:
    """Print one line of the score and say whether everything was right."""
    print(f"{what:<58}{right:>6,} of {total:,}")  # noqa: T201
    return right == total


def is_accepted(query: str) -> bool:
    """Whether the tool can read the query."""
    try:
        parse(query)
    except QueryError:
        return False
    return True


def grammar() -> bool:
    """Queries that the official cases call right or wrong."""
    cases = [case for _, case in official_cases()]
    right = sum(is_accepted(c["expression"]) == (c.get("error") != "syntax") for c in cases)
    return line("JMESPath cases, query accepted or refused as published", right, len(cases))


def results() -> bool:
    """Official answers against the shape the tool expects without running the query."""
    cases = [(data, case) for data, case in official_cases() if "result" in case]
    right = sum(
        admits(follow(parse(case["expression"]), merged([data])).shape, case["result"])
        for data, case in cases
    )
    return line("JMESPath cases, published result of the expected kind", right, len(cases))


def aws_queries() -> list[tuple[str, str, str]]:
    """Each different query that botocore holds for a command, once."""
    found = {
        (*on_the_command_line(service, operation), query)
        for service, operation, query, _ in shipped_queries()
    }
    return sorted(one for one in found if one[:2] not in IN_ITS_OWN_WAY)


def own_queries() -> bool:
    """Queries of AWS that must not be called wrong."""
    queries = aws_queries()
    right = sum(
        not follow(parse(query), answer(service, command)).problems
        for service, command, query in queries
    )
    return line("AWS's own queries in botocore, no false alarm", right, len(queries))


def added_letters() -> bool:
    """The plain ones among them again, with one letter too many at the end."""
    plain = [one for one in aws_queries() if one[2].replace(".", "").isalnum()]
    found = sum(
        bool(follow(parse(query + "x"), answer(service, command)).problems)
        for service, command, query in plain
    )
    return line("The plain ones with one letter added, mistake found", found, len(plain))


def example_pages() -> bool:
    """The commands with ``--query`` on the AWS CLI's example pages."""
    reports = [(example["page"], check_script(for_sh(example))) for example in examples()]
    checked = sum(report.checked for _, report in reports)
    mistakes = [(page, found.message) for page, report in reports for found in report.findings]
    print(  # noqa: T201
        f"AWS CLI example pages: {len(reports)} commands, {checked} queries checked, "
        f"{sum(len(report.skipped) for _, report in reports)} not checked, "
        f"{len(mistakes)} mistakes"
    )
    for page, message in mistakes:
        print(f"  {page}: {message}")  # noqa: T201
    others = sum(re.search(r"--query[ =]", for_sh(example)) is None for example in examples())
    print(f"  {others} of the commands only have an option such as --query-string")  # noqa: T201
    print(f"botocore {version('botocore')}, jmespath {version('jmespath')}")  # noqa: T201
    return mistakes == KNOWN_MISTAKES


if __name__ == "__main__":
    sys.exit(main())
