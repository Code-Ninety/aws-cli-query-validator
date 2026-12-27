"""Joins the command to the process."""

import io
import os
import sys

from aws_cli_query_validator.command import run


def main() -> None:
    """Run the command with the arguments of this process."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        # A name in letters that this terminal does not know is no reason to crash.
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        code = run(sys.argv[1:], sys.stdin.buffer, sys.stdout, sys.stderr)
        sys.stdout.flush()
    except BrokenPipeError:
        # A reader that stops early, such as `head`, is not an error.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)


if __name__ == "__main__":
    main()
