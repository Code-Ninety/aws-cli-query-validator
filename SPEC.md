# aws-cli-query-validator: what it does

**For** people who keep AWS CLI commands in shell scripts, CI files and Markdown pages. `--query` takes a JMESPath expression. A wrong field name in it gives an empty answer and no error, so the script goes on with nothing in its hand. This tool reads the scripts and names file, line, column, the wrong name and the names that do exist. It runs nothing, calls nobody and needs no AWS account.

**The rule for a finding:** this part of the query gives nothing or an error, *whatever AWS answers*. Everything uncertain is silent. After a mistake nothing more is claimed about what hangs on it, so one mistake is one finding.

## Ways in
```
aws-cli-query-validator [--skipped] [--json] FILE_OR_FOLDER...     - is standard input, read as a shell script
check_query(service, operation, query, *, collected=True) -> list[Finding]
check_script(text, kind="shell" | "markdown" | "yaml") -> Report(checked, findings, skipped)
```
`Finding(line, column, code, message, names)`, `Skipped(line, column, code, message)`; lines and columns start at 1. `check_query` raises `LookupError` for a command that is not described.

Output, one finding (at most eight names, the closest first):
```
deploy.sh:4:39: "InstanceID" is not in Reservations[].Instances[] [unknown-field]
    there is: InstanceId, InstanceType, ... and 53 more
```
The count goes to standard error: `queries checked: 8, mistakes: 6, not checked: 2 (see them with --skipped)`. `--json` prints `{"botocore", "files": [{"path", "checked", "findings", "skipped"}]}` and no count. Exit codes: 0 nothing found, 1 something found, 2 a file could not be read (the others are still checked) or wrong arguments.

**Files:** `.md .markdown` as Markdown, `.yml .yaml` as YAML, everything else as shell. In a folder: `.sh .bash .zsh .ksh`, Markdown, YAML, and files without an ending whose first line starts a shell. Not `.git`, `node_modules`, `.venv`, `venv`, and no links. In order of their names.

## Findings
| Code | When | Message |
|---|---|---|
| `syntax` | jmespath.py, the parser of the AWS CLI, refuses it | `a comparison is written ==`, `the query ends too early`, ... |
| `unknown-field` | the name is not in the answer at this place | `"X" is not in Vpcs[]` or `in the answer`; as a side of a comparison or an argument also `; a text is written 'X'`; for true, false, null `` ; the value is written `true`, in backticks `` |
| `left-out-by-paging` | AWS returns it, but the AWS CLI drops it when it collects all pages (`KeyCount` of `s3api list-objects-v2`) | `"X" is left out when the AWS CLI collects all pages; --no-paginate keeps it` |
| `not-an-object` | a name or `*` after a list or plain value | `"X" gives nothing here: it stands after a list; write [].X` (the advice only if the items have it) |
| `not-a-list` | `[]`, `[*]`, `[?...]`, `[0]`, `[:]` after something else | `[] gives nothing here: it stands after an object` |
| `filter-after-filter` | `Instances[?a].Tags[?Key=='Name']`: JMESPath asks the second filter of whole lists, so nothing is left | `this filter is asked of whole lists, because it follows another filter; write [] after the first one: [?...][]` |
| `wrong-comparison` | the two sides can never be equal, or have no order | `true or false never equals text`, `a list has no order`, `a number and text have no order` |
| `unknown-function`, `wrong-arguments` | no such function; wrong number or kind of arguments; slice step 0 | `length() takes 1 argument, not 2`, `argument 2 of join() cannot be a list of numbers` |
| `run-by-shell` | backticks inside double quotes right after `==`, `<`, `>`...: the shell runs them | `the shell runs what stands in backticks inside double quotes; put the query in single quotes` |
| `too-complex` | longer than 10,000 characters or nested deeper than 250 | `nested deeper than 250 levels` |

The exact words are in the tests. Kinds are called text, a number, true or false, null, a time, a list, an object.

**Kinds of values.** String, character and blob are text; all number types a number; a timestamp is `time`, which the CLI prints as text or number: it equals and compares with both. `null` is possible everywhere, so `== null` in backticks is always right. Text compared with `<` works in the AWS CLI and is right.

