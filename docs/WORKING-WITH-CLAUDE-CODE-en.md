# Working with Claude Code on this project

How to use Claude Code effectively, and the standard process this project follows. Read
[AGENTS.md](../AGENTS.md) for the rules, [CLAUDE.md](../CLAUDE.md) for the full conventions, and
[ONBOARDING.md](ONBOARDING.md) for state and secrets. This page covers *the workflow* — the order in
which to do things, and which Claude Code feature to reach for at each step.

> 한국어 버전: [WORKING-WITH-CLAUDE-CODE-ko.md](WORKING-WITH-CLAUDE-CODE-ko.md)

---

## 1. The mental model

Claude Code is not autocomplete. It is an agent that reads files, runs commands, and edits code
inside *your* repository, under *your* review. Output quality is governed by three things, in this
order:

1. **Context** — what it has read. Rules in a committed file beat rules in a chat message, because
   chat is cleared and files persist.
2. **Tools** — what it can run. It verifies its own work by running tests, `terraform plan`, and
   `git diff`, so give it the commands that prove the work.
3. **Your review** — what you accept. A plan you approved and a diff you read are the actual
   quality gate. Nothing else is.

Everything below is a consequence of those three.

---

## 2. Where the rules live

| File | What it governs |
|---|---|
| `CLAUDE.md` | Workstation, AWS account limits, project conventions. Loaded automatically every session |
| `AGENTS.md` | The same rules, condensed, for agents that do not read `CLAUDE.md` (e.g. Codex) |
| `docs/ONBOARDING.md` | **Authoritative** for Terraform state, backends, and secrets. Section 11 lists the agent rules |
| `specs/<feature>/` | What to build, how, and in what order — one directory per feature |
| `.claude/settings.json` | Hooks. Currently a `Stop` hook that keeps `README.md` in sync with the repository |
| `.claude/skills/` | Project skills, invoked as `/<name>`. Currently `test` |

Rule of thumb: if you have had to explain something to Claude twice, it belongs in `CLAUDE.md`, not
in a third chat message. If it concerns state or secrets, it belongs in `ONBOARDING.md`, and the
other two documents link to it.

---

## 3. The standard process

Ten steps. Steps 2–9 are one loop per task group; do not run two task groups at once.

### Step 0 — Orient

```bash
git status --short            # uncommitted work, untracked files
git log --oneline -5          # what happened most recently
cd infrastructure && terraform state list | wc -l   # is the stack deployed?
```

Never start by writing code. Start by finding out what is already there, and whether the previous
session left the working tree or the AWS stack in a half-finished state.

### Step 1 — Frame the task in one sentence

"Add search by email to the users API." If you cannot say it in one sentence, it is more than one
task — split it. Then decide which track it is:

- **New feature** → go through the spec track (Step 2).
- **Bug fix or small change** → skip to Step 3, but still state the acceptance criterion
  ("`GET /users/search` with no `email` returns 400") before any code is written.

### Step 2 — Spec it, in plan mode

Use **plan mode** (`Shift+Tab` cycles the permission modes) so Claude investigates and proposes
without editing anything. Discuss, correct, approve — *then* let it write. Produce three files per
feature, in this order:

```
specs/<feature>/requirements.md   # user stories + numbered acceptance criteria
specs/<feature>/design.md         # architecture, data model, handler structure, limitations
specs/<feature>/tasks.md          # Task 1..N, each independently verifiable
```

Why three and not one: `requirements.md` is what you agreed to build, `design.md` is what the code
must look like, and `tasks.md` is the only durable record of *how far you got*. A session can die at
any point; `tasks.md` survives it.

### Step 3 — Branch

```bash
git switch -c feature/<name>     # or fix/<name>, docs/<name>, chore/<name>
```

Never build on `main`. This project's history shows three merged PRs — that is the pattern.

### Step 4 — Implement one task group

Point Claude at the spec, not at your memory of it:

> Read `specs/customer-search/` and implement Task 1 and 2. Follow `tasks.md` in order.

Useful input shortcuts while you work:

| Input | Effect |
|---|---|
| `@path/to/file` | Put a specific file in context instead of hoping it gets found |
| `!<command>` | Run a shell command yourself; its output lands in the conversation |
| `#<text>` | Add a durable memory / rule |
| `Esc` | Interrupt immediately — use it as soon as you see a wrong turn, not after |
| `Ctrl+O` | Expand collapsed tool output to see what actually ran |

### Step 5 — Test

```
/test
```

