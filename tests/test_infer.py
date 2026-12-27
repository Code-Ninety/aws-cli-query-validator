import json
import time
from collections import Counter
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from aws_cli_query_validator.core.infer import MAX_SORTED, Outcome, Problem, closest, follow
from aws_cli_query_validator.core.query import HOLE, MAX_DEPTH, parse
from aws_cli_query_validator.core.shapes import (
    ListOf,
    MapOf,
    Record,
    Scalar,
    Shape,
    Unknown,
)
from support import Witness, admits, compiled, merged, official_cases, pairs

TEXT, NUMBER, BOOLEAN = Scalar("string"), Scalar("number"), Scalar("boolean")
TAG = Record("Hosts[].Tags[]", {"Key": TEXT, "Value": TEXT})
HOST = Record(
    "Hosts[]",
    {
        "HostId": TEXT,
        "State": Record("Hosts[].State", {"Name": TEXT}),
        "Tags": ListOf(TAG),
        "Disks": ListOf(ListOf(NUMBER)),
        "Ports": ListOf(NUMBER),
        "Size": NUMBER,
        "Encrypted": BOOLEAN,
        "Launched": Scalar("time"),
        "Labels": MapOf(TEXT),
        "Policy": Unknown(),
    },
)
ANSWER = Record("", {"Hosts": ListOf(HOST), "Owner": TEXT}, frozenset({"Count"}))


