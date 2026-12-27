import pytest

from aws_cli_query_validator.core.call import Call, Unread, read_call
from aws_cli_query_validator.core.query import HOLE
from aws_cli_query_validator.core.shell import Hole, read_commands


def read(script: str) -> Call | Unread | None:
    return read_call(read_commands(script)[0])


@pytest.mark.parametrize(
    ("script", "service", "operation", "query", "options", "output"),
    [
        ("aws ec2 describe-vpcs --query Vpcs", "ec2", "describe-vpcs", "Vpcs", set(), None),
        ("aws ec2 describe-vpcs --query=Vpcs", "ec2", "describe-vpcs", "Vpcs", set(), None),
        ("aws ec2 describe-vpcs --query 'a b'", "ec2", "describe-vpcs", "a b", set(), None),
        ("aws ec2 describe-vpcs --query ''", "ec2", "describe-vpcs", "", set(), None),
        ("aws ec2 describe-vpcs --query=", "ec2", "describe-vpcs", "", set(), None),
        ("aws ec2 describe-vpcs --query a=b=c", "ec2", "describe-vpcs", "a=b=c", set(), None),
        ("aws --query Vpcs ec2 describe-vpcs", "ec2", "describe-vpcs", "Vpcs", set(), None),
        ("aws ec2 --query Vpcs describe-vpcs", "ec2", "describe-vpcs", "Vpcs", set(), None),
        ("aws --profile x --region=y --debug ec2 b --query c", "ec2", "b", "c", {"debug"}, None),
        ("aws a b --query c --query d", "a", "b", "d", set(), None),
        ("aws a b --query c --output text", "a", "b", "c", set(), "text"),
        ("aws a b --output=yaml-stream --query c", "a", "b", "c", set(), "yaml-stream"),
        ("aws a b --no-paginate --query c", "a", "b", "c", {"no-paginate"}, None),
        ("aws --no-paginate a b --query c", "a", "b", "c", {"no-paginate"}, None),
        ("aws a b --limit 5 --x=1 y --query c", "a", "b", "c", {"limit", "x"}, None),
        ("aws a b file.txt --query c", "a", "b", "c", set(), None),
        ("aws a b --names $X --query c", "a", "b", "c", {"names"}, None),
        ("aws a b $X --query c", "a", "b", "c", set(), None),
        ("/usr/local/bin/aws a b --query c", "a", "b", "c", set(), None),
        ("AWS_PROFILE=x aws a b --query c", "a", "b", "c", set(), None),
        ("if ! sudo -u me aws a b --query c", "a", "b", "c", set(), None),
        ("$ aws a b --query c", "a", "b", "c", set(), None),
        ("aws dynamodb query --query c", "dynamodb", "query", "c", set(), None),
    ],
)
def test_reads_the_call(  # noqa: PLR0913, PLR0917 - one argument for each part of the call
    script: str, service: str, operation: str, query: str, options: set[str], output: str | None
) -> None:
    call = read(script)
    assert isinstance(call, Call)
    assert (call.service, call.operation) == (service, operation)
    assert call.query.text == query
    assert call.options == options
    assert call.output == output


@pytest.mark.parametrize(
    "script",
    [
        "aws ec2 describe-vpcs",
        "aws athena start-query-execution --query-string 'SELECT 1'",
        "aws logs start-query --query-string=x",
        "aws dynamodb query",
        "aws a b --querys c",
        "echo --query x",
        "awsome a b --query c",
        "aws-vault a b --query c",
        "az vm list --query c",
        "aws",
    ],
)
def test_other_commands_and_options_are_left_alone(script: str) -> None:
    assert read(script) is None


UNCLEAR = "the service or the operation is not written out"


@pytest.mark.parametrize(
    ("script", "code", "message", "at"),
    [
        ("aws $S describe --query c", "unclear-command", UNCLEAR, 24),
        ("aws ec2 $O --query c", "unclear-command", UNCLEAR, 19),
        ('aws "$@" --query c', "unclear-command", UNCLEAR, 17),
        ("aws ec2 --query c", "unclear-command", UNCLEAR, 16),
        ("aws --new-option x ec2 b --query c", "unclear-command", UNCLEAR, 33),
        ("aws a b --query", "unclear-command", "there is nothing after --query", 8),
        ("aws a b --query c --query", "unclear-command", "there is nothing after --query", 18),
        (
            "aws a b --query 'c",
            "not-closed",
            "a quote or bracket of this command is not closed",
            17,
        ),
    ],
)
def test_says_why_a_call_is_not_read(script: str, code: str, message: str, at: int) -> None:
    assert read(script) == Unread(at, code, message)


@pytest.mark.parametrize(
    ("script", "open_options"),
    [
        ("aws a b --query c", False),
        ("aws a b --names $X --query c", False),
        ("aws a b --names x --no-paginate --query c --output text", False),
        ("aws a b --names=x$X x$X --query c", False),
        ("aws a b $X --query c", True),
        ('aws a b --query c "${X[@]}"', True),
        ("aws a b --names x $X --query c", True),
        ("aws a b --names=x $X --query c", True),
        ("aws a b --debug $X --query c", True),
        ("aws a b --profile p $X --query c", True),
        ("aws a b --$X --query c", True),
        ("aws a b --output $X --query c", True),
        ("aws a b --output=$X --query c", True),
    ],
)
def test_knows_when_options_may_come_from_a_variable(script: str, open_options: bool) -> None:
    call = read(script)
    assert isinstance(call, Call)
    assert call.open_options is open_options


def test_a_name_from_a_template_is_not_written_out() -> None:
    assert read(f"aws {HOLE}{HOLE} b --query c") == Unread(17, "unclear-command", UNCLEAR)


def test_the_query_keeps_its_places_and_holes() -> None:
    script = 'aws a b --query="x[$i].y"'
    call = read(script)
    assert isinstance(call, Call)
    assert call.query.text == f"x[{HOLE}].y"
    assert call.query.holes == (Hole(2, "variable"),)
    assert [script[at] for at in call.query.at[:-1]] == list("x[$].y")
