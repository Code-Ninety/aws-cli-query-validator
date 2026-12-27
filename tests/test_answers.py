"""What AWS returns, tested with everything botocore itself says about it."""

import os
import subprocess
import sys
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from botocore import xform_name
from botocore.exceptions import DataNotFoundError
from botocore.loaders import Loader
from botocore.model import ServiceModel
from botocore.paginate import Paginator, PaginatorModel

from aws_cli_query_validator.answers import (
    NotDescribed,
    answer,
    collected_answer,
    is_collected,
)
from aws_cli_query_validator.core.infer import follow
from aws_cli_query_validator.core.query import parse
from aws_cli_query_validator.core.shapes import (
    ListOf,
    MapOf,
    Record,
    Scalar,
    Shape,
    Unknown,
)

LOADER = Loader()
LOADER.search_paths[:] = [Loader.BUILTIN_DATA_PATH]
ON_THE_COMMAND_LINE = {
    "s3": "s3api",
    "codedeploy": "deploy",
    "config": "configservice",
    "eventbridgev2": "eventsv2",
    "amplifygen3": "amplifygen3-api",
    "agenttoolkit": "agent-toolkit",
}
"""Services that have another name in AWS CLI 2.44.8 than in botocore."""
IN_ITS_OWN_WAY = [
    ("agent-toolkit", "get-skill-file"),
    ("datapipeline", "get-pipeline-definition"),
    ("ecs", "execute-command"),
    ("emr", "add-instance-groups"),
    ("emr", "describe-cluster"),
    ("logs", "start-live-tail"),
    ("ssm", "start-session"),
    ("sso", "logout"),
]
"""Commands of AWS CLI 2.44.8 that carry the name of an operation but answer differently."""


@cache
def model(service: str) -> ServiceModel:
    return ServiceModel(LOADER.load_service_model(service, "service-2"), service)


def described(kind: str, key: str) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """All entries of one kind of file in botocore: service, name of the entry, entry."""
    for service in LOADER.list_available_services("service-2"):
        try:
            entries = LOADER.load_service_model(service, kind)[key]
        except DataNotFoundError:
            continue
        for name, entry in entries.items():
            yield service, name, entry


def on_the_command_line(service: str, operation: str) -> tuple[str, str]:
    return ON_THE_COMMAND_LINE.get(service, service), xform_name(operation, "-")


def listed(value: str | list[str] | None) -> list[str]:
    return [value] if isinstance(value, str) else value or []


def shipped_queries() -> Iterator[tuple[str, str, str, bool]]:
    """Every query AWS ships in botocore: service, operation, query, whether it is a kept part."""
    for service, operation, pages in described("paginators-1", "pagination"):
        for key in ("result_key", "non_aggregate_keys", "output_token", "more_results"):
            for query in listed(pages.get(key)):
                yield service, operation, query, key in {"result_key", "non_aggregate_keys"}
    for service, _, waiter in described("waiters-2", "waiters"):
        for acceptor in waiter["acceptors"]:
            if acceptor["matcher"].startswith("path"):
                yield service, waiter["operation"], acceptor["argument"], False


@pytest.mark.slow
def test_no_query_that_aws_ships_is_called_wrong() -> None:
    wrong, count = [], 0
    for service, operation, query, kept in shipped_queries():
        command = on_the_command_line(service, operation)
        if command in IN_ITS_OWN_WAY:
            continue
        shapes = [answer(*command)] + ([collected_answer(*command)] if kept else [])
        for shape in shapes:
            count += 1
            wrong += [(*command, query, p.message) for p in follow(parse(query), shape).problems]
    assert not wrong
    assert count > 9000


@pytest.mark.slow
def test_a_name_with_one_letter_too_many_is_always_found() -> None:
    missed = []
    for service, operation, query, _ in shipped_queries():
        command = on_the_command_line(service, operation)
        if command in IN_ITS_OWN_WAY or not query.replace(".", "").isalnum():
            continue
        *path, last = query.split(".")
        above = follow(parse(".".join(path) or "@"), answer(*command)).shape
        [*problems] = follow(parse(query + "x"), answer(*command)).problems
        if isinstance(above, Record) and [p.names[0] for p in problems] != [last]:
            missed.append((*command, query))
    assert not missed


def full(shape: Any, depth: int = 0) -> Any:
    """An answer in which nothing is missing, down to six levels, for a shape of botocore."""
    if shape.type_name == "structure":
        return {name: full(s, depth + 1) for name, s in shape.members.items() if depth < 6}
    if shape.type_name == "list":
        return [full(shape.member, depth + 1)] * 2 if depth < 6 else []
    if shape.type_name == "map":
        return {"any": full(shape.value, depth + 1)}
    return {"boolean": True, "string": "text"}.get(shape.type_name, 1)


