"""The library as a whole: queries and scripts, right, wrong and hostile."""

import doctest
import inspect
import json
import re
import sys
import time
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

import aws_cli_query_validator.check
from aws_cli_query_validator import Finding, Report, check_query, check_script
from aws_cli_query_validator.check import MAX_LENGTH, MAX_QUERY
from aws_cli_query_validator.core.query import HOLE
from support import OFFICIAL

START = "aws ec2 describe-instances --query "


def codes(report: Report) -> tuple[list[str], list[str]]:
    return [found.code for found in report.findings], [left.code for left in report.skipped]


def examples() -> list[dict[str, Any]]:
    """The commands with ``--query`` in the AWS CLI's own example pages."""
    loaded: list[dict[str, Any]] = json.loads(
        (OFFICIAL / "aws-cli-examples.json").read_text("utf-8")
    )
    return loaded


def for_sh(example: dict[str, Any]) -> str:
    """The command as a script; cmd and PowerShell go on in the next line with ^ and `."""
    return re.sub(r"[\^`][ \t]*(?=\n)", r"\\", example["command"])


# What the pages of AWS CLI 2.44.8 hold that is not described in botocore 1.45.8.
NOT_DESCRIBED = {
    "agent-registry/list-skills.rst",
    "cloudfront/sign-cookies.rst",
    "emr/add-tags.rst",
    "emr/create-cluster.rst",
}


@pytest.mark.slow
def test_the_examples_of_the_aws_cli() -> None:
    """Every query in them is right, except on one page: its answer has no ``loa``."""
    wrong = []
    for example in examples():
        script = for_sh(example)
        report = check_script(script)
        real = re.search(r"--query[ =]", script) is not None
        assert report.checked + len(report.skipped) == real, script
        if report.skipped:
            assert example["page"] in NOT_DESCRIBED
            assert codes(report) == ([], ["not-described"])
        wrong += [(example["page"], found.message, found.names) for found in report.findings]
    loa = ('"loa" is not in the answer', ("loaContent", "loaContentType"))
    assert wrong == [("directconnect/describe-loa.rst", *loa)] * 2


def test_a_finding_has_its_place_in_the_script() -> None:
    script = (
        "#!/bin/sh\n"
        "# it's a script\n"
        "id=$(aws ec2 describe-instances \\\n"
        "  --filters Name=tag:Name,Values=web \\\n"
        '  --query "Reservations[].Instances[].[InstanceID, State.Name]" \\\n'
        "  --output text)\n"
    )
    [found] = check_script(script).findings
    assert (found.line, found.column, found.code) == (5, 40, "unknown-field")
    assert script.splitlines()[4][39:].startswith("InstanceID")
    assert found.message == '"InstanceID" is not in Reservations[].Instances[]'
    assert found.names[0] == "InstanceId"


def test_a_query_over_several_lines() -> None:
    script = START + "'Reservations[]\n  .Instances[]\n  .Nope'"
    [found] = check_script(script).findings
    assert (found.line, found.column) == (3, 4)
    [found] = check_query("ec2", "describe-instances", "Reservations[]\n.Nope")
    assert (found.line, found.column) == (2, 2)