## What a command returns
From botocore's service descriptions, without `ResponseMetadata`. The AWS CLI (2.44.8 was read) differs from them here:
- Names: `s3api` is s3, `deploy` codedeploy, `configservice` config, `eventsv2` eventbridgev2, `amplifygen3-api` amplifygen3, `agent-toolkit` agenttoolkit; the botocore names are no commands (`aws s3 ls` is not described). `rds add-option-to-option-group` and `remove-option-from-option-group` are ModifyOptionGroup; `signin create-oauth2-token-with-token-exchange` is CreateOAuth2TokenWithTokenExchange.
- Answered in its own way, so not described: `emr describe-cluster`, `emr add-instance-groups`, `ecs execute-command`, `logs start-live-tail`, `ssm start-session`, `sso logout`, `agent-toolkit get-skill-file`, `datapipeline get-pipeline-definition`.
- Unknown inside: IAM policy documents (shape `policyDocumentType`), `TemplateBody` of `cloudformation get-template`, `jsonvalue` members, document types.
- A streamed body or event stream goes to a file and is not in the answer. An answer with an `Expires` header also has `ExpiresString`.
- **Pages.** A paged operation gives only the paths in `result_key` and `non_aggregate_keys` of `paginators-1`, plus `NextToken` (unknown inside). If a path and a part of it are both listed, the whole is kept. Not so with `--no-paginate`, `--output yaml-stream`, `--cli-input-json`, `--cli-input-yaml`, or an option that is one of the operation's own `input_token` or `limit_key` names (except `max-items` and `start-token`). If a variable may bring more options (`$OPTS`, `"${ARGS[@]}"`, `--output $FORMAT`), the names of both answers are right.

## Reading scripts
A command is the AWS CLI when one of its words is `aws` or ends in `/aws`; so `sudo aws`, `if ! aws`, `X=1 aws` and `$ aws` work. Only the option `--query` counts, not `--query-string`; the last one wins. A variable or command inside a `'...'` or backtick literal of the query is fine: the rest is checked, and what stands between backticks is unknown. `$((aws ...) | jq)` holds commands, not arithmetic.

**Templates.** What is filled in before the shell reads the text counts as a variable, also between single quotes: `{{ x }}` and `${{ x }}` everywhere; in YAML also `<< x >>`, `$[[ x ]]`, `${Name}` and `$(Name)`; in Markdown a placeholder such as `<instance-id>`.

**Not checked, but counted, with `--skipped` listed:** `variable` (a part outside literals is filled in by the shell), `not-described`, `unclear-command` (service or operation not written out, an option before them that is not global, nothing after `--query`), `not-closed` (quote or bracket), `yaml-quotes` (a YAML text in quotes with escapes), `skeleton` (`--generate-cli-skeleton`).

Markdown: fenced blocks named sh, bash, zsh, shell, console, shell-session, terminal, and unnamed ones with a line that begins with `aws` or `$ aws`. If a line begins with `$ `, only such lines and their continuations. YAML: block texts, plain texts and quoted texts without escapes, wherever they stand; `>` joins lines.

## Hostile input
Scripts are text, never run; names from them are printed with control characters as `\x1b` and cut at 80 characters (messages 300); letters the output cannot show are written `\u65e5`. After 50 mistakes in one query the names that do exist are no longer sorted. At most 8,000,000 bytes and 2,000,000 characters a file; commands inside commands 20 deep. Time grows evenly with length. A service name is looked up in botocore's list before a file is opened. Only the installed botocore package is read: not `~/.aws`, not `AWS_DATA_PATH` or any other variable, no connection.

## What it does not do
Commands put together from variables. Here-documents. `aws` inside a quoted text (`bash -c "aws ..."`). Commands of cmd and PowerShell that go on with `^` or a backtick. Makefiles and Dockerfiles as such. YAML lists and mappings in brackets (`command: [aws, ...]`). Code blocks inside a Markdown quotation (`> `) or in a block of another name, such as `text`. Python, Terraform. Whether a field is filled, or a value such as `runing` exists. Services newer than the installed botocore: update botocore. `yaml-stream` set in a profile instead of the command. Braces that bash multiplies in a query without quotes.

## Two dependencies
botocore holds AWS's description of every answer; copying it would be 17 MB that go stale. jmespath is the very parser the AWS CLI uses, so there can be no second opinion on grammar. Python 3.11 and newer.
