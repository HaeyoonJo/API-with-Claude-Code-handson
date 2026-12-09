# API-with-Claude-Code-handson

## Spec-driven development using Claude Code

> **New to this project? Read [docs/ONBOARDING.md](docs/ONBOARDING.md) first.** It covers how
> Terraform state and secrets are handled, what is deliberately kept out of git, and how to migrate
> from local state to a shared backend when more than one person works on the stack.
>
> For *how the work is done* — the standard task process and how to drive Claude Code through it —
> see [docs/WORKING-WITH-CLAUDE-CODE-en.md](docs/WORKING-WITH-CLAUDE-CODE-en.md), or
> [the Korean version](docs/WORKING-WITH-CLAUDE-CODE-ko.md).

### Converstation

  If you want the raw, complete record instead, this session is already on disk
  as JSONL:

  /home/participant/.claude/projects/-workshop/2293d2d8-3d37-4afc-be93-57fa0c673
  184.jsonl

### A note on the committed transcripts

`claude_sessions_backup/` holds the raw transcripts of the Claude Code sessions that built this
project. They are committed deliberately, as the record of how the work was done.

They contain **no credentials**: no access keys, no session tokens, no JWTs, no passwords, and no
Terraform state. The transcripts discuss the Cognito test user's password but never print it. A
scan of the working tree and of every diff in the repository's history confirms this.

Any identifiers that appear in them — the account ID, the Cognito user pool and app client IDs, the
API Gateway endpoint URL — are example data from a disposable practice account. Every resource in
it is removed with `terraform destroy` at the end of the session, after which these values
reference nothing and grant access to nothing. They are left unredacted so the transcripts remain
a complete record of the session.

Do not carry this habit into a project whose resources outlive the session. Identifiers like these
are not secrets, but while the infrastructure behind them is alive they tell an attacker exactly
where to aim — and git history keeps them long after you would like to have taken them back.

---

# The Users Service

A serverless REST API over user records (`userid`, `name`, `email`, `createdAt`, `updatedAt`), with
Amazon Cognito sign-in. Terraform defines the infrastructure and Python 3.13 Lambda functions run
the code.

## Architecture

The architecture diagram is a generated Archify artifact: a standalone, interactive HTML page with
light and dark themes, where each component carries an explanation of what it does and why.

**→ [Open the architecture diagram](.archify/architecture-users-service-20261208-182803/users-service.html)**

It is committed under `.archify/`, but GitHub cannot render an HTML file in the web view, so open it
from a local clone in a browser. The Mermaid preview below is a simplified stand-in for readers on
GitHub; the HTML artifact is the real diagram.

<details>
<summary>Inline preview (simplified)</summary>

```mermaid
flowchart LR
    client["API Consumer<br/>HTTPS client"]

    subgraph region["AWS Region — resolved from AWS_REGION, never hardcoded"]
        cognito["Cognito User Pool<br/>workshop-users-pool"]
        apigw["API Gateway REST v1<br/>regional, prod stage"]
        authorizer["Authorizer Lambda<br/>TOKEN, result TTL 0"]
        users["Users Lambda<br/>python3.13, arm64"]
        table[("DynamoDB workshop-users<br/>pk: userid")]
        gsi[("email-index GSI<br/>hash: email, projection ALL")]
        logs["CloudWatch Logs<br/>30-day retention"]
        xray["X-Ray<br/>active tracing"]
    end

    client -- "sign in, get access token" --> cognito
    client == "HTTPS + Bearer token" ==> apigw
    apigw -- "TOKEN authorizer" --> authorizer
    authorizer -- "fetch JWKS, verify RS256" --> cognito
    apigw == "aws_proxy invoke" ==> users
    users == "get / put / delete / scan" ==> table
    users -- "Query by email" --> gsi
    table -. "projects every item" .-> gsi
    apigw -. "access logs" .-> logs
    users -. "JSON request logs" .-> logs
    authorizer -. "rejection reasons" .-> logs
    apigw -. "stage traces" .-> xray
    users -. "traces" .-> xray
```

</details>

The thick arrows are the primary path: a consumer holding a Cognito access token calls API Gateway,
which runs the TOKEN authorizer on every request before proxying to the Users Lambda, which reads
and writes the table. Dashed arrows are observability, not request flow.

There is no VPC, subnet or security group — the stack is fully serverless, so nothing is
network-isolated — and no custom domain or ACM certificate, so callers use the `execute-api` URL.
Two things this diagram deliberately does not claim: there is no identified production consumer
(only a Cognito test user exists), and `GET /users` and `GET /users/search` each return a single
page, because pagination is undefined.

