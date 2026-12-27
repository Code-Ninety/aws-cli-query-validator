import io
import json
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from aws_cli_query_validator import command

NAME = "aws-cli-query-validator"
RIGHT = b"aws sts get-caller-identity --query Account\n"
WRONG = b"aws sts get-caller-identity --query Acount\n"
LINES = ':1:37: "Acount" is not in the answer [unknown-field]\n    there is: Account, Arn, UserId\n'
SKIPPED = b'aws sts get-caller-identity --query "$Q"\n'


def run(*arguments: str, stdin: bytes = b"") -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = command.run(arguments, io.BytesIO(stdin), out, err)
    return code, out.getvalue(), err.getvalue()


def summary(checked: int, mistakes: int, skipped: int) -> str:
    return f"queries checked: {checked}, mistakes: {mistakes}, not checked: {skipped}\n"


def test_exit_code_says_whether_something_was_found() -> None:
    assert run("-", stdin=b"") == (0, "", summary(0, 0, 0))
    assert run("-", stdin=RIGHT) == (0, "", summary(1, 0, 0))
    assert run("-", stdin=WRONG) == (1, "-" + LINES, summary(1, 1, 0))


def test_what_was_not_checked_is_counted_and_listed_on_request() -> None:
    hint = " (see them with --skipped)\n"
    assert run("-", stdin=SKIPPED) == (0, "", summary(0, 0, 1).rstrip() + hint)
    line = (
        "-:1:38: not checked: a part of the query comes from a variable or a command [variable]\n"
    )
    assert run("--skipped", "-", stdin=SKIPPED) == (0, line, summary(0, 0, 1))


def test_only_the_eight_closest_names_are_printed() -> None:
    script = b"aws ec2 describe-instances --query 'Reservations[].Instances[].InstanceID'"
    _, out, _ = run("-", stdin=script)
    names = out.splitlines()[1]
    assert names.startswith("    there is: InstanceId, ")
    assert names.count(",") == 7
    assert names.endswith(" more")


def test_reads_files_by_their_names(tmp_path: Path) -> None:
    script, page, steps = tmp_path / "a.sh", tmp_path / "b.md", tmp_path / "c.yml"
    script.write_bytes(WRONG)
    page.write_bytes(b"```sh\n" + WRONG + b"```\n")
    steps.write_bytes(b"run: " + WRONG)
    code, out, err = run(str(script), str(page), str(steps))
    assert code == 1
    assert [line for line in out.splitlines() if "there is" not in line] == [
        f'{script}:1:37: "Acount" is not in the answer [unknown-field]',
        f'{page}:2:37: "Acount" is not in the answer [unknown-field]',
        f'{steps}:1:42: "Acount" is not in the answer [unknown-field]',
    ]
    assert err == summary(3, 3, 0)


def test_looks_through_a_folder(tmp_path: Path) -> None:
    for name, content in {
        "b/two.bash": WRONG,
        "a/one.sh": WRONG,
        "a/three.txt": WRONG,
        "deploy": b"#!/usr/bin/env bash\n" + WRONG,
        "sh": b"#!/bin/sh -e\n" + WRONG,
        "tool": b"#!/usr/bin/env python3\n" + WRONG,
        "plain": WRONG,
        "empty": b"",
        ".github/workflows/ci.yaml": b"run: " + WRONG,
        ".git/hooks/x.sh": WRONG,
        "node_modules/x/x.sh": WRONG,
    }.items():
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    _, out, err = run("--json", str(tmp_path))
    paths = [Path(file["path"]).relative_to(tmp_path) for file in json.loads(out)["files"]]
    assert sorted(path.as_posix() for path in paths) == [
        ".github/workflows/ci.yaml",
        "a/one.sh",
        "b/two.bash",
        "deploy",
        "sh",
    ]
    assert err == ""
    assert run(str(tmp_path))[1] == run(str(tmp_path))[1]


def test_does_not_follow_links_out_of_a_folder(tmp_path: Path) -> None:
    outside, inside = tmp_path / "outside", tmp_path / "inside"
    outside.mkdir()
    inside.mkdir()
    (outside / "a.sh").write_bytes(WRONG)
    try:
        (inside / "a.sh").symlink_to(outside / "a.sh")
        (inside / "folder").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this system makes no links")
    assert run(str(inside)) == (0, "", summary(0, 0, 0))


