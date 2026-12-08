# Agent instructions — Users Service

A serverless Users Service: a REST API over DynamoDB with Amazon Cognito sign-in. Terraform
defines the infrastructure; Python 3.13 runs the Lambda functions.

## Read these first

| Document | What it governs |
|---|---|
| **[docs/ONBOARDING.md](docs/ONBOARDING.md)** | **Terraform state and secret handling. Read before running any `terraform` command.** |
| [CLAUDE.md](CLAUDE.md) | Workstation, AWS account limits, and project conventions |
| [README.md](README.md) | Project overview and Terraform best practices |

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

## Commands

```bash
cd infrastructure && terraform init
cd infrastructure && terraform plan -out=tfplan
cd infrastructure && terraform apply tfplan

python3.13 -m pytest tests/unit
terraform fmt -recursive && terraform validate
```

## Layout

- `infrastructure/` — all Terraform, one file per logical component
- `src/users/`, `src/authorizer/` — Lambda source; your own code only
- `build/` — Lambda packages Terraform assembles (generated, gitignored)
- `tests/unit/` — pytest tests
- `specs/users-service/` — requirements, design, tasks