## Diagrams

Seven generated Archify artifacts under `.archify/`, each a standalone interactive HTML page with
light and dark themes. Every component carries an explanation, and the code-backed ones cite the
file and line their claims come from.

| Diagram | What it answers |
|---|---|
| [Architecture](.archify/architecture-users-service-20261208-182803/users-service.html) | The nine components and the primary request path |
| [Sequence — `GET /users/search`](.archify/sequence-search-request-20261208-191304/search-request.html) | One authorized request, sign-in through to the CORS header |
| [ERD — `workshop-users`](.archify/erd-users-table-20261208-191547/users-table.html) | Item shape, and why `email` is a key but not a constraint |
| [Workflow — deploy](.archify/workflow-deploy-20261208-191741/deploy.html) | `plan` → review → `apply`, and why the two functions package differently |
| [Tree — spec traceability](.archify/tree-spec-traceability-20261208-191910/spec-traceability.html) | Which requirement is backed by which code and which tests — and where that chain stops |
| [Architecture — agent instructions](.archify/architecture-agent-instructions-20261208-192123/agent-instructions.html) | How `CLAUDE.md`, `AGENTS.md` and `.claude/` govern Claude and Codex, and where they disagree |
| [Timeline — project history](.archify/timeline-project-history-20261208-192306/project-history.html) | How the spec-driven loop actually played out across 23 commits |

There is also a [Code Analysis workbench](.archify/code-analysis/analysis/repo.analysis.html) for
coupling and complexity. It reports zero findings, but it analyzed only the two handler modules —
tests and generated code are excluded by role — so read that as "nothing to measure" rather than
"nothing to improve".

**Two caveats on all of the above.** They are HTML, and GitHub does not render HTML in its web
view, so open them from a local clone. And Archify's `browser-check` gate did not run on any of
them: `validate`, `deliver` and `check` passed everywhere, but the gate was `skipped` on six,
because this workstation has no browser, and `fail`ed on the spec-traceability tree for an unrelated
reason — a stale receipt left beside a regenerated artifact. Either way, none has been visually
reviewed or verified at a real viewport. Installing Chrome or Chromium and re-running `finalize`
would close both gaps and allow SVG exports that render inline here.

## Layout

| Path | Contents |
|---|---|
| `infrastructure/` | All Terraform, one file per logical component. Run `terraform` here |
| `src/users/` | CRUD and search Lambda (`handler.py`). Standard library and boto3 only, so no `requirements.txt` |
| `src/authorizer/` | Cognito TOKEN authorizer Lambda |
| `build/` | Lambda packages Terraform assembles. Generated, gitignored |
| `tests/unit/` | pytest tests, with moto mocking DynamoDB |
| `specs/` | Requirements, design and task specs — one directory per feature (`users-service/`, `customer-search/`) |
| `.archify/` | Generated diagrams (standalone HTML), the candidate JSON each was built from, and validation receipts. Committed |
| `.claude/` | Claude Code settings and project skills: the `Stop` hook that keeps this README current, and the `test` skill |
| `claude_sessions_backup/` | Transcripts of the sessions that built the project. Committed on purpose — see the note above on what they do and do not contain |
| `docs/ONBOARDING.md` | State, backends and secrets. The authoritative source for all three |
| `docs/WORKING-WITH-CLAUDE-CODE-en.md` | How to use Claude Code here, and the standard task process |
| `docs/WORKING-WITH-CLAUDE-CODE-ko.md` | The same document in Korean |
| `CLAUDE.md` | Workstation, AWS account limits, and project conventions — the full list |
| `AGENTS.md` | The same rules, condensed, for agents that do not read `CLAUDE.md` |

## Endpoints

