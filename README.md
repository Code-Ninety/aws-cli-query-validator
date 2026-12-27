# AWS CLI query validator

[![Tests](https://github.com/Code-Ninety/aws-cli-query-validator/actions/workflows/ci.yml/badge.svg)](https://github.com/Code-Ninety/aws-cli-query-validator/actions/workflows/ci.yml) [![Security](https://github.com/Code-Ninety/aws-cli-query-validator/actions/workflows/security.yml/badge.svg)](https://github.com/Code-Ninety/aws-cli-query-validator/actions/workflows/security.yml)

This tool checks every AWS CLI query in your scripts and names the fields that do not exist in what the command returns.

It is for people who keep `aws ... --query` commands in shell scripts, CI files or Markdown runbooks. A wrong field name there gives an empty answer and no error, so the script carries on with nothing. The tool reads your files, runs nothing in them, and needs no AWS account and no connection.

## Try it

You need Python 3.11 or newer.

```bash
pip install aws-cli-query-validator
aws-cli-query-validator .
```

The dot stands for the folder you are in. You can also name single files, or `-` for standard input.

## An example

`stop-web.sh` should stop some servers and then look up a few things:

```bash
#!/bin/sh
ids=$(aws ec2 describe-instances \
  --filters Name=tag:Role,Values=web \
  --query 'Reservations[].Instances[].InstanceID' --output text)

for id in $ids; do
  aws ec2 stop-instances --instance-ids "$id"
done

aws rds describe-db-instances --query 'DBInstances[?Engine=="postgres"].DBInstanceArn'
aws s3api list-objects-v2 --bucket backups --query KeyCount
aws ec2 describe-volumes --query "Volumes[].$FIELD"
```

```bash
aws-cli-query-validator stop-web.sh
```

```text
stop-web.sh:4:39: "InstanceID" is not in Reservations[].Instances[] [unknown-field]
    there is: InstanceId, InstanceType, InstanceLifecycle, SpotInstanceRequestId, IamInstanceProfile, ImageId, MaintenanceOptions, SubnetId and 53 more
stop-web.sh:10:61: "postgres" is not in DBInstances[]; a text is written 'postgres' [unknown-field]
    there is: ProcessorFeatures, PercentProgress, VpcSecurityGroups, AssociatedRoles, StorageType, AllocatedStorage, DBSecurityGroups, DBParameterGroups and 88 more
stop-web.sh:11:52: "KeyCount" is left out when the AWS CLI collects all pages; --no-paginate keeps it [left-out-by-paging]
    there is: Contents, NextToken, CommonPrefixes, RequestCharged, Prefix
queries checked: 3, mistakes: 3, not checked: 1 (see them with --skipped)
```

1. The field is called `InstanceId`. As written, the list is empty, the loop never runs and no server is stopped.
2. In JMESPath, the language of `--query`, double quotes mean a field name. A text needs single quotes.
3. AWS returns `KeyCount`, but the AWS CLI drops it when it joins the pages of a long answer.

The last query is built from a variable, so it is counted as not checked.

## What it finds

- Field names the command does not return, at any depth
- Expressions that are not correct JMESPath
- Fields the AWS CLI drops when it collects all pages
- Comparisons that can never be true, such as a number with a text
- `[]`, `[0]` or a filter on something that is not a list
- Functions that do not exist, or that get the wrong arguments
- Backticks inside double quotes, which the shell would run as a command

It reports something only when that part of the query fails whatever AWS answers. If it can't be sure, it stays silent.

## What it does not do

- Queries built from variables are not checked, only counted. A variable inside a quoted text, as in `[?InstanceId=='$ID']`, is fine, and the rest of the query is checked.
- Commands AWS does not describe, such as `aws s3 ls`, are not checked. `aws s3api` is.
- New services are known only when your installed botocore knows them. Update it with `pip install -U botocore`.
- Values are not checked. `State.Name=='runing'` passes.
- Other places are not read: here-documents, commands inside a quoted text (`bash -c "aws ..."`), Makefiles, Dockerfiles, Python and Terraform.

`--skipped` lists the queries it found but could not check, with the reason.

For other jobs, use:

- [ShellCheck](https://www.shellcheck.net) for mistakes in the shell script itself
- [`jp`](https://github.com/jmespath/jp) to run an expression on an answer you have saved
- `aws --cli-auto-prompt` for suggestions while you type a command

## Use it in CI

```bash
aws-cli-query-validator scripts/ README.md .github/workflows/
```

The exit code is 0 when nothing was found, 1 when there is a mistake, and 2 when a file could not be read. `--json` prints the result as JSON.

In a folder it reads `.sh`, `.bash`, `.zsh`, `.ksh`, Markdown, YAML, and files without an ending that start with a shell line. In Markdown it reads the shell code blocks.

## How it was tested

```bash
git clone https://github.com/Code-Ninety/aws-cli-query-validator.git
cd aws-cli-query-validator
python3 -m venv .venv   # python3 has to be 3.11 or newer
.venv/bin/pip install --require-hashes -r requirements-dev.txt
.venv/bin/pip install --no-deps --no-build-isolation -e .
.venv/bin/python tests/score.py
```

```text
JMESPath cases, query accepted or refused as published       908 of 908
JMESPath cases, published result of the expected kind        752 of 752
AWS's own queries in botocore, no false alarm              8,384 of 8,384
The plain ones with one letter added, mistake found        8,274 of 8,274
AWS CLI example pages: 111 commands, 79 queries checked, 4 not checked, 2 mistakes
  directconnect/describe-loa.rst: "loa" is not in the answer
  directconnect/describe-loa.rst: "loa" is not in the answer
  28 of the commands only have an option such as --query-string
botocore 1.45.8, jmespath 1.1.0
```

- The 908 cases are the official ones from [jmespath.py](https://github.com/jmespath/jmespath.py). The tool uses that same parser, so the first line shows that nothing was lost around it. The second line compares the 752 published results with what the tool expects without running the query.
- AWS ships its own queries in botocore, to page through answers and to wait for a state. None of them may be called wrong.
- Both mistakes are on [one page of the AWS CLI's documentation](https://github.com/aws/aws-cli/blob/2.44.8/awscli/examples/directconnect/describe-loa.rst). It asks for `loa.loaContent`, but `loaContent` stands at the top of the answer.

Machines check every change, and [anyone can read the runs](https://github.com/Code-Ninety/aws-cli-query-validator/actions):

- More than 700 tests, on Linux and Windows with Python 3.11 to 3.15, on macOS with the oldest and the newest of them. They cover 99% of the lines and branches.
- 2,177 small faults, put into the core one at a time to test the tests. They noticed 2,142. The other 35 make no difference, and [each is named with its reason](https://github.com/Code-Ninety/aws-cli-query-validator/blob/main/scripts/harmless_changes.json).
- CodeQL, a search for secrets in the whole history, and an audit of the tools for known holes.

The numbers are those of version 0.1.0. `.venv/bin/python scripts/check.py` repeats the tests, the faults and the audit on your computer.

## How it works

It finds the `aws` commands in a file the way a shell would split them, without running anything. Then it follows each query through AWS's own description of the answer. That description comes with [botocore](https://github.com/boto/botocore), the library under the AWS CLI. botocore and jmespath are the two direct dependencies.

It also works as a Python library:

```python
from aws_cli_query_validator import check_query

for found in check_query("ec2", "describe-vpcs", "Vpcs[].VpcID"):
    print(found.message, "- try", found.names[0])
```

```text
"VpcID" is not in Vpcs[] - try VpcId
```

## Help and licence

If it calls a working query wrong, please open an [issue](https://github.com/Code-Ninety/aws-cli-query-validator/issues) with the command.

[Changelog](https://github.com/Code-Ninety/aws-cli-query-validator/blob/main/CHANGELOG.md) | [Contributing](https://github.com/Code-Ninety/aws-cli-query-validator/blob/main/CONTRIBUTING.md) | [Security](https://github.com/Code-Ninety/aws-cli-query-validator/blob/main/SECURITY.md) | [MIT licence](https://github.com/Code-Ninety/aws-cli-query-validator/blob/main/LICENSE)

Not connected with Amazon Web Services. Maintained by [Code Ninety, AWS consulting](https://codeninety.com/services/aws-partner-pakistan)