@pytest.mark.parametrize(
    ("arguments", "found", "skipped"),
    [
        ("'Reservations[].Instances[].InstanceId'", [], []),
        ("'Reservations[].Instances[?State.Name==`running`].InstanceId'", [], []),
        ('"Reservations[].Instances[?State.Name==\\`running\\`].InstanceId"', [], []),
        ('"Reservations[].Instances[?State.Name==`running`].InstanceId"', ["run-by-shell"], []),
        ('"Reservations[?`true`]"', [], ["variable"]),
        ("\"Reservations[].Instances[?InstanceId=='$ID'].VpcId\"", [], []),
        ("\"Reservations[].Instances[?InstanceId=='$ID'].VpcID\"", ["unknown-field"], []),
        ("'Reservations[?a=='$ID'].b'", [], ["variable"]),
        ('"Reservations[$i].Instances"', [], ["variable"]),
        ('"$QUERY"', [], ["variable"]),
        ("$(cat query.txt)", [], ["variable"]),
        ("'Reservations[].'", ["syntax"], []),
        ("''", ["syntax"], []),
        ('"Reservations[?contains(\\`[\\"a\\", $X]\\`, OwnerId)]"', [], ["variable"]),
        ("file://query.txt", ["syntax"], []),
        ("'Reservations[]", [], ["not-closed"]),
        ("'nope' --generate-cli-skeleton output", [], ["skeleton"]),
        ("'nope' --generate-cli-skeleton=output", [], ["skeleton"]),
        ("'a.b, c'", ["syntax"], []),
        ("'[a, b]'", ["unknown-field", "unknown-field"], []),
    ],
)
def test_scripts(arguments: str, found: list[str], skipped: list[str]) -> None:
    report = check_script(START + arguments)
    assert codes(report) == (found, skipped)
    assert report.checked == (not skipped)


def test_backticks_that_the_shell_runs() -> None:
    script = START + '"Reservations[].Instances[?State.Name==`running`]"'
    [found] = check_script(script).findings
    assert script[found.column - 1 :].startswith("`running`")
    assert found.message == (
        "the shell runs what stands in backticks inside double quotes; "
        "put the query in single quotes"
    )


def test_messages_of_what_is_skipped() -> None:
    script = "\n".join([START + '"$Q"', "aws s3 ls --query x", START + "x --generate-cli-skeleton"])
    skipped = check_script(script).skipped
    assert [(left.line, left.column, left.message) for left in skipped] == [
        (1, 37, "a part of the query comes from a variable or a command"),
        (2, 19, "what aws s3 ls returns is not described in botocore"),
        (3, 36, "--generate-cli-skeleton calls nothing"),
    ]


def test_pages() -> None:
    script = "aws s3api list-objects-v2 --bucket b --query KeyCount"
    [found] = check_script(script).findings
    assert found.code == "left-out-by-paging"
    assert "Contents" in found.names
    for option in ("--no-paginate", "--max-keys 5", "--output yaml-stream"):
        assert check_script(f"{script} {option}").findings == ()
    assert check_script(f"{script} --output text").findings
    assert check_query("s3api", "list-objects-v2", "KeyCount") == [found_at_start(found)]
    assert check_query("s3api", "list-objects-v2", "KeyCount", collected=False) == []


@pytest.mark.parametrize("option", ["$MORE", '"${MORE[@]}"', "--output $FORMAT"])
def test_options_from_a_variable_may_change_the_pages(option: str) -> None:
    """They may hold --no-paginate, so a name is wrong only when neither answer has it."""
    script = f"aws s3api list-objects-v2 --bucket b {option} --query"
    assert check_script(f"{script} '[KeyCount, NextToken]'").findings == ()
    assert codes(check_script(f"{script} Keycount")) == (["unknown-field"], [])
    assert codes(check_script(f"aws ec2 describe-key-pairs {option} --query NextToken")) == (
        ["unknown-field"],
        [],
    )


def test_text_from_a_template_is_not_judged() -> None:
    listeners = "aws elbv2 describe-listeners --query 'Listeners"
    for port in ("${{ env.PORT }}", "{{ port }}", "${Port}", "<< parameters.port >>"):
        assert codes(check_script(f"run: |\n  {listeners}[?Port==`{port}`]'", "yaml")) == ([], [])
        report = check_script(f"run: |\n  {listeners}[{port}]'", "yaml")
        assert codes(report) == ([], ["variable"])
    region = f"run: {listeners}[].port' --region << parameters.region >>"
    assert codes(check_script(region, "yaml")) == (["unknown-field"], [])
    page = f"```sh\n{START.replace('--query', '--instance-ids <id> --query')}Nope\n```"
    assert codes(check_script(page, "markdown")) == (["unknown-field"], [])


def test_a_command_in_brackets_behind_a_dollar() -> None:
    assert codes(check_script(f"id=$(({START}'Nope') | jq -r .id)")) == (["unknown-field"], [])