Every method except OPTIONS requires a Cognito **access** token in `Authorization: Bearer <token>`.
A missing or invalid token is a 401. Every response carries `Access-Control-Allow-Origin: *`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/users` | List records (one scan page; pagination is out of MVP scope) |
| POST | `/users` | Create a record. The `userid` is a server-generated uuid4, never taken from the client |
| GET | `/users/search?email=<value>` | Find records by exact email. A missing `email` is a 400; no match is a 200 with `[]` |
| GET | `/users/{userid}` | Read one record |
| PUT | `/users/{userid}` | Replace one record. Uses `put_item` and preserves the stored `createdAt`, because the execution role does not allow `dynamodb:UpdateItem` |
| DELETE | `/users/{userid}` | Delete one record |

API Gateway matches the literal `search` segment ahead of the `{userid}` path variable, so the two
GET routes under `/users/` do not collide.

## Data store

DynamoDB table `workshop-users`: partition key `userid` (S), `PAY_PER_REQUEST`, with one global
secondary index.

| Index | Partition key | Projection | Used by |
|---|---|---|---|
| `email-index` | `email` (S) | ALL | `GET /users/search`, as a Query rather than a table scan |

`email` is an index key, not a unique constraint, so a search can legitimately return more than one
record. Adding the index was an in-place table update that preserved the existing items.

## Running the tests

```bash
python3.13 -m pytest tests/unit/
```

moto 5 mocks the table including `email-index`, and the authorizer tests sign tokens with RSA keys
generated in-process, so no test reaches AWS or Cognito.

---

# Terraform project best practices

Reference notes for this project: what belongs in git, how to manage state, and how to handle
secrets.

## 1. What never goes into git

There is no value in committing generated or machine-local files, and some of them actively leak
credentials. Create a `.gitignore` **before** the first `git add`, because once a secret is
committed the only real fix is to rewrite history *and* rotate the secret.

```gitignore
# Terraform state — contains every attribute of every resource, including secrets
*.tfstate
*.tfstate.*
*.tfstate.backup

# Provider binaries and module cache — hundreds of MB, re-created by `terraform init`
.terraform/
# .terraform.lock.hcl — leave this COMMITTED in real projects; see the note below

# Saved plans — binary, ephemeral, and they embed variable values
tfplan
*.tfplan

# Variable files — these are where secrets usually end up
*.tfvars
*.tfvars.json
!example.tfvars       # a committed template with placeholder values is useful

# Crash logs and local overrides
crash.log
crash.*.log
override.tf
override.tf.json
*_override.tf
*_override.tf.json

# Lambda build output (source + vendored dependencies, assembled by Terraform)
build/

# Python
__pycache__/
*.py[cod]
.pytest_cache/
```

### Why each one matters

| Path | Reason to exclude |
|---|---|
| `terraform.tfstate` | A full plaintext record of the deployed infrastructure. Passwords, generated secrets, connection strings and tokens all land here regardless of whether the variable was marked `sensitive`. |
| `terraform.tfstate.backup` | The previous state, written automatically on every apply. Same secrets, same risk — it is not a safety net you need in git, because real state history comes from a versioned remote backend. |
| `tfplan` | A binary plan file. It embeds the resolved values of all input variables, so it leaks the same secrets as `tfvars`. It is also only valid against the exact state serial it was produced from, so it is worthless to anyone else. |
| `*.tfvars` | The usual home for passwords, API keys and account-specific values. Commit an `example.tfvars` with placeholders instead, and document each variable in `variables.tf`. |
| `.terraform/` | Downloaded provider plugins — frequently hundreds of megabytes, and platform-specific (the `linux_arm64` binaries here are useless to someone on a Mac). Always re-creatable with `terraform init`. |
| `build/` | Lambda deployment packages, assembled from `src/` plus pip dependencies. Generated output, architecture-specific, and large. |

### The one exception: `.terraform.lock.hcl`

The dependency lock file **should** be committed in most projects. It pins provider versions and
their checksums so every machine and CI run resolves identical providers. Ignore it only for
throwaway or workshop repos where reproducibility does not matter. If you do commit it, record
hashes for every platform your team uses:

```bash
terraform providers lock \
  -platform=linux_arm64 \
  -platform=linux_amd64 \
  -platform=darwin_arm64
