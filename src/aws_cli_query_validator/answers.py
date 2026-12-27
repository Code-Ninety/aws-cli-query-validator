"""Knows what each AWS CLI command returns, from the descriptions inside botocore.

Reads only the files of the installed botocore package: no network, no ``~/.aws``, no environment.
"""

from collections.abc import Iterator, Mapping
from collections.abc import Set as AbstractSet
from functools import cache
from typing import Any

from botocore import xform_name
from botocore.exceptions import DataNotFoundError
from botocore.loaders import Loader

from aws_cli_query_validator.core.shapes import (
    ListOf,
    MapOf,
    Record,
    Scalar,
    Shape,
    Unknown,
)

# The AWS CLI's own names (read in release 2.44.8): for the command line, the name in botocore.
_SERVICES = {
    "s3api": "s3",
    "deploy": "codedeploy",
    "configservice": "config",
    "eventsv2": "eventbridgev2",
    "amplifygen3-api": "amplifygen3",
    "agent-toolkit": "agenttoolkit",
}
_OPERATIONS = {
    ("rds", "add-option-to-option-group"): "ModifyOptionGroup",
    ("rds", "remove-option-from-option-group"): "ModifyOptionGroup",
    ("signin", "create-oauth2-token-with-token-exchange"): "CreateOAuth2TokenWithTokenExchange",
}
# Commands that carry the name of an operation but answer in their own way.
_IN_ITS_OWN_WAY = frozenset(
    {
        ("agent-toolkit", "get-skill-file"),
        ("datapipeline", "get-pipeline-definition"),
        ("ecs", "execute-command"),
        ("emr", "add-instance-groups"),
        ("emr", "describe-cluster"),
        ("logs", "start-live-tail"),
        ("ssm", "start-session"),
        ("sso", "logout"),
    }
)
# Texts that botocore or the AWS CLI reads and hands on as whatever stands inside.
_UNREAD_SHAPES = frozenset({"policyDocumentType"})
_UNREAD_MEMBERS = frozenset({("cloudformation", "GetTemplateOutput", "TemplateBody")})
# What botocore calls the plain kinds; a timestamp is the one left over.
_SCALARS: dict[str, Scalar] = {
    **dict.fromkeys(("string", "character", "blob"), Scalar("string")),
    **dict.fromkeys(("integer", "long", "float", "double"), Scalar("number")),
    "boolean": Scalar("boolean"),
    "timestamp": Scalar("time"),
}


class NotDescribed(LookupError):  # noqa: N818 - it is an answer, not a failure
    """botocore does not describe this command, or the AWS CLI answers with something else."""


def answer(service: str, operation: str) -> Shape:
    """Return the shape of the answer to one call, as the AWS CLI prints it without ``--query``.

    Names are those of the command line: ``answer("s3api", "list-buckets")``.
    """
    return _answer(*_operation(service, operation))


def collected_answer(service: str, operation: str) -> Shape:
    """Return the shape after the AWS CLI has collected all pages; ``answer`` if it does not."""
    theirs, name = _operation(service, operation)
    return _collected(theirs, name) if name in _pages(theirs) else _answer(theirs, name)


def possible_answer(service: str, operation: str) -> Shape:
    """Return the shape when nobody knows whether the pages are collected: the names of both."""
    theirs, name = _operation(service, operation)
    whole = _answer(theirs, name)
    if name in _pages(theirs) and isinstance(whole, Record):
        return Record("", {**whole.fields, "NextToken": Unknown()})
    return whole


def is_collected(
    service: str, operation: str, options: AbstractSet[str], output: str | None
) -> bool:
    """Whether the AWS CLI collects the pages of this call, given its options without dashes."""
    theirs, name = _operation(service, operation)
    pages = _pages(theirs).get(name)
    if pages is None or output == "yaml-stream":
        return False
    own = [*_listed(pages.get("input_token")), *_listed(pages.get("limit_key"))]
    stopping = {xform_name(token, "-") for token in own} - {"max-items", "start-token"}
    stopping |= {"no-paginate", "cli-input-json", "cli-input-yaml"}
    return not stopping & set(options)


def _listed(value: str | list[str] | None) -> list[str]:
    return [value] if isinstance(value, str) else value or []


@cache
def _loader() -> Loader:
    """Return a loader that reads the files inside botocore and nothing else."""
    return Loader(extra_search_paths=[Loader.BUILTIN_DATA_PATH], include_default_search_paths=False)


@cache
def _services() -> frozenset[str]:
    return frozenset(_loader().list_available_services("service-2"))


@cache
def _model(service: str) -> Mapping[str, Any]:
    model: Mapping[str, Any] = _loader().load_service_model(service, "service-2")
    return model


@cache
def _pages(service: str) -> Mapping[str, Any]:
    try:
        found = _loader().load_service_model(service, "paginators-1")
    except DataNotFoundError:
        return {}
    pages: Mapping[str, Any] = found["pagination"]
    return pages


