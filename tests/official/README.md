# Files that are not ours

| File | From | Licence |
|---|---|---|
| `jmespath.json` | A part of the cases in `tests/compliance/*.json` in [jmespath.py](https://github.com/jmespath/jmespath.py), commit `2812594e69d43098ef60f81f4efc404c071b0418`, put into one file, comments left out | MIT, `LICENSE-jmespath.txt` |
| `aws-cli-examples.json` | Commands with `--query` cut out of the pages in `awscli/examples` of the [AWS CLI](https://github.com/aws/aws-cli), release 2.44.8, commit `cf1fccf34db466600aa114103c6e3b94acb12e23`. `page` and `line` say where each one stands, `shell` which shell it is written for | Apache 2.0, `LICENSE-aws-cli.txt`. Copyright Amazon.com, Inc. or its affiliates |

They are used by the tests only and are not in the installed package. The descriptions of the AWS services are read
from the installed [botocore](https://github.com/boto/botocore) (Apache 2.0) and are not copied.