def of(query: str, answer: Shape = ANSWER) -> Outcome:
    return follow(parse(query), answer)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("@", ANSWER),
        ("Owner", TEXT),
        ("Hosts[].HostId", ListOf(TEXT)),
        ("Hosts[*].HostId", ListOf(TEXT)),
        ("Hosts[0].HostId", TEXT),
        ("Hosts[-1]", HOST),
        ("Hosts[1:3]", ListOf(HOST)),
        ("Hosts[::2].State.Name", ListOf(TEXT)),
        ("Hosts[].Tags[]", ListOf(TAG)),
        ("Hosts[*].Tags", ListOf(ListOf(TAG))),
        ("Hosts[*].Tags[*].Key", ListOf(ListOf(TEXT))),
        ("Hosts[].Disks[]", ListOf(ListOf(NUMBER))),
        ("Hosts[].Disks[][]", ListOf(NUMBER)),
        ("Hosts[].Disks | []", ListOf(ListOf(NUMBER))),
        ("Hosts[?State.Name=='on'][].Tags[?Key=='Name'].Value | [0]", ListOf(TEXT)),
        ("Hosts[].Tags[?Key=='Name'].Value | [0][0]", TEXT),
        ("Hosts[?State.Name=='on'].Tags[?length(@) > `0`]", ListOf(ListOf(TAG))),
        ("Hosts[?State.Name=='on'].Tags[0].Key", ListOf(TEXT)),
        ("Hosts[].Labels.anything", ListOf(TEXT)),
        ("Hosts[0].Labels.*", ListOf(TEXT)),
        ("Hosts[0].State.*", ListOf(Unknown())),
        ("Hosts[].Policy.Statement[0].Effect", ListOf(Unknown())),
        ("Hosts[].[HostId, State.Name]", ListOf(ListOf(TEXT))),
        ("Hosts[].[HostId, Size]", ListOf(ListOf(Unknown()))),
        ("Hosts[].{A: HostId, B: Tags}[].B[].Key", ListOf(TEXT)),
        ("Hosts[0].HostId || Owner", TEXT),
        ("Hosts[0].HostId || `null`", TEXT),
        ("Hosts[0].Size && Owner", Unknown()),
        ("!Owner", BOOLEAN),
        ("Hosts[?Launched > '2026-01-01']", ListOf(HOST)),
        ("Hosts[?Launched > `1700000000`]", ListOf(HOST)),
        ("Hosts[?HostId >= 'h']", ListOf(HOST)),
        ("Hosts[?Size > `10`]", ListOf(HOST)),
        ("Hosts[?Encrypted]", ListOf(HOST)),
        ("Hosts[?!Encrypted]", ListOf(HOST)),
        ("Hosts[?Encrypted == `true` || Size != `null`]", ListOf(HOST)),
        ("Hosts[?Tags == `null`]", ListOf(HOST)),
        ("Hosts[?Tags == `[]`]", ListOf(HOST)),
        ("Hosts[?State == `{}`]", ListOf(HOST)),
        ("Hosts[?Policy == 'x' && Policy == `1`]", ListOf(HOST)),
        ('`[{"a": 1}]`[].a', ListOf(NUMBER)),
        ("abs(Hosts[0].Size)", NUMBER),
        ("avg(Hosts[].Size)", NUMBER),
        ("ceil(`1.5`)", NUMBER),
        ("abs(Hosts[0].Launched)", NUMBER),
        ("reverse(Hosts[0].Launched)", Unknown()),
        ("sort(`[null]`)", ListOf(Scalar("null"))),
        ("sort_by(Hosts, &HostId)", ListOf(HOST)),
        ("Hosts[?`1700000000` == Launched]", ListOf(HOST)),
        ("Hosts[?Launched == '2026-01-01']", ListOf(HOST)),
        ("`null`.a", Unknown()),
        ("`null`[0]", Unknown()),
        ("&Owner", Unknown()),
        ("floor(`1.5`)", NUMBER),
        ("contains(Owner, 'a')", BOOLEAN),
        ("Hosts[?contains(Tags[].Key, 'Name')]", ListOf(HOST)),
        ("starts_with(Owner, 'a')", BOOLEAN),
        ("ends_with(Owner, 'a')", BOOLEAN),
        ("starts_with(Hosts[0].Launched, '2026')", BOOLEAN),
        ("join(', ', Hosts[].HostId)", TEXT),
        ("keys(Hosts[0].Labels)", ListOf(TEXT)),
        ("keys(@)", ListOf(TEXT)),
        ("values(Hosts[0].Labels)", ListOf(TEXT)),
        ("values(Hosts[0].State)", ListOf(Unknown())),
        ("length(Hosts)", NUMBER),
        ("length(Owner)", NUMBER),
        ("length(@)", NUMBER),
        ("map(&HostId, Hosts)", ListOf(TEXT)),
        ("max(Hosts[].Size)", NUMBER),
        ("min(Hosts[].HostId)", TEXT),
        ("max_by(Hosts, &Size)", HOST),
        ("min_by(Hosts, &Launched).HostId", TEXT),
        ("merge(Hosts[0].State, {A: Owner})", Unknown()),
        ("not_null(Owner, Hosts[0].HostId)", TEXT),
        ("not_null(Owner)", TEXT),
        ("not_null(Owner, Hosts[0].Size)", Unknown()),
        ("reverse(Hosts)", ListOf(HOST)),
        ("reverse(Owner)", TEXT),
        ("sort(Hosts[].Size)", ListOf(NUMBER)),
        ("sort_by(Hosts, &Launched)[-1].HostId", TEXT),
        ("sum(Hosts[].Size)", NUMBER),
        ("to_array(Owner)", ListOf(TEXT)),
        ("to_array(Hosts)", ListOf(HOST)),
        ("to_number(Owner)", NUMBER),
        ("to_string(Hosts)", TEXT),
        ("type(Hosts)", TEXT),
        ("Hosts[].Policy | length(@[0])", NUMBER),
    ],
)
def test_right_queries_and_the_shape_of_their_result(query: str, expected: Shape) -> None:
    assert of(query) == Outcome(expected, ())


HOST_NAMES = set(HOST.fields)