@cache
def _names(service: str) -> Mapping[str, str]:
    """Return the operations of a service by their names on the command line."""
    return {xform_name(name, "-"): name for name in _model(service)["operations"]}


def _operation(service: str, operation: str) -> tuple[str, str]:
    """Return the names botocore uses; raise ``NotDescribed``."""
    refused = NotDescribed(f"what aws {service} {operation} returns is not described in botocore")
    if (service, operation) in _IN_ITS_OWN_WAY or service in _SERVICES.values():
        raise refused
    theirs = _SERVICES.get(service, service)
    # Looked up in the list before any file is opened.
    if theirs not in _services():
        raise refused
    name = _OPERATIONS.get((service, operation)) or _names(theirs).get(operation)
    if name is None or name not in _model(theirs)["operations"]:
        raise refused
    return theirs, name


@cache
def _answer(service: str, operation: str) -> Shape:
    model = _model(service)
    output = model["operations"][operation].get("output")
    if output is None:
        return Record("", {})
    declared = model["shapes"][output["shape"]].get("members", {})
    members = {
        name: member
        for name, member in declared.items()
        if name != "ResponseMetadata" and not _is_a_file(model, member)
    }
    extra: dict[str, Shape] = {}
    if any(_is_expires_header(member) for member in members.values()):
        extra["ExpiresString"] = Scalar("string")
    return Record("", _Fields(service, output["shape"], "", members, extra))


def _is_a_file(model: Mapping[str, Any], member: Mapping[str, Any]) -> bool:
    """Whether the AWS CLI writes this member to a file instead of the answer."""
    shape = model["shapes"][member["shape"]]
    return any(one.get("streaming") or one.get("eventstream") for one in (shape, member))


def _is_expires_header(member: Mapping[str, Any]) -> bool:
    return member.get("location") == "header" and member.get("locationName") == "Expires"


def _shape(service: str, name: str, where: str) -> Shape:
    """Return the shape of a shape of botocore that stands at ``where``."""
    shape = _model(service)["shapes"][name]
    kind = shape["type"]
    if name in _UNREAD_SHAPES or shape.get("jsonvalue") or shape.get("document"):
        return Unknown()
    if kind == "structure":
        return Record(where, _Fields(service, name, where, shape.get("members", {}), {}))
    if kind == "list":
        return ListOf(_shape(service, shape["member"]["shape"], f"{where}[]"))
    if kind == "map":
        return MapOf(_shape(service, shape["value"]["shape"], f"{where}.*"))
    return _SCALARS.get(kind, Unknown())


class _Fields(Mapping[str, Shape]):
    """The fields of a structure, made when they are asked for: shapes may contain themselves."""

    def __init__(
        self,
        service: str,
        structure: str,
        where: str,
        members: Mapping[str, Mapping[str, Any]],
        extra: Mapping[str, Shape],
    ) -> None:
        self.service = service
        self.structure = structure
        self.where = where
        self.members = members
        self.made = dict(extra)
        self.names = list(dict.fromkeys([*members, *extra]))

    def __getitem__(self, name: str) -> Shape:
        if name not in self.made:
            member = self.members[name]
            if member.get("jsonvalue") or (self.service, self.structure, name) in _UNREAD_MEMBERS:
                self.made[name] = Unknown()
            else:
                where = f"{self.where}.{name}" if self.where else name
                self.made[name] = _shape(self.service, member["shape"], where)
        return self.made[name]

    def __contains__(self, name: object) -> bool:
        return name in self.members or name in self.made

    def __iter__(self) -> Iterator[str]:
        return iter(self.names)

    def __len__(self) -> int:
        return len(self.names)


# The names of an answer that are kept, each with what is kept inside it; None: all of it.
_Kept = dict[str, "_Kept | None"]


@cache
def _collected(service: str, operation: str) -> Shape:
    """Return what is left of an answer when the AWS CLI has put its pages together."""
    pages = _pages(service)[operation]
    kept: _Kept = {}
    paths = [*_listed(pages.get("result_key")), *_listed(pages.get("non_aggregate_keys"))]
    # The shorter paths first: a part of what is kept as a whole changes nothing.
    for path in sorted(paths, key=lambda path: path.count(".")):
        *above, last = path.split(".")
        level: _Kept | None = kept
        for name in above:
            level = None if level is None else level.setdefault(name, {})
        if level is not None:
            level[last] = None
    whole = _answer(service, operation)
    if not isinstance(whole, Record):
        return whole
    record = _part(whole, kept)
    fields = {**record.fields, "NextToken": Unknown()}
    return Record("", fields, record.left_out - {"NextToken"})


def _part(record: Record, kept: _Kept) -> Record:
    fields: dict[str, Shape] = {}
    for name, inside in kept.items():
        if name in record.fields:
            shape = record.fields[name]
            if inside is not None and isinstance(shape, Record):
                shape = _part(shape, inside)
            fields[name] = shape
    return Record(record.where, fields, frozenset(record.fields) - frozenset(fields))