def difference(shape: Shape, value: Any, depth: int = 0) -> str | None:
    """The first place, down to four levels, where a full answer has other names than its shape."""
    if depth > 4:
        return None
    if isinstance(shape, ListOf) and value:
        return difference(shape.item, value[0], depth + 1)
    if isinstance(shape, Record):
        extra = set() if depth else {"NextToken"}
        if names := (set(value) ^ set(shape.fields)) - extra:
            return f"{shape.where}: {sorted(names)}"
        for name in set(value) - extra:
            if found := difference(shape.fields[name], value[name], depth + 1):
                return found
    return None


@pytest.mark.slow
def test_collected_answers_have_the_names_that_botocore_collects() -> None:
    wrong, count = [], 0
    for service, name, pages in described("paginators-1", "pagination"):
        command = on_the_command_line(service, name)
        if command in IN_ITS_OWN_WAY:
            continue
        operation = model(service).operation_model(name)
        pages_to_give: list[Any] = [full(operation.output_shape), {}]
        paginator: Any = Paginator(
            # The stubs of botocore want a text here; botocore calls it.
            lambda give=pages_to_give, **_: give.pop(0),  # type: ignore[arg-type]
            PaginatorModel({"pagination": {name: dict(pages)}}).get_paginator(name),
            operation,
        )
        collected = paginator.paginate().build_full_result()
        count += 1
        if found := difference(collected_answer(*command), collected):
            wrong.append((*command, found))
    assert not wrong
    assert count > 3500


def field(shape: Shape, *names: str) -> Shape:
    for name in names:
        shape = shape.item if isinstance(shape, ListOf) else shape
        assert isinstance(shape, Record)
        shape = shape.fields[name]
    return shape


def test_shapes_and_places() -> None:
    vpcs = answer("ec2", "describe-vpcs")
    assert isinstance(vpcs, Record)
    assert vpcs.where == ""
    assert set(vpcs.fields) == {"NextToken", "Vpcs"}
    tag = field(vpcs, "Vpcs", "Tags")
    assert isinstance(tag, ListOf)
    assert isinstance(tag.item, Record)
    assert tag.item.where == "Vpcs[].Tags[]"
    assert field(vpcs, "Vpcs", "VpcId") == Scalar("string")
    assert field(vpcs, "Vpcs", "IsDefault") == Scalar("boolean")
    volumes = answer("ec2", "describe-volumes")
    assert field(volumes, "Volumes", "Size") == Scalar("number")
    assert field(volumes, "Volumes", "CreateTime") == Scalar("time")
    assert field(answer("kms", "encrypt"), "CiphertextBlob") == Scalar("string")
    tags = field(answer("lambda", "get-function"), "Tags")
    assert tags == MapOf(Scalar("string"))


def test_shapes_that_contain_themselves() -> None:
    rule = field(answer("wafv2", "get-rule-group"), "RuleGroup", "Rules", "Statement")
    for _ in range(300):
        rule = field(rule, "NotStatement", "Statement")
    assert "ByteMatchStatement" in getattr(rule, "fields", {})


def test_what_the_command_line_changes_in_an_answer() -> None:
    # Policies are texts for AWS; botocore reads them and gives the object inside.
    role = answer("iam", "get-role")
    assert field(role, "Role", "AssumeRolePolicyDocument") == Unknown()
    assert field(answer("cloudformation", "get-template"), "TemplateBody") == Unknown()
    # A file goes to the disk and is no part of the answer.
    body = answer("s3api", "get-object")
    assert isinstance(body, Record)
    assert "Body" not in body.fields
    assert "ContentLength" in body.fields
    assert body.fields["ExpiresString"] == Scalar("string")
    # Nothing comes back.
    nothing = answer("s3api", "put-bucket-policy")
    assert isinstance(nothing, Record)
    assert not nothing.fields
    # Metadata is taken out.
    assert "ResponseMetadata" not in nothing.fields


def test_documents_are_not_described() -> None:
    assert (
        field(answer("bedrock-runtime", "converse"), "additionalModelResponseFields") == Unknown()
    )