@pytest.mark.parametrize(
    ("query", "at", "code", "message"),
    [
        ("Hosts[].HostID", 8, "unknown-field", '"HostID" is not in Hosts[]'),
        ("owner", 0, "unknown-field", '"owner" is not in the answer'),
        ("Hosts[].Tags[].Name", 15, "unknown-field", '"Name" is not in Hosts[].Tags[]'),
        ("Hosts[?Stat.Name=='on'].HostId", 7, "unknown-field", '"Stat" is not in Hosts[]'),
        (
            'Hosts[?State.Name=="on"]',
            19,
            "unknown-field",
            "\"on\" is not in Hosts[]; a text is written 'on'",
        ),
        (
            'Hosts[?"on"==State.Name]',
            7,
            "unknown-field",
            "\"on\" is not in Hosts[]; a text is written 'on'",
        ),
        (
            "Hosts[?State.Name==on]",
            19,
            "unknown-field",
            "\"on\" is not in Hosts[]; a text is written 'on'",
        ),
        ("Hosts[?Stat=='on']", 7, "unknown-field", '"Stat" is not in Hosts[]'),
        ("length(Host)", 7, "unknown-field", '"Host" is not in the answer'),
        (
            "starts_with(Owner, web)",
            19,
            "unknown-field",
            "\"web\" is not in the answer; a text is written 'web'",
        ),
        (
            "'x' == Count",
            7,
            "left-out-by-paging",
            '"Count" is left out when the AWS CLI collects all pages; --no-paginate keeps it',
        ),
        (
            "Hosts[].Disks | [?a=='1']",
            18,
            "not-an-object",
            '"a" gives nothing here: it stands after a list',
        ),
        (
            "Hosts[?State.Name=='on'].Tags[?length(@).x]",
            41,
            "not-an-object",
            '"x" gives nothing here: it stands after a number',
        ),
        (
            "keys(Hosts[0].Launched)",
            0,
            "wrong-arguments",
            "argument 1 of keys() cannot be a time",
        ),
        (
            "not_null(Owner, &Owner)",
            0,
            "wrong-arguments",
            "argument 2 of not_null() must not begin with &",
        ),
        (
            "Hosts[?Encrypted==true]",
            18,
            "unknown-field",
            '"true" is not in Hosts[]; the value is written `true`, in backticks',
        ),
        (
            "Hosts[?Size!=null]",
            13,
            "unknown-field",
            '"null" is not in Hosts[]; the value is written `null`, in backticks',
        ),
        (
            "Hosts[].{Id: HostId}[].HostId",
            23,
            "unknown-field",
            '"HostId" is not in the object made with {...}',
        ),
        ("missing || Owner", 0, "unknown-field", '"missing" is not in the answer'),
        ("sort_by(Hosts, &size)", 16, "unknown-field", '"size" is not in Hosts[]'),
        ("map(&hostId, Hosts)", 5, "unknown-field", '"hostId" is not in Hosts[]'),
        (
            "Count",
            0,
            "left-out-by-paging",
            '"Count" is left out when the AWS CLI collects all pages; --no-paginate keeps it',
        ),
        (
            "Hosts.HostId",
            6,
            "not-an-object",
            '"HostId" gives nothing here: it stands after a list; write [].HostId',
        ),
        (
            "Hosts.Hostid",
            6,
            "not-an-object",
            '"Hostid" gives nothing here: it stands after a list',
        ),
        (
            "Hosts[] | HostId",
            10,
            "not-an-object",
            '"HostId" gives nothing here: it stands after a list; write [].HostId',
        ),
        ("Owner.Name", 6, "not-an-object", '"Name" gives nothing here: it stands after text'),
        (
            "Hosts[].Size.Name",
            13,
            "not-an-object",
            '"Name" gives nothing here: it stands after a number',
        ),
        (
            "Hosts[].Encrypted.Name",
            18,
            "not-an-object",
            '"Name" gives nothing here: it stands after true or false',
        ),
        (
            "Hosts[].Launched.Name",
            17,
            "not-an-object",
            '"Name" gives nothing here: it stands after a time',
        ),
        ("Hosts.*", 0, "not-an-object", "* gives nothing here: it stands after a list"),
        ("Owner.*", 0, "not-an-object", "* gives nothing here: it stands after text"),
        ("Owner[]", 0, "not-a-list", "[] gives nothing here: it stands after text"),
        ("Owner[0]", 0, "not-a-list", "[0] gives nothing here: it stands after text"),
        ("[0].HostId", 0, "not-a-list", "[0] gives nothing here: it stands after an object"),
        (
            "Hosts[].State[*].Name",
            8,
            "not-a-list",
            "[*] gives nothing here: it stands after an object",
        ),
        (
            "Hosts[].Labels[?a=='b']",
            8,
            "not-a-list",
            "[?...] gives nothing here: it stands after an object",
        ),
        ("Owner[1:2]", 0, "not-a-list", "[:] gives nothing here: it stands after text"),
        ("Hosts[::0]", 0, "wrong-arguments", "a slice cannot have the step 0"),
        (
            "Hosts[?Encrypted=='true']",
            7,
            "wrong-comparison",
            "true or false never equals text",
        ),
        ("Hosts[?Size=='10']", 7, "wrong-comparison", "a number never equals text"),
        ("Hosts[?HostId!=`10`]", 7, "wrong-comparison", "text never equals a number"),
        ("Hosts[?Tags=='Name']", 7, "wrong-comparison", "a list never equals text"),
        ("Hosts[?State=='on']", 7, "wrong-comparison", "an object never equals text"),
        ("Hosts[?Labels==`[]`]", 7, "wrong-comparison", "an object never equals a list"),
        ("Hosts[?Encrypted>`1`]", 7, "wrong-comparison", "true or false has no order"),
        ("Hosts[?`1`<Tags]", 7, "wrong-comparison", "a list has no order"),
        ("Hosts[?State<=`1`]", 7, "wrong-comparison", "an object has no order"),
        ("Hosts[?Policy>=`null`]", 7, "wrong-comparison", "null has no order"),
        ("Hosts[?Size>'10']", 7, "wrong-comparison", "a number and text have no order"),
        ("lenght(Hosts)", 0, "unknown-function", "there is no function lenght()"),
        ("length()", 0, "wrong-arguments", "length() takes 1 argument, not 0"),
        ("contains(Owner)", 0, "wrong-arguments", "contains() takes 2 arguments, not 1"),
        ("not_null()", 0, "wrong-arguments", "not_null() takes at least 1 argument, not 0"),
        (
            "length(Hosts[0].Size)",
            0,
            "wrong-arguments",
            "argument 1 of length() cannot be a number",
        ),
        (
            "join(',', Hosts[].Ports[])",
            0,
            "wrong-arguments",
            "argument 2 of join() cannot be a list of numbers",
        ),
        (
            "sum(Hosts[].HostId)",
            0,
            "wrong-arguments",
            "argument 1 of sum() cannot be a list of texts",
        ),
        (
            "max(Hosts)",
            0,
            "wrong-arguments",
            "argument 1 of max() cannot be a list of objects",
        ),
        (
            "sort(Hosts[].Disks[])",
            0,
            "wrong-arguments",
            "argument 1 of sort() cannot be a list of lists",
        ),
        (
            "sort_by(Hosts, HostId)",
            0,
            "wrong-arguments",
            "argument 2 of sort_by() must begin with &",
        ),
        (
            "length(&Hosts)",
            0,
            "wrong-arguments",
            "argument 1 of length() must not begin with &",
        ),
        ("sort_by(Hosts, &Tags)", 0, "wrong-arguments", "sort_by() cannot sort by a list"),
        (
            "max_by(Hosts, &Encrypted)",
            0,
            "wrong-arguments",
            "max_by() cannot sort by true or false",
        ),
    ],
)
def test_what_is_wrong_and_where(query: str, at: int, code: str, message: str) -> None:
    first = of(query).problems[0]
    assert (first.at, first.code, first.message) == (at, code, message)