The project skill (`.claude/skills/test/SKILL.md`) runs `python3.13 -m pytest tests/unit/ -v` and
fixes failures — but it is instructed to **stop and explain** before changing a test, because each
test encodes an acceptance criterion from `requirements.md`. If Claude proposes editing a test, that
is a signal to re-read the requirement, not to approve.

Current baseline: **73 tests, all passing.** moto 5 mocks DynamoDB including `email-index`, and the
authorizer tests sign tokens with RSA keys generated in-process, so no test reaches AWS.

### Step 6 — Infrastructure: plan, read, apply

```bash
cd infrastructure
terraform fmt -recursive && terraform validate
terraform plan -out=tfplan     # READ the add / change / destroy counts
terraform apply tfplan         # apply exactly what you reviewed
terraform plan                 # must say "No changes" — if not, something is non-deterministic
```

Three non-negotiables: a bare `terraform apply` re-plans against whatever the state looks like at
that moment, so always apply a saved plan; the **destroy** count is the number to read first; and a
plan immediately after an apply must show no changes (if it does not, a redeployment trigger is
built from a whole resource object instead of IDs and single attributes). Claude must ask before
applying, and must never run `terraform destroy` unprompted.

### Step 7 — Verify end to end

```bash
cd infrastructure
terraform output api_invoke_url
terraform output -raw test_user_password    # never echo this into a file or a commit
```

Sign in as the Cognito test user, call the API with `Authorization: Bearer <access token>`, and
check both the happy path and one rejection (no token → 401). After any change to the API's
authorization or paths, a request can hit the previous deployment and return 403, or 404 from a
route that no longer matches: **wait 30 seconds and retry before concluding anything.**

### Step 8 — Review before you stage

```
/code-review            # correctness bugs + broken CLAUDE.md rules
/security-review        # for auth, token, IAM or secret-adjacent changes
/simplify               # reuse and cleanup only, no bug hunting
```

```bash
git status --short                      # read this; never `git add -A` blind
git check-ignore -v infrastructure/terraform.tfstate   # confirm the dangerous paths are ignored
git diff --cached --stat | tail -1      # a README change that stages 321 files is a signal
```

Review the diff yourself as well. Claude's review is a second pair of eyes, not a substitute for the
first.

### Step 9 — Commit, PR, and record the lesson

Commit with a message that says *why*, open a PR, and then do the step people skip: if this task
taught you a constraint, write it into `CLAUDE.md` (or `ONBOARDING.md` for state and secrets) so the
next session starts with it. The `Stop` hook will update `README.md` from the git evidence when the
session ends.

### Step 10 — Clean up

```bash
cd infrastructure && terraform plan -destroy -out=tfplan-destroy && terraform apply tfplan-destroy
```

The whole stack is disposable and is removed at the end. That is why no resource has
`prevent_destroy` or deletion protection. Leaving it running leaves Cognito, API Gateway, DynamoDB
and two Lambdas live in the account.

---

## 4. Session hygiene

- **One session ≈ one task group.** This project's archived transcripts are split exactly that way
  (`claude-session-businesslogin.txt` = Task 1–2, `claude-session-task3-6.txt` = Task 3–6).
- **`/clear` between task groups.** A long context degrades quality and costs more. Clearing is safe
  *because* the state lives in `tasks.md` and in commits — not in the conversation.
- **Never let the conversation be the record.** Before you clear, make sure the decision is in a
  file: a spec, a commit message, `CLAUDE.md`, or this page.
- **Re-orient after clearing.** Step 0 again: `git status --short`, `git log --oneline -5`.

---

## 5. The toolbox, and when to reach for each

| Feature | Use it when |
|---|---|
| **Plan mode** (`Shift+Tab`) | The change touches more than one file, or you are not sure of the approach |
| **`CLAUDE.md` / `AGENTS.md`** | A rule must survive `/clear` |
| **Specs** (`specs/<feature>/`) | The work is larger than one sitting |
| **Skills** (`.claude/skills/`) | You have typed the same instruction three times |
| **Hooks** (`.claude/settings.json`) | Something must happen *every* time, without being asked |
| **`/code-review`, `/security-review`** | Before every PR; security review for auth and secret changes |
| **Archify** | A reviewer needs to *see* the architecture, a flow, or a schema — see section 10 |
| **Subagents / parallel work** | Independent read-only investigations that would flood your context |

### A real lesson about hooks

