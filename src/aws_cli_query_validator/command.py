"""The command: reads files, prints what is found, answers with an exit code."""

import argparse
import json
import os
import re
from collections.abc import Iterator, Sequence
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from stat import S_ISREG
from typing import BinaryIO, TextIO

from aws_cli_query_validator.check import Finding, Report, check_script
from aws_cli_query_validator.core.texts import Kind

NOTHING_FOUND, FOUND, COULD_NOT_RUN = 0, 1, 2
MAX_BYTES = 8_000_000

_NAME = "aws-cli-query-validator"
_SHOWN_NAMES = 8
_NAME_LENGTH = 80
_MESSAGE_LENGTH = 300
_PATH_LENGTH = 4096
_KINDS: dict[str, Kind] = {".md": "markdown", ".markdown": "markdown", ".yml": "yaml"}
_KINDS[".yaml"] = "yaml"
_SCRIPTS = frozenset({".sh", ".bash", ".zsh", ".ksh"})
_LEFT_OUT = frozenset({".git", "node_modules", ".venv", "venv"})
_STARTS_A_SHELL = re.compile(
    rb"#![ \t]*(?:\S*/)?(?:env[ \t]+(?:-S[ \t]+)?(?:\S*/)?)?(?:sh|bash|zsh|ksh|dash)(?:\s|$)"
)


def run(arguments: Sequence[str], stdin: BinaryIO, stdout: TextIO, stderr: TextIO) -> int:
    """Run the command and return its exit code. Wrong arguments leave through ``SystemExit``."""
    options = _parser().parse_args(arguments)
    command = _Command(stdin, stdout, stderr, as_json=options.json, skipped=options.skipped)
    for name in options.paths:
        for path in command.files(name):
            command.check(path)
    return command.finish()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=_NAME,
        usage="%(prog)s [--skipped] [--json] FILE_OR_FOLDER...",
        description="Check the --query part of AWS CLI commands in scripts. Nothing is run.",
    )
    parser.add_argument(
        "paths",
        nargs="+",
        metavar="file_or_folder",
        help="shell scripts, Markdown, YAML, or folders of them; - reads a script from stdin",
    )
    parser.add_argument("--skipped", action="store_true", help="list the queries not checked")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    shown = f"{version(_NAME)} (botocore {version('botocore')})"
    parser.add_argument("--version", action="version", version=shown)
    return parser


def _printable(text: str, limit: int) -> str:
    """Cut a text and write out what could control the terminal."""
    if len(text) > limit:
        text = text[:limit] + "..."
    return "".join(
        character if character.isprintable() else character.encode("unicode_escape").decode("ascii")
        for character in text
    )


def _finding_lines(path: str, found: Finding) -> str:
    message = _printable(found.message, _MESSAGE_LENGTH)
    text = f"{path}:{found.line}:{found.column}: {message} [{found.code}]\n"
    if found.names:
        names = ", ".join(_printable(name, _NAME_LENGTH) for name in found.names[:_SHOWN_NAMES])
        more = len(found.names) - _SHOWN_NAMES
        text += f"    there is: {names}{f' and {more} more' if more > 0 else ''}\n"
    return text


class _Command:
    """One run: what was read, and where the results go."""

    def __init__(
        self,
        stdin: BinaryIO,
        stdout: TextIO,
        stderr: TextIO,
        *,
        as_json: bool,
        skipped: bool,
    ) -> None:
        self.stdin = stdin
        self.stdout = stdout
        self.stderr = stderr
        self.as_json = as_json
        self.list_skipped = skipped
        self.reports: list[tuple[str, Report]] = []
        self.failed = False

    def fail(self, path: str, why: str) -> None:
        self.failed = True
        self.stderr.write(f"{_NAME}: {_printable(path, _PATH_LENGTH)}: {why}\n")

    def files(self, name: str) -> Iterator[str]:
        """Return the file, or the scripts inside the folder, in the order of their names."""
        try:
            is_folder = name != "-" and Path(name).is_dir()
        except OSError:
            # Opening it as a file will say what is wrong.
            is_folder = False
        if not is_folder:
            yield name
            return
        found: list[Path] = []
        walk = os.walk(
            name, onerror=lambda error: self.fail(str(error.filename), str(error.strerror))
        )
        for folder, folders, names in walk:
            folders[:] = [inner for inner in folders if inner not in _LEFT_OUT]
            found += [Path(folder, one) for one in names]
        for path in sorted(found):
            if self.is_script(path):
                yield str(path)

    def is_script(self, path: Path) -> bool:
        """Whether to read a file found in a folder: by its ending, or else by its first line."""
        suffix = path.suffix.lower()
        if suffix and suffix not in _SCRIPTS and suffix not in _KINDS:
            return False
        try:
            # A link is no regular file here, nor is a pipe, which would never end.
            if not S_ISREG(path.lstat().st_mode):
                return False
            if suffix:
                return True
            with path.open("rb") as file:
                return _STARTS_A_SHELL.match(file.readline(200)) is not None
        except OSError as error:
            self.fail(str(path), str(error.strerror))
            return False

    def check(self, path: str) -> None:
        try:
            if path == "-":
                content = self.stdin.read(MAX_BYTES + 1)
            else:
                with Path(path).open("rb") as file:
                    content = file.read(MAX_BYTES + 1)
        except OSError as error:
            self.fail(path, str(error.strerror))
            return
        if len(content) > MAX_BYTES:
            self.fail(path, f"The file is larger than {MAX_BYTES} bytes.")
            return
        try:
            text = content.decode("utf-8-sig")
            report = check_script(text, _KINDS.get(Path(path).suffix.lower(), "shell"))
        except UnicodeDecodeError:
            self.fail(path, "The file is not UTF-8 text.")
        except ValueError as error:
            self.fail(path, str(error))
        else:
            self.reports.append((path, report))
            if not self.as_json:
                self.show(_printable(path, _PATH_LENGTH), report)

    def show(self, path: str, report: Report) -> None:
        for found in report.findings:
            self.stdout.write(_finding_lines(path, found))
        if self.list_skipped:
            for left in report.skipped:
                message = _printable(left.message, _MESSAGE_LENGTH)
                place = f"{path}:{left.line}:{left.column}"
                self.stdout.write(f"{place}: not checked: {message} [{left.code}]\n")

    def finish(self) -> int:
        """Print what comes at the end and return the exit code."""
        mistakes = sum(len(report.findings) for _, report in self.reports)
        if self.as_json:
            files = [{"path": path, **asdict(report)} for path, report in self.reports]
            json.dump({"botocore": version("botocore"), "files": files}, self.stdout)
            self.stdout.write("\n")
        else:
            checked = sum(report.checked for _, report in self.reports)
            skipped = sum(len(report.skipped) for _, report in self.reports)
            hint = " (see them with --skipped)" if skipped and not self.list_skipped else ""
            self.stderr.write(
                f"queries checked: {checked}, mistakes: {mistakes}, not checked: {skipped}{hint}\n"
            )
        if self.failed:
            return COULD_NOT_RUN
        return FOUND if mistakes else NOTHING_FOUND