@pytest.mark.parametrize(
    ("query", "number"),
    [
        ("Hosts[].hostid.Name[0].x", 1),
        ("Hosts[].{A: a, B: b, C: HostId}", 2),
        ("Hosts[?a=='1' && b=='2'].c", 3),
        ("Owner[].x[0].y", 1),
        ("nope(a, b).c", 1),
        ("sort_by(Owner, &x)", 1),
        ("sort_by(Hosts, &Tags)[0].x", 1),
        ("Hosts[?Tags.x=='1'].Tags[?length(@) > `0`]", 1),
        ("Hosts[?Size=='1' || Tags.x].Tags[?length(@) > `0`]", 2),
        ("Hosts[?Encrypted=='true'].HostId", 1),
    ],
)
def test_one_mistake_is_reported_once(query: str, number: int) -> None:
    problems = of(query).problems
    assert len(problems) == number
    assert list(problems) == sorted(problems, key=lambda problem: problem.at)


SECOND_FILTER = (
    "this filter is asked of whole lists, because it follows another filter; "
    "write [] after the first one: [?...][]"
)


def test_a_filter_after_a_filter() -> None:
    """jmespath.py asks the second filter of the lists that the first one gives: nothing is left."""
    data = {"Hosts": [{"State": {"Name": "on"}, "Tags": [{"Key": "Name", "Value": "a"}]}]}
    wrong = "Hosts[?State.Name=='on'].Tags[?Key=='Name'].Value"
    right = "Hosts[?State.Name=='on'][].Tags[?Key=='Name'].Value"
    assert Witness().visit(compiled(wrong), data) == []
    assert Witness().visit(compiled(right), data) == [["a"]]
    found = (Problem(31, "filter-after-filter", SECOND_FILTER),)
    assert of(wrong) == Outcome(ListOf(Unknown()), found)
    assert of(right) == Outcome(ListOf(ListOf(TEXT)), ())
    # A name that is wrong anyway is still the first filter's or the condition's own mistake.
    assert [p.code for p in of("Hosts[?state=='on'].Tags[0]").problems] == ["unknown-field"]