The first version of this project's `Stop` hook told Claude to update `README.md` *based on the
conversation*. That was wrong, and commit `202c64b` fixed it. A conversation can describe work that
was already committed, work that was abandoned, or changes made before the session started. The
corrected hook says: decide **only** from read-only git evidence (`git status --short`,
`git diff HEAD`, `git log --oneline -5`), make the smallest edit that makes the README correct, add
nothing you cannot verify from a file, and never run a git command that changes state or contacts a
remote.

Generalise it: **an automated hook needs an evidence source and a permission boundary, stated
explicitly.** Without both, it writes confident fiction into your repository on every exit.

---

## 6. Guardrails that cause real failures here

`CLAUDE.md` is the full list. These are the ones that produce an `AccessDenied` or a broken deploy,
so check them in any diff Claude hands you.

- Never hardcode a region — the provider reads `AWS_REGION`; in code use
  `data.aws_region.current.region`.
- Always `python3.13`, never plain `python3`.
- Never create IAM roles, policies, or attachments — look up the pre-created ones with
  `aws_iam_role` data sources.
- Every resource name starts with `workshop`, and carries the `Name` / `Environment` / `Project`
  tags on the create call itself.
- The users function never calls `update_item` — its role allows only get / put / delete / scan, and
  query on an index.
- Never commit `*.tfstate*`, `tfplan`, `*.tfvars`, `build/`, or `.terraform/`.
- Never print, log, or write a secret value — refer to it by variable name or ARN.
- No `prevent_destroy`, no deletion protection — the stack is destroyed at the end.

An `AccessDenied` on a create is almost always a missing prefix or tag. Fix the name or the tags; do
not look for a way around the policy, and do not let Claude look for one either.

---

## 7. Incident playbooks

### Secrets or state got staged

Find out how far it travelled first; the fix is completely different for each case.

```bash
git branch -r --contains <sha>     # nothing printed → the commit is local only
git reset --mixed <good-sha>       # local only: commit dropped, every file stays on disk
git rm --cached <path>             # staged but never committed: a complete fix
```

If it was **pushed**: rotate the secret first (assume it is compromised the moment it leaves your
machine), then rewrite history with `git filter-repo` or BFG, then force-push. Removing it from
history does not un-leak it.

### "Need to specify how to reconcile divergent branches"

```bash
git branch -vv                       # "[origin/main: ahead 1, behind 2]" is the whole story
git log --oneline --graph --all -15
git pull --rebase origin main        # local commits are wanted: keeps history linear
git pull --ff-only origin main       # after dealing with the local commits: no surprises
git config --global pull.rebase true # stop the prompt appearing again
```

A fast-forward refuses to run if a file you modified locally also changed upstream. Stash it, commit
it, or copy it aside — never `git checkout -f`, which discards your version outright.

### Files "disappeared"

They are almost always still in git; you are on a branch or commit that predates them. Diagnose
before touching anything — and **never `terraform apply` from a branch missing the `.tf` files**:
Terraform reads the state, finds no configuration, and plans to destroy every resource in it.

```bash
git log --all --oneline -- infrastructure/
git reflog -10
```

---

## 8. Anti-patterns

| Anti-pattern | Why it hurts |
|---|---|
| "Build the whole service" in one prompt | No checkpoint to review, and nothing survives a failed session |
| Explaining the same rule in chat every session | It will be forgotten on the next `/clear` |
| Approving a diff you did not read | The review *is* the quality gate; there is no other one |
| `git add -A` in a Terraform directory | Stages state, tfvars, tfplan and hundreds of MB of providers |
| Bare `terraform apply` | Applies a plan you never saw |
| Letting Claude edit a test to make it pass | Each test is an acceptance criterion from `requirements.md` |
| Judging a deploy by one failed request | Propagation takes seconds; wait 30s and retry |
| Trusting a subagent's report without checking | A fresh agent sees only your prompt, and returns hypotheses as findings |

---

## 9. Quick reference

```bash
# Tests
python3.13 -m pip install --user pytest 'moto>=5' boto3 'PyJWT[crypto]>=2.9,<3'
python3.13 -m pytest tests/unit          # 73 tests

# Terraform (run from infrastructure/)
terraform init
terraform fmt -recursive && terraform validate
terraform plan -out=tfplan && terraform apply tfplan
terraform output api_invoke_url
terraform state list

# Git safety
git status --short
git check-ignore -v infrastructure/terraform.tfstate
git diff --cached --stat | tail -1
```

