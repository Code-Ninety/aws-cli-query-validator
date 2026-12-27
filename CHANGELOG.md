# Changelog

## [1.0.0] - 2026-12-27

First version.

- Reads shell scripts, Markdown and YAML files, or folders of them, and checks the `--query` of every AWS CLI command written out in them.
- Reports wrong JMESPath, field names the command does not return, names the AWS CLI drops when it collects all pages, comparisons that can never be true, and wrong functions or arguments.
- Names the file, line, column, the wrong name and the names that do exist.
- Counts the queries it cannot check, and lists them with `--skipped`.
- Text or JSON, with exit codes for CI.
- Library for Python with type information.
