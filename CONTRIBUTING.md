# Contributing

The most useful report is a query that is called wrong although it works, or a wrong one that is not
noticed. One command is enough; take out account numbers and names first.

To change the code you need Python 3.11 or newer.

```sh
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
python -m pip install --require-hashes -r requirements-dev.txt
python -m pip install --no-deps --no-build-isolation -e .
python scripts/check.py                           # every check; name one to run it alone
```

`mutation` changes the core on purpose: a test has to fail each time. It does not run on Windows.

- Write the test first and see it fail.
- `core/` works on text alone: no files, no network, no environment. Only `answers.py` knows botocore.
- The rule for a finding: it gives nothing or an error, whatever AWS answers. When in doubt, silence.
- The files in `tests/official/` come from AWS and jmespath.py and stay as they are.
- Pull requests are small and do one thing. CI has to pass.