```

## 2. Managing the backend

### Local state (the default) — fine for one person, bad for anything else

With no `backend` block, state is a file on your workstation. That means:

- **No locking.** Two concurrent applies corrupt the state.
- **No history.** A bad apply or a deleted file loses the mapping between your code and the real
  resources. Terraform then plans to create everything again, and you get name-collision errors
  on resources that already exist.
- **No sharing.** A teammate, or CI, sees an empty state and plans to create a duplicate stack.
- **Secrets on an unencrypted local disk.**

### Remote state in S3 — the standard for AWS

Terraform 1.10+ supports native S3 locking via `use_lockfile`, so a separate DynamoDB lock table
is no longer needed. This project runs Terraform 1.17, so use the lock file.

```hcl
# infrastructure/backend.tf
terraform {
  backend "s3" {
    bucket       = "workshop-tfstate-<account-id>"
    key          = "users-service/terraform.tfstate"
    encrypt      = true
    use_lockfile = true
  }
}
```

Notes specific to this workstation:

- **Do not set `region`** in the backend block. The S3 backend reads `AWS_REGION` from the
  environment, the same way the provider does.
- **Do not set `profile` or access keys.** The instance role supplies credentials.
- The bucket name must start with `workshop` — the account's policy only grants S3 actions on
  resources with that prefix.
- Enable **versioning** on the bucket (every state write becomes a recoverable version) and
  **default encryption**. Block all public access.
- The state bucket is bootstrap infrastructure: keep it in a separate, tiny Terraform
  configuration (or create it by hand), so you are never in the position of needing the state to
  manage the thing that stores the state.

### Key rules for backends

- **One state per deployable unit.** Separate `key` values (or separate buckets) per environment.
  A single state holding dev, staging and prod means a mistake in one can destroy another.
- **Never edit state by hand.** Use `terraform state mv`, `rm`, `import` and `terraform import`
  blocks.
- **Backend config cannot use variables or interpolation.** It is read before anything is
  evaluated. Use partial configuration plus `-backend-config=...` for the parts that differ per
  environment.
- **Migrating from local to remote:** add the `backend` block, then run `terraform init
  -migrate-state`. Terraform uploads the existing state and asks for confirmation. Verify with
  `terraform plan` — a correct migration shows **no changes**. Keep the local
  `terraform.tfstate` file until you have confirmed that, then delete it so there is no second
  source of truth.

## 3. Managing secrets

### The core principle

**Terraform state is a secret.** Anything Terraform reads or creates is stored in state in
plaintext. `sensitive = true` only redacts values from CLI output and plan diffs; it does not
encrypt them in state. So protecting secrets means protecting state: encrypted bucket, restricted
bucket policy, and never in git.

### Where to put secret values

In rough order of preference:

1. **Don't have the secret.** Let AWS generate it and never let the value reach Terraform. For a
   Cognito user, create them without a password and let the user set it through the sign-up or
   forgot-password flow.
2. **Reference it, don't define it.** Store the secret in SSM Parameter Store (`SecureString`) or
   Secrets Manager, created out of band, and have Terraform pass the *ARN* to the consumer. A
   Lambda function then reads the value at runtime. The secret never enters state, and rotating
   it does not require a Terraform run.
3. **Environment variables.** `TF_VAR_cognito_test_user_password=...` keeps the value out of any
   file. Combine with a secret manager CLI so it is never typed or stored:
   ```bash
   export TF_VAR_cognito_test_user_password="$(aws secretsmanager get-secret-value \
     --secret-id workshop/test-user --query SecretString --output text)"
   ```
4. **A gitignored `*.tfvars`** — acceptable for a local workshop, as long as the ignore rule
   exists first. This is what this project currently does.

Never: a default value in `variables.tf`, a literal in a `.tf` file, or a committed `tfvars`.

### Mark them sensitive anyway

```hcl
variable "cognito_test_user_password" {
  type      = string
  sensitive = true
}
```

This stops the value appearing in plan output, in `terraform output`, and in CI logs — which is a
real and common leak path, even though it does nothing for state.

### Never pass secrets as Lambda environment variables

Lambda environment variables are visible to anyone with `lambda:GetFunction`, and they show up in
the console. Pass a parameter name or secret ARN instead, and let the function fetch the value
with its execution role.

### If a secret is committed

1. Rotate it first. Assume it is compromised the moment it is pushed — removing it from history
   does not un-leak it.
2. Then clean history (`git filter-repo`, or BFG), and force-push.
3. If it was never pushed and never committed — only staged — `git rm --cached` is a complete
   fix. This is the cheap case; it is worth checking which case you are in before doing anything
   drastic.

## 4. Other practices worth keeping

- **Plan to a file, then apply that file.** `terraform plan -out=tfplan` followed by
  `terraform apply tfplan` guarantees you apply exactly what you reviewed. A bare
  `terraform apply` re-plans against whatever the state looks like at that moment. Treat the plan
  output as something to read, not scroll past: check the add/change/**destroy** counts.
- **A plan right after an apply should show no changes.** If it does not, something in the
  configuration is non-deterministic — commonly a redeployment trigger built from a whole
  resource object rather than from IDs and single attributes.
- **Pin versions.** Constrain `required_version` and every provider's `version`, so an unrelated
  upgrade does not change a plan.
- **One file per logical component.** `api_gateway.tf`, `lambda.tf`, `dynamodb.tf`, `cognito.tf`,
  with `variables.tf`, `outputs.tf` and `providers.tf` alongside. Easier to review than a single
  `main.tf`.
- **Tag everything by default.** The provider's `default_tags` applies tags on the create call
  itself, which matters when an account policy requires them.
- **Format and validate before committing.** `terraform fmt -recursive` and
  `terraform validate`. Add `tflint` or `checkov` if you want policy checks.
- **Keep generated artifacts out of the source tree.** `src/` holds only your own code;
  third-party packages go into `build/` at package time.

## 5. How this repo is set up

- `.gitignore` covers `infrastructure/.terraform/`, `*.tfstate*`, `tfplan`, `*.tfvars`, `build/`
  and `__pycache__/`. `infrastructure/.terraform.lock.hcl` is deliberately **not** ignored.
- `infrastructure/terraform.tfvars` holds the Cognito test user's email and password. It stays
  local and is never committed. To recreate it on a fresh clone, write those two variables by
  hand, or export them as `TF_VAR_cognito_test_user_email` / `TF_VAR_cognito_test_user_password`.
- State is local (`infrastructure/terraform.tfstate`) and is not committed, which is acceptable
  for a single-operator workshop stack that gets `terraform destroy`ed at the end. For anything
  longer-lived, move it to the S3 backend described in section 2.
- `claude_sessions_backup/` is committed and holds no credentials. The account, Cognito and API
  Gateway identifiers in it are example data from a disposable practice account that is destroyed
  at the end of the session — see
  [the note on the committed transcripts](#a-note-on-the-committed-transcripts). Session
  transcripts capture whatever output scrolled past, so in a project with longer-lived
  infrastructure, gitignore them or scrub them before committing.

## 6. Git hygiene for an infrastructure repo

The failure mode worth internalising: **add the `.gitignore` before the first `git add`.** A
`git add -A` in a directory where you have already run `terraform init` and `terraform apply`
stages the state file, the plan, the tfvars and several hundred megabytes of provider binaries,
and a later `git commit` captures all of it.

Two defences:

- **Check what you are about to commit, not just that it committed.** `git status --short` before
  staging, and `git diff --cached --stat | tail -1` after, to see the file count and size. A
  README change that stages 321 files is a signal.
- **Know how far the mistake travelled.** `git branch -r --contains <sha>` returning nothing
  means the commit is local only, and `git reset --mixed <good-sha>` is a complete fix — the
  commit is dropped from history while every file stays on disk. Only once a commit is pushed do
  you need history rewriting and credential rotation.

A related trap: a push of that commit would have failed anyway. GitHub rejects individual files
over 100 MB, and the bundled `terraform-provider-aws` binary is several hundred megabytes. An
unexplained push rejection on an infrastructure repo usually means `.terraform/` got committed.

### Recovering source files that "disappeared"

If files vanish from the working tree, they are almost always still in git — you are just on a
branch or commit that predates them. Diagnose before touching anything:

```bash
git branch -vv                        # where am I, and am I ahead/behind?
git log --oneline --graph --all -15    # which branch actually has the work?
git reflog -10                         # what did I do recently?
git log --all --oneline -- infrastructure/   # which commits touched these files?
```

`git branch -vv` printing `[origin/main: ahead 1, behind 2]` is the whole story in one line:
local work that is not pushed, plus upstream work that is not pulled. That is what "divergent
branches" means.

### Resolving "Need to specify how to reconcile divergent branches"

`git pull` refuses to guess between merging and rebasing. Rather than picking one blind, remove
the divergence first by dealing with the local commits, then fast-forward:

```bash
git reset --mixed <last-good-sha>   # if the local commit was a mistake; files stay on disk
git pull --ff-only origin main      # no merge commit, no rebase, no surprises
```

If the local commits are wanted, rebase them onto the remote instead — this keeps a linear
history and is the right default for a branch only you are working on:

```bash
git pull --rebase origin main
```

Set a once-and-for-all preference so the prompt stops appearing:

```bash
git config --global pull.rebase true   # or: pull.ff only
```

Note that a fast-forward will refuse to run if a file you have modified locally also changed
upstream. Stash it, commit it, or copy it aside, fast-forward, then re-apply — do not reach for
`git checkout -f`, which discards the local version outright.

