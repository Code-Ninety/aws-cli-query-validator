# Review, 27 Dec 2026

A cold reading of the spec and the code by someone who had not built it. Every fault was reproduced before the code was changed: with a test that failed, or for 5, 7 and 10 with a run that crashed or was timed; the tests that now hold it are named.

## Faults found, all repaired

| # | Fault | Shown by | Repair |
|---|---|---|---|
| 1 | **False alarm in YAML and templates.** `${{ x }}`, `{{ x }}`, `${Name}` (CloudFormation), `<< x >>` (CircleCI) are filled in before the shell runs, but between single quotes they were read as written: "a number never equals text", "$ has no meaning here". `<< x >>` also began a here-document, so the rest of the file was not read and nothing said so | `test_text_from_a_template_is_not_judged`, `test_what_a_template_fills_in_is_not_known` | They count as a variable (SPEC.md, Templates) |
| 2 | **Commands passed over in silence.** `$((aws ...) \| jq)` was taken for arithmetic; in Markdown `--region <region> --query ...` lost `--query` to a redirection; `(( x << 2 ))` began a here-document. In Karpenter's public repository 12 of 203 queries were not seen | `test_a_command_in_brackets_behind_a_dollar`, `test_places_that_the_shell_fills_in`, `test_words` | All 203 are read now |
| 3 | **False alarm with options from a variable.** `$OPTS`, `"${ARGS[@]}"` or `--output $FORMAT` may hold `--no-paginate`, yet `KeyCount` was called left out | `test_options_from_a_variable_may_change_the_pages` | The names of both answers are right |
| 4 | **False alarm on a variable inside a JSON literal**: `["a", $X]` in backticks was "not valid JSON" | `test_open_holes`, `test_scripts` | Not checked, `variable` |
| 5 | **Crash:** functions nested 249 deep, which the limit allows, ended in `RecursionError` | `test_follows_the_deepest_query_that_is_read` | One call less for each level |
| 6 | **Crash** when a caller of the library stands deep in Python's stack | `test_a_caller_deep_in_the_stack_gets_an_answer` | Finding `too-complex` |
| 7 | **Hang:** a YAML line of blanks took 3 s for 50,000 characters and grew with the square | `test_long_texts_are_read_in_time` | 0.01 s for 200,000 |
| 8 | **Crash** on a folder that may be listed but not entered, and on a name too long for a file | `test_a_file_that_may_not_be_looked_at_is_named`, `test_a_name_too_long_for_a_file_is_no_crash` | Named on standard error, exit code 2 |
| 9 | **Crash** when the output cannot show a letter (`PYTHONIOENCODING=ascii`, old Windows code pages) | `test_prints_names_that_the_terminal_cannot_show` | Written as `\u65e5` |
| 10 | **Slow on purpose-made input:** thousands of different wrong names in one query, 7 s for 200,000 characters | `test_only_the_first_mistakes_of_a_query_have_sorted_names` | 0.4 s; after 50 mistakes the names are not sorted |

Also: the mutation check could not pass (257 changes unnoticed). New exact tests found most of them; code that no test could miss was taken out (counting brackets before parsing, `quoted` of a word, several ends of searches). 35 changes are left that cannot matter; `scripts/harmless_changes.json` names each with its reason, and the check fails when one is added or no longer needed. One assertion in `test_query.py` was always true and is gone.

## Looked for and not found

- Code, commands or links from the input that are run or opened: none. No `eval`, no `subprocess`, no connection; a service name is looked up in botocore's list before a file is opened.
- Environment, `~/.aws`, account data: not read. Messages hold only names from the script, printable and cut.
- False alarms of any kind on 400,000 random queries and data against jmespath.py. The 123 differences are all right findings: `join` and `sum` give `""` or 0 for the list that is always empty, and a missing name equals `null`.
- False alarms in real scripts: 521 queries in AWS's documentation examples, the EKS workshop, Karpenter and swoodford/aws (public repositories, read on 27 Dec 2026): 0 findings.

## Left as it is

- Quotations (`> `) and blocks named `text` in Markdown, YAML lists in brackets, `aws` inside a quoted text and in here-documents are not read and not counted. SPEC.md says so.
- 2,000,000 characters made only of short, wrong, different queries take about 18 s. The time grows evenly.
- Not run here: Linux, Windows, Python 3.11, 3.12, 3.14 and 3.15, CodeQL, gitleaks, actionlint, zizmor. CI runs them at the first push.
- README.md holds only the name; the first page is the next step.

## Numbers

| What | Result | Command |
|---|---|---|
| Tests | 727 pass | `python -m pytest` |
| Official JMESPath cases | 908 of 908 (302 of them held back until this review) | in the tests |
| Commands on the AWS CLI's pages | 111 (45 held back); 2 wrong, both on `directconnect/describe-loa.rst` | in the tests |
| Held-back field paths on real operations | 2,000 of 2,000 | kept outside the project |
| Coverage of lines and branches | 99%; open: a service without pages, an answer that is no object | `python scripts/check.py tests` |
| Lint, strict types, audit | clean | `python scripts/check.py lint types audit` |
| Changes of the core that broke a test | 2,142 of 2,177, the other 35 explained | `python scripts/check.py mutation` (run here module by module) |
| Package | wheel 32,442 bytes, 2 dependencies | `python scripts/check.py package` |
| 5,000 queries in one script | 0.5 s | `aws-cli-query-validator long.sh` |

**As a new user:** the wheel installed into an empty environment brought botocore, jmespath and three packages of botocore. A script with three commands gave the wrong name with its line, column and the right name first, `KeyCount` with its advice, one query named as not checked, exit code 1, in 0.2 s of work. The same with botocore 1.40.0, the oldest that is allowed.