def test_after_a_mistake_nothing_more_is_known() -> None:
    assert of("Hosts[].hostid").shape == ListOf(Unknown())
    assert of("owner").shape == Unknown()
    assert of("nope(Owner)").shape == Unknown()
    assert of("abs(Owner)").shape == Unknown()
    assert of("sort_by(Hosts, &Tags)").shape == Unknown()


def test_the_names_that_do_exist() -> None:
    [problem] = of("Hosts[].hostid").problems
    assert problem.names[0] == "HostId"
    assert set(problem.names) == HOST_NAMES
    [problem] = of("Hosts.HostId").problems
    assert problem.names[0] == "HostId"
    [problem] = of("lenght(Hosts)").problems
    assert problem.names[0] == "length"
    [problem] = of("Count").problems
    assert set(problem.names) == {"Hosts", "Owner"}
    [problem] = of("Owner.x").problems
    assert problem.names == ()


def test_a_place_that_the_shell_fills_in_is_not_judged() -> None:
    assert not of(f"Hosts[?HostId=='{HOLE}']").problems
    assert not of(f"Hosts[?Size==`{HOLE}`]").problems
    assert not of(f"Hosts[?Encrypted==`{HOLE}`]").problems
    # Between single quotes it stays a text, whatever is filled in.
    assert [p.code for p in of(f"Hosts[?Size=='{HOLE}']").problems] == ["wrong-comparison"]


@pytest.mark.parametrize(
    ("name", "names", "expected"),
    [
        ("vpcid", ["Id", "Vpc", "VpcId"], ("VpcId", "Vpc", "Id")),
        ("PublicIP", ["VpcId", "PublicIpAddress"], ("PublicIpAddress", "VpcId")),
        ("zzz", ["b", "a"], ("b", "a")),
        ("a", [], ()),
    ],
)
def test_closest(name: str, names: list[str], expected: tuple[str, ...]) -> None:
    assert closest(name, names) == expected


DEPENDS_ON_THE_DATA = {
    "avg(array)",
    "join(',', `[\"a\", 0]`)",
    "max(array)",
    "max_by(people, &extra)",
    "min(array)",
    "min_by(people, &extra)",
    "sort(array)",
    "sort_by(people, &extra)",
    "sort_by(people, &name)",
    "sum(array)",
}
"""Lists of texts and numbers mixed: the official answer is an error, our shape is ``Unknown``."""


def test_official_errors_are_found_before_the_query_runs() -> None:
    silent, found = set(), Counter[str]()
    for given_data, case in official_cases():
        if case.get("error", "syntax") == "syntax":
            continue
        problems = of(case["expression"], merged([given_data])).problems
        if problems:
            found[case["error"]] += 1
        else:
            silent.add(case["expression"])
    assert silent <= DEPENDS_ON_THE_DATA
    assert found["invalid-type"] > 10
    assert found["invalid-arity"] > 0


def test_official_results_have_the_shape_we_foretell() -> None:
    wrong = []
    for given_data, case in official_cases():
        if "result" in case:
            shape = of(case["expression"], merged([given_data])).shape
            if not admits(shape, case["result"]):
                wrong.append((case["expression"], case["result"], shape))
    assert not wrong