@pytest.mark.parametrize(
    ("service", "operation"),
    [
        *IN_ITS_OWN_WAY,
        ("s3", "ls"),
        ("s3", "list-buckets"),
        ("codedeploy", "list-applications"),
        ("config", "describe-config-rules"),
        ("ec2", "describe-instance"),
        ("ec2", "DescribeInstances"),
        ("ec2", "wait"),
        ("ec3", "describe-instances"),
        ("", ""),
        ("..", "x"),
        ("../ec2", "describe-instances"),
        ("ec2/2016-11-15", "describe-instances"),
    ],
)
def test_commands_that_are_not_described(service: str, operation: str) -> None:
    with pytest.raises(NotDescribed) as error:
        answer(service, operation)
    assert (
        str(error.value) == f"what aws {service} {operation} returns is not described in botocore"
    )


@pytest.mark.parametrize(
    ("service", "operation", "name"),
    [
        ("s3api", "list-buckets", "Buckets"),
        ("deploy", "list-applications", "applications"),
        ("configservice", "describe-config-rules", "ConfigRules"),
        ("rds", "add-option-to-option-group", "OptionGroup"),
        ("rds", "remove-option-from-option-group", "OptionGroup"),
    ],
)
def test_names_that_differ_on_the_command_line(service: str, operation: str, name: str) -> None:
    shape = answer(service, operation)
    assert isinstance(shape, Record)
    assert name in shape.fields


def test_collected_answers() -> None:
    objects = collected_answer("s3api", "list-objects-v2")
    assert isinstance(objects, Record)
    assert "Contents" in objects.fields
    assert "NextToken" in objects.fields
    assert {"KeyCount", "IsTruncated", "NextContinuationToken"} <= objects.left_out
    assert not objects.left_out & set(objects.fields)
    # Only a part of an object is kept, or an object is kept as a whole beside its lists.
    rows = field(collected_answer("athena", "get-query-results"), "ResultSet")
    assert isinstance(rows, Record)
    assert set(rows.fields) == {"Rows", "ResultSetMetadata"}
    scan = field(collected_answer("ecr", "describe-image-scan-findings"), "imageScanFindings")
    assert isinstance(scan, Record)
    assert not scan.left_out
    # Not a paged operation.
    single = collected_answer("sts", "get-caller-identity")
    assert isinstance(single, Record)
    assert set(single.fields) == {"Account", "Arn", "UserId"}


@pytest.mark.parametrize(
    ("operation", "options", "output", "expected"),
    [
        ("list-objects-v2", set(), None, True),
        ("list-objects-v2", {"bucket", "max-items", "page-size"}, "text", True),
        ("list-objects-v2", {"starting-token"}, "json", True),
        ("list-objects-v2", {"no-paginate"}, None, False),
        ("list-objects-v2", {"continuation-token"}, None, False),
        ("list-objects-v2", {"max-keys"}, None, False),
        ("list-objects-v2", {"cli-input-json"}, None, False),
        ("list-objects-v2", {"cli-input-yaml"}, None, False),
        ("list-objects-v2", set(), "yaml-stream", False),
        ("get-bucket-policy", set(), None, False),
    ],
)
def test_when_pages_are_collected(
    operation: str, options: set[str], output: str | None, expected: bool
) -> None:
    assert is_collected("s3api", operation, options, output) is expected


def test_max_items_does_not_turn_collecting_off() -> None:
    # Here the operation has an option of the same name, and the AWS CLI takes it for its own.
    assert is_collected("iam", "list-roles", {"max-items"}, None)
    assert not is_collected("iam", "list-roles", {"marker"}, None)


@pytest.mark.slow
def test_reads_no_settings_and_no_other_files(tmp_path: Path) -> None:
    """Neither ``~/.aws`` nor the environment is looked at, and no connection is opened."""
    models = tmp_path / ".aws" / "models" / "ec2" / "2099-01-01"
    models.mkdir(parents=True)
    (models / "service-2.json").write_text("not JSON", "utf-8")
    (tmp_path / ".aws" / "config").write_text("not a config", "utf-8")
    script = """
import sys

CALLS = {"socket.connect", "socket.getaddrinfo", "socket.sendto"}

def watch(event, details):
    if event in CALLS or (event == "open" and ".aws" in str(details[0])):
        raise SystemExit(f"{event}: {details}")

sys.addaudithook(watch)
from aws_cli_query_validator import check_query
print(check_query("ec2", "describe-vpcs", "Vpcs[].VpcId"))
"""
    around = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    around |= {"AWS_DATA_PATH": str(models.parents[1]), "AWS_PROFILE": "none"}
    result = subprocess.run(  # noqa: S603 - our own fixed command
        [sys.executable, "-c", script],
        check=False,
        capture_output=True,
        text=True,
        env=around,
        timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "[]\n", "")
