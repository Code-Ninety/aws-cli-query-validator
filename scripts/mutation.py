"""Changes the core on purpose; every change has to break a test. Not on Windows.

A change that no test can notice is named, with the reason, in ``harmless_changes.json``.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

MUTMUT = [sys.executable, "-m", "mutmut"]
CORE = "aws_cli_query_validator.core."
# A change that makes the tests hang is noticed too.
NOTICED = {"killed", "timeout"}


def main() -> int:
    """Run mutmut and fail when a change went unnoticed and is not known to be harmless."""
    # With a pattern every change is tried again, also when an earlier result is there.
    command = [*MUTMUT, "run", "--max-children", "2", f"{CORE}*"]
    run = subprocess.run(command, check=False, capture_output=True, text=True)
    if run.returncode:
        print(run.stdout[-3000:], run.stderr[-3000:])
        return 1
    results = dict(
        line.strip().rsplit(": ", 1)
        for line in output("results", "--all", "true").splitlines()
        if line.strip().startswith(CORE)
    )
    reasons = json.loads(Path(__file__).with_name("harmless_changes.json").read_text("utf-8"))
    harmless = {change for changes in reasons.values() for change in changes}
    unnoticed = {name: described(name) for name in results if results[name] not in NOTICED}
    open_changes = {name: what for name, what in unnoticed.items() if what not in harmless}
    print(
        f"{len(results) - len(unnoticed)} of {len(results)} changes broke a test, "
        f"{len(unnoticed) - len(open_changes)} are known to be harmless"
    )
    for name, what in open_changes.items():
        print(f"{results[name]}: {what}\n    python -m mutmut show {name}")
    for what in sorted(harmless - set(unnoticed.values())):
        print(f"no longer needed in harmless_changes.json: {what}")
    return int(not results or bool(open_changes) or bool(harmless - set(unnoticed.values())))


def output(*arguments: str) -> str:
    """Return what mutmut prints."""
    return subprocess.run(
        [*MUTMUT, *arguments], check=True, stdout=subprocess.PIPE, text=True
    ).stdout


def described(name: str) -> str:
    """Return the function and the changed lines: they stay the same when the numbers move."""
    function = re.sub(r"__mutmut_\d+$", "", name.removeprefix(CORE))
    function = re.sub(r"xǁ(\w+)ǁ", r"\1.", function).replace(".x_", ".")
    added = [
        line[1:].strip()
        for line in output("show", name).splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    return f"{function}: {' '.join(added)}"


if __name__ == "__main__":
    sys.exit(main())
