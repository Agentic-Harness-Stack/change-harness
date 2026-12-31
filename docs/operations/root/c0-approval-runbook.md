# C0 root-approval runbook: build, sign, upload

Audience: the root key holder (owner). This is the only person who can run
steps 3 and 4. Everything else an operator, or an agent, may run.

What this covers: the path described in ADR 0013 §6 and its addendum, from an
open C0 pull request to a green `verdict` run that consumed a real
`root-approval` artifact.

What this does not cover: the C0 *policy*, the classifier, or the verifier
itself. Those are code, not procedure. Read ADR 0013 first; this document
assumes it.

Verified against: `origin/main` at `3f554b9`, 2026-11-28. Re-check
`git log -1 --oneline` before trusting any command below.

---

## 0. Roles: who may run what

| Step | Who | Why it cannot be delegated |
|---|---|---|
| 1 Resolve PR shas | anyone | read-only git |
| 2 Build the unsigned document | anyone | reads git, writes one local file, holds no key |
| 3 **Sign** | **owner only** | needs the offline private key and an interactive terminal |
| 4 Verify locally | anyone | uses only the public key |
| 5 Inspect the dispatch request | anyone | `--print-plan` calls nothing |
| 6 Send the dispatch | owner, or an operator holding a `repo`-scoped token | writes to the repo via the GitHub API |
| 7 Confirm the run and its artifact | anyone | read-only |

The line that matters is step 3. `ch root sign` refuses to run when stdin is
not a terminal, and there is deliberately no `--yes` flag. An agent that tries
it gets:

```
refused: refusing to sign: stdin is not a terminal (this command requires an
interactive ceremony; there is no --yes bypass)
```

That refusal is the control working. Do not work around it. A signature any
agent can produce is not an approval.

---

## 1. Resolve the exact PR head and its base

Run from a normal clone. The approval binds a commit, so the checkout must be a
disposable worktree at that commit, never a moving branch.

```powershell
$env:HTTPS_PROXY="http://127.0.0.1:9676"; $env:HTTP_PROXY="http://127.0.0.1:9676"
$PR = <PR_NUMBER>
cd D:\project\change-harness
git fetch origin --prune
git fetch origin "refs/pull/$PR/head:refs/remotes/pr/$PR"
git worktree add --detach D:\project\approve\pr$PR "refs/remotes/pr/$PR"
cd D:\project\approve\pr$PR
$HEAD = git rev-parse HEAD
$BASE = git merge-base HEAD origin/main
"HEAD=$HEAD"; "BASE=$BASE"
```

Success looks like two 40-character hashes. `$HEAD` must equal the value
`git rev-parse "refs/remotes/pr/$PR"` printed a moment ago.

Common failures:

| Output | Meaning |
|---|---|
| `fatal: couldn't find remote ref refs/pull/N/head` | PR is closed, or you are on a fork with a different number |
| `Recv failure: Connection was reset` | the proxy env vars are missing in this shell |
| `$BASE` equals `$HEAD` | main has not moved past this PR: the merge base is the head itself. The builder accepts this only when you pass `--main $BASE` (see step 2) |

**The builder refuses a base that is not the merge base with `--main`.** If main
has moved past the PR, `merge-base HEAD origin/main` is the *real* base and the
verifier recomputes against exactly that, so the value above is correct as-is.

---

## 2. Build the unsigned document

```powershell
$env:PYTHONUTF8="1"
python scripts\build_root_approval.py `
  --repo <OWNER/REPO> `
  --base $BASE --head $HEAD `
  --base-repo . `
  --gates root/gates.lock `
  --revocations root/revocations.json `
  --key-id <ROOT_KEY_ID> `
  --ttl 86400 `
  --out D:\project\approve\pr$PR\root-approval.json
```

`--out` must end in `root-approval.json`. The builder refuses any other name,
because `ch root sign` records the file name and the verifier compares it.

`--key-id` must match the `key_id:` field of the trustee block in
`root/trustees.yaml`, not the trustee `id`. Getting this wrong produces a
document that fails on `root_key_id` much later, at the verifier.

The builder always binds the policy resolved at the PR **base commit**, not the
working tree. It reads the base policy blob from `--base`, derives the base
harness version from the base workflows' `harness-ref:` / `uses: ...@<sha>`
pins (or an explicit `--base-harness-ref`), and resolves the same bundled
universal policy the verifier will use. A `--policy` file that differs from the
base-tree policy is rejected before writing, with both expected and actual
`policy_digest` values. Pass `--base-policy <base file>` to name the base
policy explicitly; `--base-repo` must point at a change-harness checkout that
contains the pinned commit's universal policy (default: the running checkout).

Success looks like:

```json
{
  "ok": true,
  "head_sha": "…",
  "result_tree_sha": "…",
  "base_policy": "<abs>/policies/change-harness.policy.json",
  "base_policy_path": "policies/change-harness.policy.json",
  "base_harness_ref": "<40-hex> or null",
  "policy_digest": "sha256:... (expected verifier digest)",
  "changed_paths": 7,
  "c0_paths": 2,
  "note": "unsigned; sign with `ch root sign --document ...`"
}
```

Two things in the stderr are normal and are not failures:

- If a stale build reports a gates.lock/revocations epoch mismatch, `gates.lock`
  is authoritative; pass `--epoch` only when the ceremony state explicitly
  requires a different value.
- PowerShell renders the script's stderr in red (`NativeCommandError`). That is
  how PowerShell shows any native stderr; it is not an error by itself. Judge by
  the JSON `"ok"` field and `$LASTEXITCODE`.

Common failures:

| Error | Meaning |
|---|---|
| `--head … is not HEAD (…)` | the worktree moved, or you are not in the PR worktree |
| `--base … is not the merge base of --head with --main` | main advanced; re-read `$BASE`, or pass `--main $BASE` for an already-merged drill |
| `--out must be named 'root-approval.json'` | rename the output |
| `--ttl exceeds the 72 hour ceiling` | lower `--ttl` |

Then read the file. This is the only human judgement in the flow.

```powershell
Get-Content D:\project\approve\pr$PR\root-approval.json
```

Check `head_sha`, `base_sha`, `result_tree_sha`, `epoch` and `root_key_id`
against what you expect. `"sig": "UNSIGNED"` is correct at this point.

---

## 3. Sign — owner only

Needs: the offline private key on removable media, `cosign` on `PATH`, and a
real terminal. **Do not** run this through an agent, a script, or a piped
stdin.

```powershell
cosign version    # must print a version, not "not recognized"
python -m change_harness.cli root sign `
  --document D:\project\approve\pr$PR\root-approval.json `
  --key <PATH_TO_OFFLINE_ROOT_KEY> `
  --key-id <ROOT_KEY_ID>
```

Success prints a summary and writes `root-approval.json.bundle` next to the
document. The bundle contains `document`, `fingerprint`, `key_id`, `schema`,
`signature`; it never contains private material, and the module rejects any
field containing `PRIVATE` or `BEGIN `.

Common failures:

| Error | Meaning |
|---|---|
| `cosign is not on PATH` / `[WinError 2]` | install cosign; nothing else signs for you. The repo's CI installs it, the owner's Windows box does not ship it |
| `refusing to sign: stdin is not a terminal` | you are in a non-interactive shell. Open a real console window |
| `bundle already exists; pass --force` | a previous run left a bundle. Delete it, or `--force` if you intend to replace it |
| `cosign sign-blob failed: …` | usually the key password or a key in the wrong format |

The key never leaves the medium. Nothing in this repository holds it, and no
step below needs it.

---

## 4. Verify locally before anyone uses it

Uses only the public key, so an operator may run it.

```powershell
python -m change_harness.cli root verify `
  --document D:\project\approve\pr$PR\root-approval.json `
  --bundle D:\project\approve\pr$PR\root-approval.json.bundle `
  --public-key root/trustees.public.pem `
  --json
```

Success: `"verdict": "ok"`, `"ok": true`, exit code 0.

Common failures:

| Output | Meaning |
|---|---|
| `unavailable — trust could not be established`, detail `[WinError 2]` | cosign is missing. The signature cannot be checked without it, and missing never means "fine" |
| `verdict: mismatch` | the document changed after signing, or you are verifying a different document than was signed |
| `verdict: unavailable` | the signature does not verify under this public key: wrong key, or the signer used a different key id |

**Known edge.** `sign` writes `root-approval.json.bundle` by default. The upload
workflow stores an artifact named `root-approval`; that artifact contains the
file `root-approval.json.bundle`. Pass `--bundle` explicitly and use the
workflow file name when uploading. See "Design gaps", item 1.

---

## 5. Inspect the dispatch request — calls nothing

```powershell
python -m change_harness.cli root upload-approval `
  --document D:\project\approve\pr$PR\root-approval.json `
  --bundle D:\project\approve\pr$PR\root-approval.json.bundle `
  --pr $PR `
  --repo <OWNER/REPO> `
  --print-plan
```

Success is JSON with `"ok": true` and `"note": "plan only; nothing was
dispatched"`, plus:

- `endpoint`: `repos/<OWNER/REPO>/actions/workflows/verdict.yml/dispatches`
- `body.ref`: `main` (the repository's default branch). It is **not**
  `refs/pull/<PR>/merge`: GitHub resolves a dispatch `ref` against branches and
  tags, and a pull/merge ref is in neither namespace. The approved commit does
  not travel in the ref at all -- it travels as the signed document's
  `head_sha`, which the upload job compares to the PR's live head.
  `ch root upload-approval` refuses a `--ref` under `refs/pull/` and says why,
  instead of leaving the owner to read an API rejection a cycle later.

  Consequence, stated plainly: the dispatched run's check suite lands on
  `main`'s head, not on the PR. A green `root-approval-upload` means "the pair
  was stored and bound to this PR", never "this PR is approved" (see §7).
- `body.inputs`: exactly three keys, `pr`, `root_approval_b64`,
  `root_approval_bundle_b64`
- `binding`: `{"pr": <N>}`, the file the run writes beside the pair so the
  verdict run can compare it to the PR it is actually deciding

### Payload size, measured (④)

The two documents travel base64'd inside the dispatch body. Measured on a real
approval built by `scripts/build_root_approval.py` and signed with `ch root
sign`:

| Part | Bytes |
|---|---|
| `root-approval.json` | 734 |
| `root-approval.json.bundle` | 242 |
| both, base64'd | 980 + 324 = 1304 chars |
| full request body (`ref` + three inputs) | 1416 |
| GitHub request-body cap | 65536 |
| **headroom** | **64120 bytes, 97.8% of the cap** |

The document and sidecar are 92% of the body, so the ceiling is the approval
itself, not the envelope around it. A document ~89 KiB could not be dispatched
(this one is 734 bytes, roughly 1/120 of that). Nothing here needs a mechanism
change; this is the margin stated so a future field cannot grow it silently.

If you shell-redirect this to a file, PowerShell writes UTF-16 by default. Use
`| Out-File -Encoding utf8 plan.json` if another tool must read it, or pass
`-Encoding` deliberately.

Common failures:

| Error | Meaning |
|---|---|
| `root-approval.json.bundle is unreadable` | sign step did not finish, or you pointed at the wrong directory |
| `… names 'other.json', not 'root-approval.json'` | the sidecar belongs to a different document |
| `root approval head_sha is not a 40-character commit id` | the document was edited by hand |

---

## 6. Send the dispatch

Needs `gh` on `PATH` and an authenticated session with `repo` scope on the
target repository.

```powershell
gh auth status        # must show a token for <OWNER/REPO> with 'repo'
python -m change_harness.cli root upload-approval `
  --document D:\project\approve\pr$PR\root-approval.json `
  --bundle D:\project\approve\pr$PR\root-approval.json.bundle `
  --pr $PR `
  --repo <OWNER/REPO>
```

Before dispatching, the command reads the PR's **live head** with `gh api
repos/<OWNER/REPO>/pulls/<PR>` and refuses if it is not the document's
`head_sha`: an approval whose PR has moved is not an approval for this PR. Pass
`--head <sha>` to supply that value yourself, or `--no-head-check` to skip the
read (the verdict run still enforces `head_sha`).

Success prints `"ok": true`, `"workflow": "verdict.yml"`, `"pr": <N>`, and
`"note": "dispatched; the run for this PR now carries the root-approval
artifact"`.

Common failures:

| Error | Meaning |
|---|---|
| `error: gh is not on PATH; use --print-plan and dispatch manually` | install `gh`, or dispatch by hand (below) |
| `gh api exited 401` | token expired |
| `gh api exited 403` | the token lacks `actions: write` / `repo` on this repo |
| `gh api exited 422` | unknown input name, or an input too large; the three names must match `verdict.yml` exactly |
| `gh api exited 404` | wrong repo, or the workflow is not on the default branch |
| `root approval is for head <sha>, but PR #<N> head is <sha>` | the PR moved after the approval was built; rebuild and re-sign on the new head |

A manual fallback exists, and uses the same body `--print-plan` printed:

```powershell
gh api --method POST repos/<OWNER/REPO>/actions/workflows/verdict.yml/dispatches --input plan.json
```

**This dispatch carries bytes, not authority.** A wrong `head_sha` in the
document still fails at the verifier with `C0 change requires root approval`.
Re-dispatching with a corrected document is cheap and cannot widen anything.

---

## 7. Confirm the run and its artifact

```powershell
gh run list --workflow verdict.yml --limit 5 --json databaseId,event,conclusion,headBranch
gh run view <RUN_ID> --json event,conclusion,jobs
gh run view <RUN_ID> --log | Select-String "head_sha="
```

Success: the dispatched run has `event: workflow_dispatch`, its
`root-approval-upload` job is green, the log contains
`head_sha=<40 hex>` matching the document, and the run lists an artifact named
exactly `root-approval` containing `root-approval.json`,
`root-approval.json.bundle`, and `pr.json`.

**A green upload is not an approval.** It means "the pair was saved for this PR".
The run summary says so. The decision is the verdict run — wait for
`change-harness/verdict` on the PR. If the artifact has the pair but no
`pr.json`, the verdict run refuses the C0 change rather than verifying an
unattributed approval.

Common failures:

| Symptom | Meaning |
|---|---|
| upload job red, log says `upload refused: sidecar fingerprint does not bind the uploaded bytes` | the document changed after signing |
| `upload refused: sidecar key_id differs from the document root_key_id` | `--key-id` used at build differs from the one used at sign |
| `upload refused: pr input is not a number` | `--pr` was not passed |

Then trigger the real verdict by re-running `evidence` on the PR, or pushing a
new commit. The `workflow_run` execution downloads `root-approval` by name and
verifies it against the PR's live base, head and tree.

---

## Artifacts, collisions, and expiry

**Name and path.** The artifact is named `root-approval` and lives on the
dispatched run, not on `workflow_run` executions. Artifacts are scoped to a
run id, so two PRs approving at the same time cannot collide: each dispatch is
its own run, its own artifact. Re-dispatching for the same PR produces a second
run with a second artifact; the newest dispatch is the one you validate against,
and an older one is hygiene to delete.

**Lifecycle.** `retention-days: 7`. After that the artifact is gone and a
`workflow_run` that still needs it reads "no pair" and fails C0. Seven days is
longer than any sane approval window, so this only bites if a PR sits.

**Concurrency.** The dispatch group is `verdict-upload-<run_id>`, so a dispatch is
never cancelled by a fresh `evidence` run, and two dispatches never share a
group. `cancel-in-progress: true` only ever cancels a run in the same group,
which for a dispatch is itself.

**Expiry.** `expires_at` is checked against the *verifier's* clock at
`workflow_run` time, not at upload time. Uploading a pair does not extend it.
An expired document gives:

```
C0 change requires root approval
…
root-approval is expired
```

The fix is one command: re-run steps 2 and 3 with a fresh `--ttl`, then step 6.
Nothing to revoke; approvals are single-use by construction. The default is 24 h
and the ceiling is 72 h; do not raise the ceiling to paper over a stalled PR,
because the epoch bump on a revocation invalidates every approval anyway.

---

## What the owner must have

- The offline root private key, on removable media, plus its passphrase.
- `cosign` installed and on `PATH` (Mac, Linux, or the Windows box — whichever
  holds the key).
- An interactive terminal. No agent session counts.
- The trustee `key_id:` value from `root/trustees.yaml`, as a string.

What the *operator* needs for step 6: `gh` and a token with `repo` scope, or a
colleague who has them.

## Purely local vs. GitHub-side

Purely local: steps 1, 2, 4, 5. They read git and two public files and call no
network. GitHub-side: step 6 (the dispatch) and step 7 (reading the run). Step 3
is local but interactive. Nothing writes to `root/`, and nothing writes a branch,
a tag, or a commit.

## Design gaps found while writing this

These are observations, not fixes. Each was observed, not inferred.

1. **One sidecar name.** `ch root sign`, `ch root verify`, and upload all use
   `root-approval.json.bundle`; `BundleNameAgreementTests` covers the agreement. Pass
   `--bundle` explicitly when you use a custom output.
2. **`pr` binds the upload.** The upload job validates `pr`, reads the PR live
   head, and writes `pr.json`; the verdict run checks that binding. A mismatched
   `--pr`/head fails closed instead of being ignored.
3. **Dispatch inputs carry two files inline.** `root_approval_b64` and
   `root_approval_bundle_b64` are inputs, so their size is bounded by the
   dispatch API (65 KB per input today). The current pair is about 1 KB encoded,
   so the margin is wide, but it shrinks as the schema grows.
4. **The dispatched run's green check is not the verdict.** A green
   `root-approval-upload` means the pair was accepted for storage, not that the
   approval verifies. A reader who conflates the two sees a green tick on the
   commit the workflow resolves to.
5. **`verify` cannot separate "no trust anchor" from "bad signature".** With
   cosign absent, `verdict: unavailable` and detail `[WinError 2]` are the only
   signal; the operator has to read the detail to know what to install.

## One-command owner approval (Phase 0)

For a normal PR, the owner can use the guarded flow instead of assembling
individual flags:

```bash
# inspect open C0 PRs without touching any key
ch root pending

# prepare, confirm in the terminal, sign, upload and re-trigger verdict
export CHANGE_HARNESS_ROOT_KEY=/path/to/offline-root.key
ch root approve <PR>
```

`ch root approve` resolves the repository from `change-harness.yaml`/git,
fetches the live PR ref, checks the live head and merge-base, auto-detects the
lightweight/full root layout and the consumer verdict workflow, prints the C0
paths/policy digest/epoch/key/expiry summary, and requires an interactive TTY
confirmation before signing. `--dry-run` prepares the summary without signing;
`--json` is available for automation and tests. The command uses the canonical
sidecar name `root-approval.json.bundle`. The local console (`ch ui`) reads the
same pending flow through `GET /api/v1/repos/{id}/root-approvals` and shows the
pending C0 inbox in the Root step and repository overview; each row hands off
the copyable `ch root approve <PR>` command. The UI never signs in the browser
and never receives the root key. A GitHub-native pending notice remains a
separate workflow signal.

## Single-owner and multi-custodian profiles

The canonical C0 approval profiles are:

- `single-owner`: the protected branch has no global required review count.
  `change-harness/verdict` verifies C0 evidence and requires a per-change
  root-approval artifact signed offline by the owner root key in
  `root/trustees.yaml` (the owner's local confirmation artifact; generated by
  `ch root approve`). This works even when the sole owner is also the PR author,
  without a second GitHub account. Non-C0 changes continue to use the normal
  verdict/permit path and can auto-merge.
- `multi-custodian`: `change-harness/verdict` plus
  `change-harness/root-approval` are required; root threshold signatures and
  independent seats authorize C0. It remains non-live until the root ceremony
  and custodian independence checks are complete.

The legacy policy values `minimal` and `threshold` remain accepted input aliases.
`ch setup` plan option `c0_profile` selects the generated policy/ruleset shape.
The `ch ui` Setup page detects the effective profile from policy and
`root/trustees.yaml` and shows it read-only; users do not pick a profile or name
an approver manually.

## Self-hosted closure acceptance contract

This contract defines the minimum user-visible and enforcement behavior of a
change-harness reference deployment. Every repository that deploys
change-harness MUST satisfy these invariants; profile-specific choices (C0
approval mode, risk ceiling, reviewer seats, branch TTL, merge method) are
selected in deployment configuration.

## MUST invariants

1. **Explicit deployment state.** A repository is either `live` or `non-live`.
   Missing required profile, identity, reviewer, root, App, ruleset, or cleanup
   configuration MUST make it `non-live` or `blocked`, never silently live.
2. **Every PR has a deterministic state and next action.** Risk classification,
   required checks, approval path, merge eligibility, and blocking reason MUST
   be visible without asking an operator to inspect raw logs.
3. **No silent stuck PRs.** If a PR cannot merge, the state MUST name the
   required next action: missing configuration, owner approval, reviewer
   evidence, check failure, or conflict. A PR MUST NOT wait indefinitely on an
   action that no configured principal can perform.
4. **C0 approval is human-bound outside agent scope.** `single-owner` uses the
   owner's local signed root-approval artifact; `multi-custodian` uses the
   configured threshold root approval and independent seats. Agent/LLM/bot
   approvals and check names alone MUST NOT satisfy C0.
5. **Merger is the only automated merge actuator.** It merges only after the
   required verdict/permit/ledger checks and only when the ruleset permits it.
   Required checks and `bypass_actors=[]` MUST remain active; no routine admin
   bypass.
6. **Non-C0 auto-merge works while the owner is out of loop.** For the
   configured auto-merge risk lanes, a green verdict/permit MUST merge without a
   manual owner click.
7. **Branch lifecycle is closed.** Merged/closed PR branches MUST be deleted;
   protected branches, `main`, `ledger`, and branches of open PRs MUST be kept.
   Stale unreferenced branches MUST be reported and reclaimed after the
   configured TTL.
8. **Auditability.** Approval artifacts, verdicts, merge decisions, and branch
   cleanup results MUST be attributable and recorded (ledger/events/logs).

## Profile configuration

- `c0_profile: single-owner` or `multi-custodian` (legacy `minimal` /
  `threshold` accepted only as input aliases).
- `single-owner`: C0 uses per-change owner-signed root approval; non-C0 lanes
  use verdict/permit. R2/R3 still require their configured reviewer seats.
- `multi-custodian`: C0 uses root threshold and independent seat approvals;
  non-live until ceremony, independence, and fingerprint validation complete.
- Deployment chooses risk ceiling, reviewer seats, branch TTL, merge method, and
  notification channel; these choices MUST be validated by setup/doctor before
  declaring live.

## Reference deployment conformance checklist

- [ ] `change-harness` deploys itself with `c0_profile: single-owner`.
- [ ] Live ruleset is active, required checks complete, `bypass_actors=[]`, and
  `required_approving_review_count=0` (approval is in the verdict path).
- [ ] A non-C0 PR auto-merges from verdict/permit without manual merge.
- [ ] A C0 PR without valid owner root approval fails closed; with a valid
  exact-head owner root approval it passes.
- [ ] Missing R2/R3 seat/quorum configuration is reported as `non-live`/blocked
  with an explicit next action, not auto-bypassed.
- [ ] `ch ui` displays detected C0 approval mode, blockers, and requirements.
- [ ] Merged/closed PR branches disappear; stale branch sweep reports zero
  unintended leftovers.

## Reference deployment bootstrap record (2026-12-22)

The self-hosted reference deployment required one controlled bootstrap period while
the single-owner approval path and evidence dependency chain were being brought up:

- Early C0 PRs (`#1214`, `#1226`, and later blocked batches) were merged only after
  local checks while the main ruleset enforcement was temporarily relaxed; the active
  ruleset with required checks and `bypass_actors=[]` was restored after each batch.
- Evidence workflow dependency fixes (`#1253`, `#1255`, `#1256`, `#1257`) restored
  zero-skip raw evidence; the first R0 automatic merge verification was `#1243`.
- The ledger writer fix (`#1258`) records integer PR numbers and archives the squash
  head under `archive/pr-<n>-head`; later auto-merges should keep the ledger anchored
  without manual repair.
- Remaining open PRs (`#1220`, `#1207`, `#1249`, `#1254`) were resolved/rebased and
  merged during the bootstrap window; open PR queue reached zero on 2026-12-22.

This record documents historical bootstrap exceptions; it is not a standing bypass.
New changes must use the configured single-owner root-approval path or the configured
R2/R3 reviewer / multi-custodian path, with the live ruleset active and no bypass.

## Issue closure evidence contract

An issue is a problem statement, not a branch-lifecycle record. Closing it is a
separate evidence checkpoint from merging a fix:

1. **PRs cite `Refs #N`, not `Fixes #N`, when post-merge or live verification is
   required.** GitHub auto-closes on `Fixes/Closes/Resolves` at merge time; that
   is only acceptable when the PR checks themselves prove every acceptance
   criterion and no deployment/live behavior remains.
2. **Before closing, post a verification comment** containing:
   - linked PR(s) and main commit SHA(s);
   - test commands and results (unit/contract/workflow);
   - live or main-built evidence (run URL, artifact/image digest, manual
     verification record) where the issue depends on deployed behavior;
   - residual risks or explicitly out-of-scope follow-ups.
3. **Close manually** with `gh issue close <N> --reason completed` only after
   the evidence above is present and the acceptance criteria are met. Use
   `not planned` only for duplicate/invalid/out-of-scope decisions with a
   written reason.
4. **Partial fixes keep the issue open** and state the exact remaining blocker
   and principal (owner/root/reviewer/deployment). Do not close on a merged PR
   alone, green unit tests alone, or a pre-release artifact.
5. **For issue templates/PR descriptions**: describe the verification that
   will be recorded; do not use auto-closing keywords for live-dependent work.

## Exception record: temporary main ruleset disable (2026-12-22)

Two R2 fix PRs (#1248 and #1241) were merged after review/owner decision while
the self-hosted R2/R3 quorum variables were not yet configured:

- **Actor/date:** `ralf003`, 2026-12-22 (UTC).
- **Temporary action:** main ruleset `27826412` was set to `enforcement:
  disabled` only around the squash merges, then restored to `active`.
- **Invariant check:** after restore, `name`, `target`, `enforcement`,
  `conditions`, `rules`, and `bypass_actors` matched the saved pre-change
  ruleset JSON; `bypass_actors` remained `[]` and required checks unchanged.
- **Merge commits:** #1248 -> `4edf3307`; #1241 -> `c82f6228`.
- **Reason:** self-hosted `verdict.yml` lacked per-PR reviewer-attestation
  collection and the repository had no signed seat registry/quorum variables;
  R2 PRs could not obtain the required `change-harness/verdict` check.
- **Risk/exception owner:** repository owner; recorded here as a one-time
  temporary exception, NOT precedent for routine admin bypass.
- **Follow-up requirement:** implement the self-hosted reviewer-evidence ->
  verdict artifact chain and quorum configuration diagnostics; verify R2/R3 PRs
  pass with the active ruleset before any further code release. Keep merged
  issues open until their post-merge/live verification is recorded.

## Exception record: PR #1261 quorum-pipeline bootstrap merge (2026-12-22)

The self-hosted quorum implementation itself was merged during the bootstrap
window before its trust inputs could exist:

- **PR/head:** #1261 (`feat/self-hosted-quorum-pipeline`), head `7f883565` on
  `main`; merge commit for the PR was recorded at `2026-12-22T15:50:32Z`.
- **Observed governance state:** merged by `ralf003`; PR rollup had no
  `change-harness/verdict` check and no GitHub reviews at merge/audit time.
  The PR changed C0 files (`.github/workflows/verdict.yml`,
  `.github/workflows/reviewer-evidence.yml`,
  `.github/workflows/change-harness-enforce.yml`, `scripts/check_trust_policy.py`,
  `root/gates.lock`) and required a C0/root-approval path.
- **Reason for one-time exception:** `verdict.yml` could not obtain R2/R3
  quorum inputs until this pipeline and its bootstrap diagnostics existed;
  merging it unblocked configuration tooling (`ch quorum check`, UI status)
  and the shared reviewer-attestation collector.
- **Follow-up requirement:** complete the root-signed seat registry, quorum
  policy, per-seat public keys and GitHub variables, then verify the next R2
  PR passes with the active ruleset and `bypass_actors=[]`. This is a
  historical bootstrap exception, not precedent for routine admin merging;
  future C0 changes require root approval or an explicit documented owner
  exception.

## C0 approval freshness when main moves

A C0 root-approval artifact authorizes an exact base tree, head SHA, and merge
result; it is intentionally not reusable after an unrelated PR advances `main`.
When main moves:

1. Rebase the C0 PR onto the new `main` tip (or update it through the merge
   queue once queue/revalidation semantics are supported), then re-run required
   checks and reviewer evidence for the new head.
2. Regenerate and re-sign the root-approval document for the new base/head/tree
   (`ch root approve <PR>`), and upload the new artifact.
3. Re-trigger verdict/enforce; a stale approval or old base tree must fail
   closed, not be silently rewritten.

Operationally, run C0 approvals during a quiet-main window and merge the C0 PR
before unrelated PRs land. If an approval fails with merge-tree prediction or a
strict-behind rejection, treat it as **stale C0 approval: rebase + re-approve**,
not as a transient CI failure. C0 cannot rely on a merge queue to freeze base or
reuse an old root signature; until queue-aware revalidation is implemented, the
supported state transition is rebase followed by a fresh root ceremony.
## Exception record: PR #1310 single-owner new deployment root bootstrap (2026-12-30)

- **PR/head:** #1310 (`feat/root-local-rotation-20261225`), rebased onto
  `main`; root fingerprint `b3:02:ee:ef:2f:e1:d3:46:ba:db:4d:25:40:46:21:52:1c:db:f2:7b:53:e6:60:1d:43:88:29:48:b0:96:eb:8e`,
  key id `root-local-20261225` (generated by the local UI and stored outside
  the repository).
- **Observed governance state:** the previous solo root `root-2026-01`
  (`c6:6f:23:29:34:d0:b9:a9:d7:45:0e:e7:0e:90:95:14:94:18:44:f9:b0:fc:b7:48:57:49:c3:50:7d:60:a3:75`)
  is lost; its private key is unavailable, so a normal old-root approval for
  the root change cannot be produced. The deployment uses the ADR 0053
  `single-owner` profile, not `multi-custodian` 2-of-3.
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge PR #1310 (new single-owner
  deployment root plus reviewer seat registry/roster/quorum public artifacts),
  then restores the ruleset with `bypass_actors=[]`. No multi-party root
  continuity or Standard/Regulated claim is made; the old deployment root is
  retired and this is a new deployment root risk acceptance.
- **Follow-up requirement:** configure the six quorum/reviewer repository
  variables and `reviewer-attestations` secrets, verify `ch quorum check
  --github`, and require subsequent C0 changes to use the new root approval
  path under the active ruleset. This is a historical bootstrap exception,
  not precedent for routine admin merging.
## Exception record: PR #1331 reviewer signer bootstrap (2026-12-30)

- **PR/head:** #1331 (`feat/root-key-ui-approval-monitor`), R2 UI/CLI and
  reviewer signer fixes only; no root/gate pin changes.
- **Observed governance state:** after PR #1310 installed the single-owner root
  and seat registry, the reviewer-evidence jobs failed because the shipped
  cosign signer used `--output-signature` (rejected by cosign 3.1.6); all
  review jobs therefore failed before producing attestations, so no R2 PR could
  satisfy `change-harness/verdict`.
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge PR #1331 with the cosign bundle
  signing fix and UI improvements, then restores the ruleset with
  `bypass_actors=[]`. This is an infrastructure bootstrap exception, not
  precedent for routine admin merging.
- **Follow-up requirement:** verify the next R2 PR passes reviewer-evidence and
  verdict with the active ruleset; retain the provider/CLI alignment and
  cosign v3 bundle regression coverage.
## Exception record: verdict HARNESS path bootstrap (2026-12-30)

- **PR:** workflow-only fix adding `HARNESS: "."` to the `Resolve admission quorum
  inputs` step of `.github/workflows/verdict.yml` and updating the workflow pin.
- **Observed governance state:** the verdict step invoked
  `/scripts/check_admission_inputs.py` because `HARNESS` was unset, so every
  R1/R2 verdict failed before reviewing valid attestations; a PR fixing the
  verdict workflow cannot obtain a verdict from the broken workflow itself.
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge this one-line workflow path fix,
  then restores the ruleset with `bypass_actors=[]`. This restores the
  normal reviewer/verdict gate for subsequent PRs.
## Exception record: verdict verifier cosign bootstrap (2026-12-30)

- **PR:** workflow-only fix passing `--cosign /tmp/cosign` to
  `scripts/trusted_evidence.py` in the verdict verify job and aligning the
  merge-job rejection test with the current `needs.verify.result != 'skipped'`
  guard; pin updated.
- **Observed governance state:** the verify job installs cosign at
  `/tmp/cosign` but `trusted_evidence.py` defaulted to `cosign` on PATH, so
  every R1/R2 verdict failed closed with `verification report signature
  verification failed: cosign is not available`; the broken workflow again
  cannot self-verify its own fix.
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge this verifier/bootstrap fix, then
  restores the ruleset with `bypass_actors=[]`. Normal R1/R2 verdicts then run
  with the installed cosign path and the reviewer/evidence gate.
## Exception record: reviewer request binding bootstrap (2026-12-30)

- **PR:** workflow-only update to `.github/workflows/reviewer-evidence.yml`
  aligning the self-hosted prepare job with the reviewer template: canonical
  policy digest and `subject_evidence.py` `evidence_bundle_digest` in the
  reviewer request; pin updated.
- **Observed governance state:** self-hosted reviewer attestations carried a
  raw policy-file digest and null evidence binding, while admission_gate
  expects the canonical policy digest and subject evidence bundle digest, so
  R1 verdicts rejected every seat with `BINDING_MISMATCH` despite valid
  reviewer signatures.
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge this request-binding bootstrap
  fix, then restores the ruleset with `bypass_actors=[]`. Normal R1/R2
  reviewer evidence and verdict then bind to the same canonical subject.
## Exception record: verdict canonical policy digest bootstrap (2026-12-30)

- **PR:** workflow-only fix computing the verdict `POLICY_DIGEST` with
  `load_policy(...)` + `digest(...)` like `trusted_evidence.py` and the
  reviewer template, instead of raw-file `sha256sum`; pin updated.
- **Observed governance state:** reviewer attestations and `trusted_evidence`
  use the canonical policy digest, while verdict's `check_admission_inputs`
  step passed the raw policy-file digest, causing all reviewer attestations to
  fail `BINDING_MISMATCH`.
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge this digest-alignment bootstrap
  fix, then restores the ruleset with `bypass_actors=[]`.
## Exception record: PR #1355 reviewer-diff classification and provider alignment bootstrap (2026-12-31)

- **PR:** classify `scripts/reviewer_diff.py` in the R2 gate allowlist (restoring
  `main` CI and release-acceptance checks), add WorkBuddy CLI setup to the
  adversarial reviewer job, and update gate pins.
- **Observed governance state:** main `df12a71` (PR #1355) added the new
  reviewer diff helper without script classification, failing 8 main CI
  contract/release tests; the workflow update also needs a gate-pin update and
  cannot pass the C0 workflow itself. The provider variables were temporarily
  crossed to match the old single-CLI workflow; after this change they can be
  restored to seat metadata (`primary=kilo-cloud`, `adversarial=workbuddy-code-cli`).
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge this main-CI and reviewer-provider
  alignment fix, then restores the ruleset with `bypass_actors=[]`.
## Exception record: admission extra registered reviewer routing bootstrap (2026-12-31)

- **PR:** allow valid attestations from registered available reviewers beyond
  the deterministic routed subset (needed for three-seat R2/R3 workflows where
  any two seats reach quorum), and update the gate pin.
- **Observed governance state:** with three registered seats and a required
  quorum of two, a PR where the deterministic first two seats are not both
  approving was rejected with `quorum accepted principals outside the routed
  role plan` even when two valid independent registered seats approved
  (observed on PR #1340/R2); all-three-approved PRs had the same defect.
  The pin update also touches C0 paths, blocking self-verification.
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge this quorum-routing fix, then
  restores the ruleset with `bypass_actors=[]`. Subsequent PRs use normal
  reviewer/verdict gates.
## Exception record: verdict static phase bootstrap (2026-12-31)

- **PR:** workflow-only fix reporting the `static` phase (`compileall`, already
  produced by the required `ci / test` job) in the verdict verification report;
  workflow pin updated.
- **Observed governance state:** shipped profile requires `static` for R2/R3,
  but verdict's verification_report invocation only passed trusted tests and
  docs were externally satisfied; every R2/R3 PR therefore failed closed with
  `verification report is missing phase result: static` despite required CI
  green (observed on PR #1340).
- **One-time bootstrap action:** repository owner `ralf003` authorizes a
  temporary main-ruleset pause only to merge this workflow report wiring fix,
  then restores the ruleset with `bypass_actors=[]`.