def test_prints_json() -> None:
    code, out, _ = run("--json", "-", stdin=WRONG + SKIPPED)
    finding = {
        "line": 1,
        "column": 37,
        "code": "unknown-field",
        "message": '"Acount" is not in the answer',
        "names": ["Account", "Arn", "UserId"],
    }
    skipped = {
        "line": 2,
        "column": 38,
        "code": "variable",
        "message": "a part of the query comes from a variable or a command",
    }
    files = [{"path": "-", "checked": 1, "findings": [finding], "skipped": [skipped]}]
    assert (code, json.loads(out)) == (1, {"botocore": version("botocore"), "files": files})


def test_says_which_file_it_could_not_read_and_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone, wrong, other = tmp_path / "gone.sh", tmp_path / "wrong.sh", tmp_path / "other.sh"
    wrong.write_bytes(WRONG)
    other.write_bytes(b"\xff")
    code, out, err = run(str(gone), str(other), str(wrong))
    assert (code, out) == (2, f"{wrong}{LINES}")
    assert err.splitlines() == [
        f"{NAME}: {gone}: No such file or directory",
        f"{NAME}: {other}: The file is not UTF-8 text.",
        summary(1, 1, 0).rstrip(),
    ]
    monkeypatch.setattr(command, "MAX_BYTES", 1)
    code, _, err = run("-", stdin=b"aa")
    assert code == 2
    assert err.startswith(f"{NAME}: -: The file is larger than 1 bytes.\n")
    monkeypatch.undo()
    assert run("-", stdin=b" " * 2_000_001)[0] == 2


def test_a_name_too_long_for_a_file_is_no_crash() -> None:
    code, _, err = run("a" * 5000)
    assert code == 2
    assert err.startswith(f"{NAME}: aaa")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has other rights")
def test_a_file_that_may_not_be_looked_at_is_named(tmp_path: Path) -> None:
    closed = tmp_path / "closed"
    closed.mkdir()
    (closed / "a.sh").write_bytes(WRONG)
    (closed / "a.txt").write_bytes(WRONG)
    (tmp_path / "b.sh").write_bytes(WRONG)
    closed.chmod(0o400)
    try:
        code, out, err = run(str(tmp_path))
    finally:
        closed.chmod(0o700)
    assert (code, out) == (2, f"{tmp_path / 'b.sh'}{LINES}")
    assert err.splitlines()[0] == f"{NAME}: {closed / 'a.sh'}: Permission denied"


def test_prints_names_that_the_terminal_cannot_show() -> None:
    script = "aws sts get-caller-identity --query '\"\u65e5\"'".encode()
    result = subprocess.run(
        [sys.executable, "-m", "aws_cli_query_validator", "-"],
        check=False,
        input=script,
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
    )
    assert result.returncode == 1
    assert result.stdout.startswith(b'-:1:38: "\\u65e5" is not in the answer')


def test_nothing_from_a_script_controls_the_terminal() -> None:
    script = "aws sts get-caller-identity --query '\"\\u001b[31m\\u202e" + "a" * 500 + "\"'\n"
    code, out, _ = run("-", stdin=script.encode())
    assert code == 1
    assert out.replace("\n", "").isprintable()
    assert "\\x1b[31m\\u202e" in out
    assert len(out) < 500


@pytest.mark.parametrize(("option", "code"), [("--help", 0), ("--version", 0), ("--wrong", 2)])
def test_options_that_end_the_command(
    option: str, code: int, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stop:
        run(option)
    assert stop.value.code == code
    assert any(capsys.readouterr())


def test_the_version_names_botocore_too(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        run("--version")
    assert capsys.readouterr().out == f"{version(NAME)} (botocore {version('botocore')})\n"


def test_a_file_is_needed(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        run()
    assert stop.value.code == 2
    assert "file" in capsys.readouterr().err


def test_a_reader_that_stops_early_does_not_change_the_exit_code(tmp_path: Path) -> None:
    file = tmp_path / "a.sh"
    file.write_bytes(WRONG)
    process = subprocess.Popen(
        [sys.executable, "-m", "aws_cli_query_validator", str(file)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert process.stdout
    process.stdout.close()
    assert process.stderr
    with process.stderr:
        assert b"Traceback" not in process.stderr.read()
    assert process.wait(20) == 1