| Slash command | Purpose |
|---|---|
| `/test` | Run this project's unit tests and fix failures |
| `/code-review` | Review the diff for correctness bugs and broken conventions |
| `/security-review` | Security review of pending changes |
| `/simplify` | Reuse and cleanup fixes, no bug hunting |
| `/clear` | Drop the context between task groups |
| `/config` | Model, theme and session settings |

---

## 10. Diagrams: reading and regenerating the Archify artifacts

`archify` is a **user-level skill**, not one of this project's committed skills — it is available in
the session, but a teammate without it can still read everything under `.archify/`. Seven diagrams
and one code-analysis workbench are committed there. `README.md` lists what each one answers; this
section is about *trusting* and *updating* them.

### What a diagram directory contains

```
.archify/erd-users-table-20261208-191547/
  candidate.json              # the spec: diagram_type, entities, relationships, cards
  users-table.html            # the artifact: standalone, ~1 MB, dark/light themes
  users-table.delivery.json   # receiptId + sha256 of both spec and artifact
  users-table.browser-check.json
  users-table.finalize.json / .finalize-summary.json
```

The HTML is generated output. **Never hand-edit it** — change `candidate.json` and re-run, the same
way you would not edit a compiled binary. Commit the spec and the receipts alongside the HTML, so
the next person can tell how it was produced.

### How to tell whether a committed diagram is trustworthy

Read the finalize summary. It records every gate:

```bash
python3.13 -I -c "import json,sys; d=json.load(open(sys.argv[1])); print(d['gates'], d.get('failedStage'))" \
  .archify/architecture-users-service-20261208-182803/users-service.finalize-summary.json
# {'validate': 'pass', 'deliver': 'pass', 'check': 'pass', 'browser-check': 'skipped'} browser-check
```

The pipeline is `validate` → `deliver` → `check` → `browser-check`. Check all seven at once:

```bash
for d in .archify/*/; do f=$(ls "$d"*.finalize-summary.json 2>/dev/null | head -1); [ -n "$f" ] && \
  python3.13 -I -c "import json,sys; print(json.load(open(sys.argv[1]))['gates'], '|', sys.argv[1].split('/')[1])" "$f"; done
```

**Six end with `browser-check: "skipped"`**, because this workstation has no browser
(`chrome.status: "unavailable"`). The seventh — `tree-spec-traceability` — ends with `"fail"`, for an
entirely different reason: `viewer/evidence-path-conflict`, an old receipt left beside a regenerated
artifact (`ownership-artifact-mismatch`). Its fix is to move the stale
`*.browser-check.json` aside, or use a separate `--out-dir`, and re-run — installing a browser would
not help.

That difference is the whole reason to read the gate instead of assuming it: the visual outcome is
the same (**none of the seven has been visually reviewed at a real viewport**, and image/SVG export
is unavailable), but the causes and the fixes are not. For the six, installing Chrome or Chromium —
or pointing `ARCHIFY_CHROME` at an executable — and re-running `finalize` closes both gaps.

### Provenance: which commit does this diagram describe?

`candidate.json` pins the revision it was built from, and `delivery.json` hashes both the spec and
the artifact:

```bash
python3.13 -I -c "import json,sys; print(json.load(open(sys.argv[1]))['meta']['repository']['revision'])" \
  .archify/erd-users-table-20261208-191547/candidate.json     # 202c64b...
```

If that revision is behind `HEAD` and the code it describes has changed, the diagram is stale.
Regenerate it; do not patch the HTML.

### The code-analysis caveat

`.archify/code-analysis/analysis/repo.analysis.html` reports `verdict: "none-found"` — zero
findings. Read the coverage before believing it: it analyzed **2 files** (the two handlers), excluded
3 by role (tests and generated code), and found 2 modules with 0 edges between them. That is
"nothing to measure", not "nothing to improve".

### When a diagram is worth the tokens

Worth it: handing the architecture to someone new, walking a reviewer through one request path,
showing a schema change, or attaching a visual to a PR that changes structure or async state
(`archify-pr` does the branch/PR variant). Not worth it: a change a `git diff` already explains, and
never as a replacement for `specs/` — a diagram shows what *is*, the spec records what was *agreed*.

---

## 11. One-paragraph summary

Put the rules in files, not in chat. Plan before you build, and spec anything larger than one
sitting. Work one task group per session and `/clear` between them, because the state lives in
`tasks.md` and in commits. Prove every change twice — `/test` for code, `plan` → read → `apply` for
infrastructure — then review the diff yourself before the PR. When something bites you, write the
constraint into `CLAUDE.md` so the next session starts with it. That loop, not any single prompt, is
what made this project work.
