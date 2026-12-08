# Onboarding — Users Service

**Every DevOps engineer joining this project reads this page first, before running any
`terraform` command.** It explains how Terraform state and secrets are handled here, what is
deliberately kept off git, and exactly what changes when the team moves from local state to a
shared backend.

If you are an AI coding agent (Claude Code, Codex, or similar), this page is the authoritative
source for state and secret handling. Read it before proposing or running Terraform commands, and
see [Notes for AI agents](#11-notes-for-ai-agents-claude-code-codex) at the end.

---

## 1. TL;DR

- State lives **locally** on one workstation today: `infrastructure/terraform.tfstate`.
- `terraform.tfstate`, `terraform.tfstate.backup`, `tfplan` and `terraform.tfvars` are
  **gitignored and never committed**. They exist on disk only.
- That is fine for one operator. It breaks as soon as a second person or a CI job applies.
- Moving to a shared backend is a one-time, ~10-minute migration: add a `backend` block, run
  `terraform init -migrate-state`, confirm `terraform plan` shows **no changes**.
- Secrets never go in git in plaintext — not even in a private repo. See section 9.

---

## 2. Current setup: local state

With no `backend` block in `infrastructure/providers.tf`, Terraform uses the implicit `local`
backend and keeps everything in the working directory:

| File | What it is | Status |
|---|---|---|
| `infrastructure/terraform.tfstate` | The live mapping between the code and the real AWS resources. Contains every attribute of every resource in plaintext, including secrets. | Local only, gitignored |
| `infrastructure/terraform.tfstate.backup` | The previous state, rewritten automatically on every apply. A one-generation undo, nothing more. | Local only, gitignored |
| `infrastructure/tfplan` | A saved binary plan from `terraform plan -out=tfplan`. Embeds resolved variable values, so it leaks the same secrets as tfvars. Valid only against the exact state serial that produced it. | Local only, gitignored |
| `infrastructure/terraform.tfvars` | Input values for this stack, including the Cognito test user's password. | Local only, gitignored |
| `infrastructure/.terraform/` | Downloaded provider binaries. Hundreds of MB, platform-specific, re-created by `terraform init`. | Local only, gitignored |
| `infrastructure/.terraform.lock.hcl` | Provider version and checksum pins. | **Committed on purpose** |

The relevant `.gitignore` rules:

```gitignore
infrastructure/.terraform/
*.tfstate
*.tfstate.*
tfplan
*.tfvars
!*.tfvars.example
```

**Consequences you need to be aware of right now:**

- Whoever holds that workstation holds the only copy of the state. If the file is lost, Terraform
  no longer knows the 18 managed resources exist and will plan to create them again — which fails
  on name collisions, or silently duplicates resources. (`terraform state list` prints 25 entries;
  7 of those are data sources, which are re-read rather than created.)
- A second engineer cloning this repo gets **no state**. Their first `terraform plan` will propose
  creating the entire stack from scratch. Do not apply that plan. Read section 5 first.
- `terraform.tfstate.backup` is **not** a backup strategy. It survives exactly one apply and sits
  on the same disk as the file it is protecting.

---

## 3. Day-1 checklist for a new engineer

```bash
# 1. Clone and change into the repo
git clone https://github.com/HaeyoonJo/API-with-Claude-Code-handson.git
cd API-with-Claude-Code-handson

# 2. Region comes from the environment — never hardcoded in the Terraform
export AWS_REGION=<the stack's region>        # ask the current operator
aws sts get-caller-identity                    # confirm credentials resolve

# 3. Create your tfvars from the template (values are NOT in git — see section 9)
cp infrastructure/terraform.tfvars.example infrastructure/terraform.tfvars
$EDITOR infrastructure/terraform.tfvars

# 4. Initialise and inspect
cd infrastructure
terraform init
terraform plan -out=tfplan
```

Stop at step 4 and read the plan. **If it proposes creating resources that you know already
exist, you do not have the state.** That is the expected result on a fresh clone while the project
is still on local state, and it means the team needs section 5, not an apply.

Python tooling on this project, for reference: always `python3.13`, never plain `python3` (which is
the operating system's own, older interpreter). No virtual environment — install with `--user`.

There is no dev requirements file; install the test dependencies directly. `moto` must be version 5
or later, because the tests use `mock_aws` rather than the removed per-service decorators:

```bash
python3.13 -m pip install --user pytest 'moto>=5' boto3 'PyJWT[crypto]>=2.9,<3'
python3.13 -m pytest tests/unit      # run from the repo root; 73 tests
```

The authorizer's own runtime dependency is `src/authorizer/requirements.txt`
(`PyJWT[crypto]>=2.9,<3`), which Terraform installs into `build/authorizer` at package time. The
users function has no `requirements.txt`: it uses only the standard library and boto3, which the
Lambda runtime already provides.

---

## 4. Why local state does not survive a team

Three independent failure modes, none of which are about secrecy:

1. **No shared locking.** Two people applying at once, or a person and a CI job, interleave writes
   and corrupt the state. A real backend takes a lock for the duration of the apply and makes the
   second caller wait.
2. **State and code drift apart.** State changes when you *apply*, not when you edit. With local
   state there is no mechanism that propagates your apply to anyone else — their state is stale the
   moment you finish.
3. **State cannot be merged.** It is machine-generated JSON with serials, lineage, and dependency
   ordering. There is no sensible hand-merge of two diverged states; attempting it is how teams
   orphan live resources — the resource exists in AWS but Terraform no longer tracks it.

Committing the state file to git solves none of these. Git has no apply-time locking, and a
conflicted `terraform.tfstate` is unresolvable in practice. Do not do it.

---

## 5. Backend options

Terraform's commonly used backends, and when each one fits:

| Backend | Locking | Versioned history | Good fit when |
|---|---|---|---|
| `s3` | Yes (native lock file, TF 1.10+) | Yes (bucket versioning) | **You deploy to AWS. This is our choice.** |
| `gcs` | Yes | Yes (object versioning) | Deploying to GCP |
| `azurerm` | Yes (blob lease) | Yes (blob snapshots) | Deploying to Azure |
| `http` | Backend-dependent | Backend-dependent | **GitLab managed Terraform state** uses this; also any custom REST state service |
| `remote` / `cloud` block | Yes | Yes | HCP Terraform / Terraform Enterprise. Free tier covers small teams, zero infrastructure to run |
| `pg` | Yes (advisory locks) | No | You already operate PostgreSQL and want nothing new |
| `kubernetes` | Yes | No | State as a Secret in a cluster you already run |
| `consul` | Yes | No | Existing Consul installation |
| `local` on a network share | **Unreliable** | No | See section 7 — read the caveats before choosing this |

Consult the current Terraform backend documentation for the full list and every supported
argument; the set has changed across major versions (several backends were removed in 1.3).

Note that **a `backend` block cannot use variables, locals, or interpolation of any kind.** It is
read before Terraform evaluates anything else. For values that differ per environment, use
*partial configuration*: omit them from the block and pass them at init time with
`-backend-config=KEY=VALUE` or `-backend-config=<file>.hcl`.

---

## 6. Option A — S3 (recommended for this project)

We deploy to AWS, so the state backend needs no new infrastructure beyond one bucket. Terraform
1.10+ supports native S3 locking through a lock file, so the old DynamoDB lock table is no longer
required. This project runs Terraform 1.17.

### 6.1 Create the bucket (bootstrap, once)

The state bucket is bootstrap infrastructure: keep it out of this configuration, so you are never
in the position of needing the state in order to manage the thing that stores the state. Create it
by hand, or in a separate tiny Terraform project.

```bash
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
BUCKET="workshop-tfstate-${ACCOUNT_ID}"

aws s3api create-bucket \
  --bucket "$BUCKET" \
  --region "$AWS_REGION" \
  --create-bucket-configuration LocationConstraint="$AWS_REGION"

# Versioning: every state write becomes a recoverable version. This is what replaces
# the single-generation .backup file.
aws s3api put-bucket-versioning \
  --bucket "$BUCKET" --versioning-configuration Status=Enabled

# Encryption at rest
aws s3api put-bucket-encryption --bucket "$BUCKET" \
  --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'

# No public access, ever
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration \
  'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true'
```

Account-specific rules that apply here: the bucket name **must start with `workshop`**, and tags
must carry `Environment=Workshop`. An `AccessDenied` on any of the calls above almost always means
a missing prefix or tag — fix the name or the tags rather than looking for a way around the policy.

### 6.2 Add the backend block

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

Deliberate omissions, matching this project's conventions:

- **No `region`.** The S3 backend reads `AWS_REGION` from the environment, exactly like the
  provider. Hardcoding it breaks the "never hardcode a region" rule.
- **No `profile` and no access keys.** The instance role supplies credentials.
- **No `dynamodb_table`.** `use_lockfile = true` replaces it on Terraform 1.10+.

One `key` per deployable unit. Never put two environments in one state file — a mistake in one can
then destroy the other.

---

## 7. Option B — a shared network volume (macOS file share)

You asked specifically about this, so here is how it works and where it bites.

The mechanism is the `local` backend pointed at a path on a mounted share. Terraform is not aware
of the network at all; it just writes to what looks like a local file.

```bash
# macOS: mount the share (Finder: Go > Connect to Server, or from the shell)
mkdir -p /Volumes/infra
mount_smbfs //user@fileserver/infra /Volumes/infra
```

```hcl
# infrastructure/backend.tf
terraform {
  backend "local" {
    path = "/Volumes/infra/terraform/users-service/terraform.tfstate"
  }
}
```

Because the path differs per operating system — `/Volumes/...` on macOS, `/mnt/...` on Linux — use
partial configuration instead of hardcoding it, so each engineer supplies their own mount point:

```hcl
terraform { backend "local" {} }
```

```bash
terraform init -backend-config="path=/Volumes/infra/terraform/users-service/terraform.tfstate"
```

### Why this is the weakest option

Be clear-eyed about it before adopting it for a team:

- **Locking is unreliable.** The `local` backend takes an advisory file lock, but lock semantics
  over SMB and NFS are inconsistent and frequently silently ignored. You get the *appearance* of
  protection without the guarantee — which is more dangerous than having none, because people
  stop being careful.
- **No version history.** One `.backup` file, one generation deep, on the same share. A bad apply
  plus a bad backup and the state is gone. Time Machine on the file server is not a state history.
- **The mount is a dependency of every apply.** A sleeping laptop, a dropped VPN, or a Wi-Fi
  change mid-apply leaves a partially written state file.
- **No access control granularity.** Anyone who can read the share reads every secret in the
  state. There is no equivalent of a bucket policy or KMS key policy.
- **Everyone must mount it identically**, or the paths diverge and you end up with two states.

**Verdict:** acceptable for a single operator who wants their state off one laptop. Not
appropriate for concurrent use by a team. If the team is on AWS, S3 is less work to set up than
the file share and solves all five problems.

---

## 8. Migration runbook (applies to any backend)

This is the same procedure whichever backend you pick. Budget ten minutes and do it when nobody
else is applying.

```bash
cd infrastructure

# 1. Everyone stops. Confirm no apply is in flight, and that you hold the current state.
terraform plan -out=tfplan      # must show NO changes before you start

# 2. Take an off-machine copy of the state. This is your rollback.
cp terraform.tfstate ~/terraform.tfstate.pre-migration

# 3. Add the backend block (section 6 or 7), then migrate.
terraform init -migrate-state
#    Terraform detects the existing local state, shows source and destination,
#    and asks for confirmation. Read the prompt. Answer "yes" only if the
#    destination is what you expect.

# 4. Verify. This is the step that matters.
terraform plan
#    A correct migration shows NO CHANGES. Anything else means the state did not
#    carry over — stop and investigate, do not apply.

# 5. Confirm the remote object exists and has content
aws s3 ls "s3://workshop-tfstate-<account-id>/users-service/"

# 6. Only now remove the local files, so there is no second source of truth.
rm terraform.tfstate terraform.tfstate.backup
```

Everyone else on the team then runs, once:

```bash
git pull
cd infrastructure
terraform init      # picks up the new backend; no -migrate-state needed
terraform plan      # must show no changes
```

**Rollback:** delete the `backend` block, `terraform init -migrate-state` back to local, and
restore `~/terraform.tfstate.pre-migration` if needed. Keep that copy until the team has applied
successfully through the new backend at least once.

---

## 9. Secrets, for a team

### The principle

**Terraform state is a secret.** Everything Terraform reads or creates is stored in state in
plaintext. `sensitive = true` only redacts values from CLI output and plan diffs — it does not
encrypt them in state. So protecting secrets means protecting state: encrypted bucket, restrictive
bucket policy, and never in git.

A **private repo does not make plaintext secrets safe.** It narrows the audience; it does not
change that every collaborator, every CI checkout token, every clone, and every fork receives the
complete history — permanently, and one visibility toggle away from being public.

### This project's variables

`infrastructure/variables.tf` declares two that need real values:

| Variable | Sensitive | Where the value comes from |
|---|---|---|
| `cognito_test_user_email` | No | `terraform.tfvars`, or `TF_VAR_cognito_test_user_email` |
| `cognito_test_user_password` | **Yes** | Never in git. See the options below |

`workshop_stack_base_name` defaults to `workshop` and needs no value.

### How to share them, best first

1. **Don't have the secret.** Create the Cognito user without a password and let them set it
   through the sign-up or forgot-password flow. Nothing to share, nothing in state.
2. **Reference it, don't define it.** Keep the value in SSM Parameter Store (`SecureString`) or
   Secrets Manager, created out of band, and have Terraform pass only the *ARN* to the consumer.
   The Lambda reads the value at runtime with its execution role. The secret never enters state,
   and rotation needs no Terraform run.
3. **Environment variables at apply time**, so the value never lands in a file:
   ```bash
   export TF_VAR_cognito_test_user_password="$(aws secretsmanager get-secret-value \
     --secret-id workshop/test-user --query SecretString --output text)"
   ```
4. **An encrypted file in git.** This is the legitimate way to put a secret in a repo:
   - **SOPS** with `age` or AWS KMS encrypts the *values* only, leaving keys readable — so the
     file still diffs and reviews sensibly, and access is governed by the KMS key policy rather
     than repo membership. Strongest option of the two.
   - **git-crypt** encrypts whole files transparently via `.gitattributes`. Simpler, but the file
     becomes an opaque blob in diffs.
5. **A gitignored local `terraform.tfvars`** — what we do today. Fine for one operator; it does
   not scale, because there is no way to distribute an update.

Never: a default value in `variables.tf`, a literal in a `.tf` file, or a committed plaintext
`tfvars`.

### Never pass secrets as Lambda environment variables

They are readable by anyone with `lambda:GetFunction` and visible in the console. Pass a parameter
name or secret ARN and let the function fetch the value.

### If a secret does get committed

1. **Rotate it first.** Assume it is compromised the moment it is pushed; removing it from history
   does not un-leak it.
2. Then rewrite history (`git filter-repo`, or BFG) and force-push.
3. If it was committed but **never pushed**, `git reset --mixed <good-sha>` is a complete fix — the
   commit leaves history while every file stays on disk. Check which case you are in with
   `git branch -r --contains <sha>` *before* doing anything drastic. Empty output means local only.

---

## 10. Team working agreements

Once the shared backend is live:

- **Always `terraform plan -out=tfplan`, then `terraform apply tfplan`.** This guarantees you
  apply exactly what was reviewed. A bare `terraform apply` re-plans against whatever the state
  looks like at that moment.
- **Read the plan's add / change / destroy counts out loud in the PR.** An unexpected `destroy` is
  the single most valuable thing a reviewer can catch.
- **A plan immediately after an apply must show no changes.** If it does not, something in the
  configuration is non-deterministic — commonly an API Gateway redeployment trigger built from a
  whole resource object instead of from IDs and single attributes.
- **One state per environment.** Separate `key` values, ideally separate buckets or accounts.
- **Never edit state by hand.** Use `terraform state mv`, `terraform state rm`, and `import`
  blocks.
- **Never `terraform apply` from a branch that is missing the `.tf` files.** Terraform reads the
  state, finds no configuration, and plans to destroy everything in it. Run `git status` and
  `terraform validate` first if you have been switching branches.
- **Add the `.gitignore` before the first `git add`** in any new infrastructure repo. A `git add -A`
  after an `init` and `apply` stages the state, the plan, the tfvars, and several hundred MB of
  provider binaries. Check `git diff --cached --stat | tail -1` before committing: a README change
  that stages 300 files is a signal.
- **Consider a pre-commit guard.** `gitleaks`, `detect-secrets`, or a hook that rejects any path
  matching `*.tfstate*` or `*.tfvars`, plus `terraform fmt -check` and `terraform validate`.

---

## 11. Notes for AI agents (Claude Code, Codex)

If you are an agent working in this repo:

- **This page is the source of truth for state and secret handling.** `CLAUDE.md` and `AGENTS.md`
  point here; prefer this page over inferring conventions from the code.
- **Never print, echo, log, or write a secret value** into a file, commit message, PR body, or
  terminal output — including transcripts and exported conversations. Refer to secrets by variable
  name or ARN.
- **Never commit** `*.tfstate*`, `tfplan`, `*.tfvars`, `build/`, or `.terraform/`. Verify with
  `git check-ignore -v <path>` before staging, and inspect `git status --short` rather than using
  `git add -A` blind.
- **Never hardcode a region.** There is no region variable and the provider block has no `region`
  argument by design: it reads `AWS_REGION` from the environment. In Terraform code the region is
  `data.aws_region.current.region`.
- **Never create IAM roles, policies, or attachments.** This account forbids it. Look up the
  pre-created roles with `aws_iam_role` data sources — see `CLAUDE.md` for the list.
- **Always `python3.13`**, never plain `python3`.
- **Ask before running `terraform apply`, and never run `terraform destroy` unprompted.** Always
  `plan -out=tfplan` first, summarise what it adds, changes, and destroys, and get confirmation.
- **Do not add a `backend` block on your own initiative.** Changing the backend changes where the
  team's state lives; that is a decision for the operators, following section 8.

---

## 12. Where things are

| Path | Contents |
|---|---|
| `infrastructure/` | All Terraform, one file per logical component. Run `terraform` here |
| `src/users/`, `src/authorizer/` | Lambda source. Your own code only; never third-party packages |
| `build/` | Lambda packages Terraform assembles. Generated, gitignored |
| `tests/unit/` | pytest tests (`python3.13 -m pytest tests/unit`) |
| `specs/` | Requirements, design, and task specs, one directory per feature: `users-service/`, `customer-search/` |
| `docs/ONBOARDING.md` | This page |
| `README.md` | Project overview and Terraform best practices |
| `CLAUDE.md` | Workstation, account, and convention rules for this project |
| `AGENTS.md` | The same rules, condensed, for agents that do not read `CLAUDE.md` |
| `claude_sessions_backup/` | Transcripts of the Claude Code sessions that built the project. Committed on purpose; see the README note on what they do and do not contain |
| `.archify/` | Generated architecture diagrams, linked from the README |
| `.claude/` | Claude Code settings and project skills (the `Stop` hook that keeps the README current) |