@pytest.mark.parametrize("left", [200, 400, 600])
def test_a_caller_deep_in_the_stack_gets_an_answer(left: int) -> None:
    def call(depth: int) -> list[Finding]:
        if depth:
            return call(depth - 1)
        return check_query("ec2", "describe-vpcs", "not_null(" * 240 + "@" + ")" * 240)

    [found] = call(sys.getrecursionlimit() - len(inspect.stack()) - left)
    assert found.code == "too-complex"


def found_at_start(found: Finding) -> Finding:
    return Finding(1, 1, found.code, found.message, found.names)


def test_yaml_and_markdown() -> None:
    step = f'jobs:\n  - run: |\n      {START}\'Nope\'\n  - run: "{START}\\"x\\""\n'
    report = check_script(step, "yaml")
    assert codes(report) == (["unknown-field"], ["yaml-quotes"])
    assert (report.findings[0].line, report.findings[0].column) == (3, len(START) + 8)
    assert report.skipped[0].line == 4
    page = f"It's text: {START}'Nope'\n\n```sh\n{START}'Nope'\n```\n"
    [found] = check_script(page, "markdown").findings
    assert (found.line, found.column) == (4, len(START) + 2)


def test_a_command_that_is_not_described() -> None:
    with pytest.raises(
        LookupError, match=r"^what aws ec2 nope returns is not described in botocore$"
    ):
        check_query("ec2", "nope", "x")


@pytest.mark.slow
def test_limits() -> None:
    [found] = check_query("ec2", "describe-vpcs", "a" * (MAX_QUERY + 1))
    assert (found.code, found.message) == (
        "too-complex",
        "the query is longer than 10000 characters",
    )
    [found] = check_query("ec2", "describe-vpcs", "(" * MAX_QUERY)
    assert found.code == "too-complex"
    with pytest.raises(ValueError, match=r"^The script is longer than 2000000 characters\.$"):
        check_script(" " * (MAX_LENGTH + 1))
    assert check_script(" " * MAX_LENGTH) == Report(0, (), ())


@pytest.mark.slow
def test_a_long_script_is_read_in_time() -> None:
    line = START + "'Reservations[].Instances[].InstanceID'\n"
    start = time.process_time()
    report = check_script(line * 5000)
    assert time.process_time() - start < 20
    assert report.checked == 5000
    assert [found.line for found in report.findings] == list(range(1, 5001))


WORDS = ["aws", "ec2", "describe-vpcs", "--query", "s3api", "--no-paginate"]
SIGNS = [
    "--query=",
    "'",
    '"',
    "`",
    "$X",
    "$(",
    ")",
    "Vpcs",
    "[]",
    "[?",
    "]",
    ".",
    "VpcId",
    "==",
    "\\",
    "../",
]
PARTS = st.sampled_from([*(f"{word} " for word in WORDS), *SIGNS, "\n", HOLE])


@given(st.lists(PARTS, max_size=25).map("".join), st.sampled_from(["shell", "markdown", "yaml"]))
def test_any_script_gives_a_report(script: str, kind: Any) -> None:
    report = check_script(script, kind)
    lines = script.split("\n")
    places = [(found.line, found.column) for found in report.findings]
    places += [(left.line, left.column) for left in report.skipped]
    for line, column in places:
        assert 1 <= line <= len(lines)
        assert 1 <= column <= len(lines[line - 1]) + 1


@given(st.text(max_size=30))
def test_any_query_gives_an_answer(query: str) -> None:
    for found in check_query("ec2", "describe-vpcs", query):
        assert found.line >= 1
        assert found.column >= 1


def test_nothing_in_a_script_is_run(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    check_script(f'{START}"`touch a` $(touch b)"; touch c > d; aws $(touch e) f --query g')
    assert list(tmp_path.iterdir()) == []


def test_examples_in_the_documentation() -> None:
    result = doctest.testmod(aws_cli_query_validator.check)
    assert result.attempted
    assert not result.failed
