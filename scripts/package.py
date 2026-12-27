"""Builds the package, checks its size, installs it in an empty environment and uses it."""

import json
import subprocess
import sys
import tempfile
import tomllib
import venv
from pathlib import Path

NAME = "aws-cli-query-validator"
MODULE = NAME.replace("-", "_")


def main() -> None:
    """Build, measure, install and use; the first failure stops with an error."""
    project = tomllib.loads(Path("pyproject.toml").read_text("utf-8"))["project"]
    budget = json.loads(Path("size-budget.json").read_text("utf-8"))
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        # Without --wheel the wheel is built from the source archive, so that is tested too.
        build = [sys.executable, "-m", "build", "--no-isolation", "--outdir", name]
        subprocess.run(build, check=True, stdout=subprocess.DEVNULL)
        [wheel] = folder.glob("*.whl")
        [archive] = folder.glob("*.tar.gz")
        sizes = {
            "wheel": wheel.stat().st_size,
            "archive": archive.stat().st_size,
            "dependencies": len(project["dependencies"]),
        }
        for what, size in sizes.items():
            print(f"{what}: {size} of {budget[what]}")
        if any(size > budget[what] for what, size in sizes.items()):
            sys.exit("Larger than size-budget.json allows.")

        venv.create(folder / "env", with_pip=True)
        scripts = folder / "env" / ("Scripts" if sys.platform == "win32" else "bin")
        pip = [str(scripts / "python"), "-m", "pip", "--disable-pip-version-check", "install", "-q"]
        subprocess.run([*pip, wheel], check=True)

        use = f"import {MODULE}; assert {MODULE}.check_query('sts', 'get-caller-identity', 'x')"
        subprocess.run([scripts / "python", "-c", use], check=True, cwd=folder)
        script = "aws sts get-caller-identity --query "
        wrong = '-:1:37: "Acount" is not in the answer [unknown-field]\n'
        names = "    there is: Account, Arn, UserId\n"
        expect([scripts / NAME, "-"], f"{script}Account\n", 0, "")
        expect([scripts / NAME, "-"], f"{script}Acount\n", 1, wrong + names)
        numbers = f"{project['version']} (botocore "
        result = subprocess.run(
            [scripts / "python", "-m", MODULE, "--version"],
            check=True,
            capture_output=True,
            text=True,
        )
        if not result.stdout.startswith(numbers):
            sys.exit(f"--version printed {result.stdout}")
    print("library and command work")


def expect(command: list[str | Path], stdin: str, code: int, stdout: str) -> None:
    """Run a command and stop when its exit code or its output is another."""
    result = subprocess.run(command, check=False, input=stdin, capture_output=True, text=True)
    if (result.returncode, result.stdout) != (code, stdout):
        sys.exit(f"{command} gave {result}")


if __name__ == "__main__":
    main()
