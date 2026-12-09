# Agent instructions — Users Service

A serverless Users Service: a REST API over DynamoDB with Amazon Cognito sign-in. Terraform
defines the infrastructure; Python 3.13 runs the Lambda functions.

## Read these first

| Document | What it governs |
|---|---|
| **[docs/ONBOARDING.md](docs/ONBOARDING.md)** | **Terraform state and secret handling. Read before running any `terraform` command.** |
| [CLAUDE.md](CLAUDE.md) | Workstation, AWS account limits, and project conventions |
| [README.md](README.md) | Project overview and Terraform best practices |
| [docs/WORKING-WITH-CLAUDE-CODE-en.md](docs/WORKING-WITH-CLAUDE-CODE-en.md) | The standard task process: spec → branch → implement → test → plan/apply → review → PR ([Korean](docs/WORKING-WITH-CLAUDE-CODE-ko.md)) |

`docs/ONBOARDING.md` is the authoritative source for anything about state, backends, or secrets.
Prefer it over inferring conventions from the code. Section 11 of that page lists the rules that
apply specifically to agents.

## Non-negotiables

- **Never commit** `*.tfstate*`, `tfplan`, `*.tfvars`, `build/`, or `infrastructure/.terraform/`.
  Check with `git check-ignore -v <path>`; read `git status --short` rather than running
  `git add -A` blind.
- **Never print, log, or write a secret value** — not into a file, a commit message, a PR body, or
  terminal output, and not into an exported transcript. Refer to secrets by variable name or ARN.
- **Never hardcode an AWS region.** The provider block has no `region` argument on purpose: it
  reads `AWS_REGION` from the environment. In Terraform code use `data.aws_region.current.region`.
- **Never create IAM roles, policies, or attachments.** The account forbids it. Look up the
  pre-created roles with `aws_iam_role` data sources; `CLAUDE.md` lists them.
- **Always `python3.13`**, never plain `python3`.
- **Always `terraform plan -out=tfplan` first**, summarise what it adds, changes, and destroys,
  then `terraform apply tfplan`. Ask before applying. Never run `terraform destroy` unprompted.
- **Do not add or change a `backend` block on your own initiative.** That moves the team's state;
  it is an operator decision, following section 8 of the onboarding page.
- **Never `terraform apply` from a branch missing the `.tf` files.** Terraform would read the
  state, find no configuration, and plan to destroy every resource in it. Run `git status` and
  `terraform validate` after switching branches.

## Conventions that cause failures if missed

`CLAUDE.md` is the full list; these are the ones that produce an `AccessDenied` or a broken deploy:

- **Every resource name starts with `workshop`** (Terraform variable `workshop_stack_base_name`).
  The account's policy only permits resources carrying that prefix — tables, queues, buckets,
  log groups, state buckets, everything.
- **Every resource is tagged** `Name`, `Environment = "Workshop"`, `Project = "Serverless with AI"`,
  and the tags must go out *with the create call* — `default_tags` on the provider is how this
  project does it. The account refuses creates without them.
- An `AccessDenied` on a create almost always means a missing prefix or tag. Fix the name or the
  tags; do not look for a way around the policy.
- **Lambda runtime is `python3.13` on `arm64`** — this workstation is Graviton, so locally
  installed packages are arm64 builds.
- **The users function never calls `update_item`.** Its role allows only `get_item`, `put_item`,
  `delete_item`, `scan`, and `query` on an index.
- **No `prevent_destroy` or deletion protection** anywhere: the whole stack is removed with
  `terraform destroy` at the end.

## Commands

Run `terraform` from `infrastructure/`, and `pytest` from the repo root.

```bash
cd infrastructure
terraform init
terraform fmt -recursive && terraform validate
terraform plan -out=tfplan      # summarise add/change/destroy, then ask
terraform apply tfplan
```

```bash
# Test dependencies (no venv, no dev requirements file; moto must be 5+ for mock_aws)
python3.13 -m pip install --user pytest 'moto>=5' boto3 'PyJWT[crypto]>=2.9,<3'
python3.13 -m pytest tests/unit      # 73 tests
```

After any change to the API's authorization or paths, a request can hit the previous deployment for
a few seconds and return `403`, or `404` from a route that no longer matches. If a check fails
immediately after a deploy, wait 30 seconds and retry before concluding anything.

## Layout

- `infrastructure/` — all Terraform, one file per logical component
- `src/users/`, `src/authorizer/` — Lambda source; your own code only
- `build/` — Lambda packages Terraform assembles (generated, gitignored)
- `tests/unit/` — pytest tests
- `specs/` — requirements, design, tasks, one directory per feature (`users-service/`,
  `customer-search/`)
