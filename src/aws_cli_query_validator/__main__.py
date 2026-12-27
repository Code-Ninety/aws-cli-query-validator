"""Joins the command to the process."""

import errno
import io
import os
import sys

from aws_cli_query_validator.command import run


def main() -> None:
    """Run the command with the arguments of this process."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        # A name in letters that this terminal does not know is no reason to crash.
        sys.stdout.reconfigure(errors="backslashreplace")
    output = io.StringIO()
    code = run(sys.argv[1:], sys.stdin.buffer, output, sys.stderr)
    try:
        sys.stdout.write(output.getvalue())
        sys.stdout.flush()
    except OSError as error:
        # A reader that stops early, such as `head`, does not change the result. Windows says
        # "invalid argument" then.
        gone = isinstance(error, BrokenPipeError) or (
            os.name == "nt" and error.errno == errno.EINVAL
        )
        if not gone:
            raise
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    sys.exit(code)


if __name__ == "__main__":
    main()