def false_alarms(query: str, data: Any) -> list[Problem]:
    """Names we call wrong although jmespath.py, run on the data, gets something from them."""
    witness, tree, ours = Witness(), compiled(query), parse(query)
    witness.visit(tree, data)
    named = {
        problem.at: problem
        for problem in follow(ours, merged([data])).problems
        if problem.code in {"unknown-field", "not-an-object"} and problem.message.startswith('"')
    }
    return [
        named[node.at]
        for theirs, node in pairs(tree, ours)
        if node.kind == "field" and node.at in named
        if any(value is not None for value in witness.gave.get(id(theirs), []))
    ]


def test_no_name_that_gives_something_in_an_official_case_is_called_wrong() -> None:
    for data, case in official_cases():
        if "error" not in case:
            assert not false_alarms(case["expression"], data), case["expression"]


def test_a_path_that_gives_nothing_in_an_official_case_is_called_wrong() -> None:
    """Paths of plain names: when the official result is null, one of the names does not exist."""
    count = 0
    for data, case in official_cases():
        if "result" not in case or case["result"] is not None:
            continue
        tree = parse(case["expression"])
        parts = {tree.kind, *(child.kind for child in tree.children)}
        if parts <= {"field", "subexpression"} and "null" not in json.dumps(data):
            count += 1
            assert of(case["expression"], merged([data])).problems, case["expression"]
    assert count > 5


NAMES = st.sampled_from("abc")
DATA = st.recursive(
    st.none() | st.booleans() | st.integers(0, 3) | st.sampled_from(["", "x", "y"]),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(NAMES, inner, max_size=3),
    max_leaves=10,
)


def _grow(inner: st.SearchStrategy[str]) -> st.SearchStrategy[str]:
    return st.one_of(
        st.tuples(inner, NAMES).map(lambda p: f"{p[0]}.{p[1]}"),
        st.tuples(inner, st.sampled_from(["[]", "[*]", "[0]", "[-1]", "[1:]", ".*"])).map("".join),
        st.tuples(inner, inner).map(lambda p: f"{p[0]}[?{p[1]}]"),
        st.tuples(inner, inner, st.sampled_from([" || ", " && ", " | ", " == ", " != "])).map(
            lambda p: f"({p[0]}{p[2]}{p[1]})"
        ),
        st.tuples(inner, inner).map(lambda p: f"[{p[0]}, {p[1]}]"),
        st.tuples(inner, inner).map(lambda p: f"{{a: {p[0]}, b: {p[1]}}}"),
        inner.map(lambda q: f"!{q}"),
        st.tuples(st.sampled_from(["to_array", "to_string", "type", "not_null"]), inner).map(
            lambda p: f"{p[0]}({p[1]})"
        ),
    )


@given(
    DATA, st.recursive(NAMES | st.sampled_from(["@", "`1`", "'x'", "`null`"]), _grow, max_leaves=6)
)
def test_agrees_with_jmespath_on_any_data(data: Any, query: str) -> None:
    result = Witness().visit(compiled(query), data)
    assert admits(of(query, merged([data])).shape, result)
    assert not false_alarms(query, data)


@pytest.mark.slow
@pytest.mark.parametrize("around", ["not_null({})", "[{}]", "!{}", "x[?{}]"])
def test_follows_the_deepest_query_that_is_read(around: str) -> None:
    query = "Owner"
    for _ in range(MAX_DEPTH - 1):
        query = around.replace("{}", query)
    of(query)


def test_only_the_first_mistakes_of_a_query_have_sorted_names() -> None:
    query = "[" + ", ".join(["hosts"] * (MAX_SORTED + 1)) + "]"
    first, *_, last = of(query, Record("", {"Owner": TEXT, "Hosts": TEXT})).problems
    assert first.names == ("Hosts", "Owner")
    assert last.names == ("Owner", "Hosts")


def test_time_grows_evenly() -> None:
    names = {f"Name{number}": TEXT for number in range(1000)}
    start = time.process_time()
    query = "[" + ", ".join(f"x[?Name{number}=='a']" for number in range(1000)) + "]"
    assert not of(query, Record("", {"x": ListOf(Record("x[]", names))})).problems
    assert time.process_time() - start < 60
