# ADR 0013: The C0 approval path — one signed file, two read sites, zero new capabilities

> **Current-state note (2026-12-11):** signature scope, nonce replay, `c0_paths_digest`, schema reader, epoch source, and sidecar naming still differ from the accepted path. v0.2 candidate-tree work is partial; do not treat the runbook as complete.
>
> **2026-12-12 amendment:** the canonical C0 model rejects C0 standing grants.
> C0-scoped is a policy/schema scope, not a delegated C0 route. C0-C and C0-S
> both require a per-change root threshold plus two C0-scoped seats.

- **Status:** Accepted, 2026-11-28; implemented by PR #378 on main (`ec2036a`). **ADR 0040 (2026-12-09):** accepted but unexercised in the reference repo (ADR 0037). The design below is the third revision.
- **Classification of this change:** R3 (`docs/adr/**` plus `docs/adr/README.md`), **not C0**.
- **Supersedes:** PR #367 draft of this file. That draft specified a new document
  schema, a new ref, a new serializer, and a new download step in the verdict
  workflow. This revision supersedes it because the schema it invented already
  existed, unpinned but settled, in `spec/admission/schemas/root-approval.schema.json`.
- **Baseline:** every claim below was measured against `main` at
  `708c6c6` (`fix(ratchet): restore zero-tolerance no-assert rule after #361 (#363)`),
  synced 2026-11-28. Line numbers refer to that tree.

## The question

The root private key is offline. ADR 0002 forbids an agent from self-authorizing
C0. Given those two constraints, what is the exact, auditable, checkable thing
the owner does tonight to approve one C0 change?

This ADR answers with a file, two read sites, and a command list. It does not
propose a new mechanism, because the mechanism is already specified and already
half-wired.

## What is actually broken

Only one statement is broken, and it is three lines long.
`src/change_harness/verify.py:461-462`:

```python
if permit.get("risk_class") == "C0":
    errors.append("C0 change requires root approval")
```

That is inside `verify_documents()` (`verify.py:323`). There is no branch, no
lookup, no artifact parameter. **A correct root approval produces the identical
error string as the absence of one.** This line has been there unchanged since
the file was created (`f5eac29`), so this is not a regression — it is a stub
that was never replaced with the check the design documents describe.

`spec/README.md` already says so plainly, for `root-approval.schema.json`:

> "Not implemented. `src/change_harness/verify.py` fails closed with
> `C0 change requires root approval` but does not read a root-approval document."

The PR #367 draft argued the whole mechanism was missing. That is wrong on the
facts. What is missing is one function body and one `--root-approval` argument.

## What already exists (verified, not assumed)

| Piece | Where | State |
|---|---|---|
| Approval document schema | `spec/admission/schemas/root-approval.schema.json` | Complete, `additionalProperties: false`, 13 required fields |
| Schema is a pinned gate artifact | `root/gates.lock` `schemas.root-approval` = `sha256:ea8ccd57… | Verified: equals CRLF-normalized `sha256(spec/admission/schemas/root-approval.schema.json)` |
| Schema is enforced | `scripts/check_trust_policy.py:344` maps `root-approval` into `schema_pins` | Every CI run compares the pin to the file |
| Root public key is pinned by digest | `root/gates.lock` `schemas.public-key` = `sha256:65b3f18b… | Verified: equals `sha256(root/trustees.public.pem)` |
| Root key identity | `root/trustees.yaml`: `key_id: root-2026-01`, `key_custody: offline-encrypted-file`, `roles: [root, c0-approver, …` | Present |
| Root fingerprint double-pinned | `root/trust-policy.json:root_fingerprint`, cross-checked against `trustees.yaml` by `check_trust_policy.py` (`root-fingerprint` check) | Present |
| Offline signing helper | `ch root sign` / `ch root verify` (**PR #365, not on main**) | Implemented; `verify_root_document()` exists in that branch |
| Digest primitive the gate already trusts | `verify.digest()`, `sha256:`-prefixed, canonical JSON | Used by every other binding in the pipeline |

So the trust anchor is not missing. `gates.lock` pins the root PEM by digest,
`trust-policy.json` pins the root fingerprint, and `gates.lock` pins the
approval schema. The verifier can learn the root key **without ever reading a
key from the approval document itself**. That is the property that makes this
safe, and it is already in place.

The PR #367 draft's "Known gap" about `root/gates.lock` pinning "only
`trust/trustees.public.pem` as a path" is **incorrect**: `schemas.public-key` is a
content digest of that file, re-checked on every CI run.

## Decision

### 1. The approval is `spec/admission/schemas/root-approval.schema.json`, unchanged

Do not invent `change-approval/v0.1`. The existing schema is pinned, it is
enforced, and it has exactly the right fields:

```json
{
  "schema": "change-harness/root-approval/v0.1",
  "repo": "Agentic-Harness-Stack/change-harness",
  "base_sha": "<40-hex>",
  "head_sha": "<40-hex>",
  "result_tree_sha": "<40-hex>",
  "c0_paths_digest": "sha256:<64-hex>",
  "policy_digest": "sha256:<64-hex>",
  "epoch": 1,
  "nonce": "<16+ chars, random>",
  "approved_at": "2026-11-28T03:00:00Z",
  "expires_at": "2026-11-29T03:00:00Z",
  "root_key_id": "root-2026-01",
  "signature": {"alg": "cosign-ecdsa-sha2-384", "sig": "<opaque>"}
}
```

> ADR 0045 target note: `result_tree_sha` here must be the candidate/landing
> tree for a merge-queue landing, not merely the PR head tree. The current direct
> path uses the PR head tree, where the two coincide; an approval that binds only
> the head must not be represented as an exact landing authorization.

What each field stops:

| Field | Abuse it blocks |
|---|---|
| `repo`, `base_sha`, `head_sha` | Move the approval to another repository or another commit |
| `result_tree_sha` | Approve a branch tip, then merge a different tree of the same commit through a merge queue |
| `c0_paths_digest` | Approve a C0 set, then edit the C0 list inside the same approval window |
| `policy_digest` | Approve under one policy and consume under another |
| `epoch` | Reuse an approval after revocation bumped `root/revocations.json:epoch` (currently `0`) |
| `root_key_id` | Present a signature from a key that is not the pinned trustee |
| `nonce` + `expires_at` | Replay the same approval in a second run |
| `approved_at` | Backdate an approval to look like it predates a change |

`signature.alg` is a free string in the schema; the verifier treats it as an
assertion by the signer and does **not** dispatch on it. The authoritative
binding is the cosign signature verified against the PEM that `gates.lock`
pins. If `alg` disagrees with what cosign actually reports, verification fails — it never falls back to "trust the label".

Two normatively defined digests, both recomputed by the verifier and never taken
from the approval:

```text
c0_paths_digest(policy) = digest(policy["c0"])                    # verify.digest, canonical JSON
policy_digest       = digest(json.load(base_tree/policies/change-harness.policy.json))
```

`base_sha` is the merge-base of the PR branch with `main`, **not** `main`'s tip.
This matters in production: recomputation reads `policies/change-harness.policy.json`
and the C0 list from the base tree, so a PR that approves itself against a tip
that moved in the same second still fails closed.

### 2. Two files, in the private artifact, not in the PR

An approval is a pair, and both halves must travel together:

```text
root-approval.json          # the document above
root-approval.json.bundle   # ch root sign sidecar (PR #365 envelope)
```

`ch root sign`'s envelope binds exact bytes by digest, so a modified document
fails without cosign:

```json
{"schema": "change-harness/root-signature/v0.1",
 "document": "root-approval.json",
 "key_id": "root-2026-01",
 "fingerprint": "sha256:<sha256 of the document bytes>",
 "signature": "<cosign signature over those bytes>"}
```

The pair is uploaded as a **workflow-private artifact on the owner's own run**, or
carried locally. It is never committed to the PR branch. Reasons:

- A file in the PR tree is a file an agent can write. An approval that an
  agent can produce is not an approval.
- The verdict job already runs `trusted_evidence.py` and consumes a permit inside
  `workflow_run`. The approval has to be readable at exactly that moment against
  the `head_sha` the job itself fetched — not the one the submitter claims.
- Uploading to a workflow-private artifact keeps the approval out of git history,
  which keeps it out of any branch an agent can read or tamper with.

### 3. The verifier gains one argument and one function

`verify_documents()` keeps its current signature plus one keyword:

```python
def verify_documents(
    bundle, permit, now=None, live_bindings=None,
    expected_workflow_path=".github/workflows/verdict.yml",
    *, root_approval: dict | None = None,      # parsed document
    root_approval_bundle: dict | None = None,  # parsed sidecar
    root_cosign_verifier=None,                 # injected cosign port
    root_key_id: str | None = None,            # from trustees.yaml
) -> list[str]:
```

The C0 branch replaces lines 461-462:

```python
if permit.get("risk_class") == "C0":
    errors.extend(_c0_approval_errors(...))
```

`_c0_approval_errors()` is a pure function over its inputs, and every failure
appends to the **same unchanged string** `"C0 change requires root approval"` so
that the existing failure message, the existing test, and the existing CI comment
text all keep working. It additionally returns specific reasons in the
inspection report, so a red PR says *why*.

The checks, in order, all deterministic:

1. Document parses; the schema is validated by `jsonschema` against
   `spec/admission/schemas/root-approval.schema.json`, read from the **base tree** (which
   `gates.lock` has already pinned by digest through `check_trust_policy.py`).
   Unknown fields reject because the schema says `additionalProperties: false`.
2. `repo`, `base_sha`, `head_sha`, `result_tree_sha` equal the permit's
   `repo`/`base_sha`/`head_sha`/`result_tree_sha`.
3. `policy_digest` equals `digest(policy from base tree)`; `c0_paths_digest` equals
   `digest(policy["c0"])` from the same tree.
4. `root_key_id` equals the trustee's `key_id`; `signature` verifies with cosign
   against `root/trustees.public.pem`, whose digest is `gates.lock`
   `schemas.public-key` (already enforced by `check_trust_policy.py` on every run).
   A missing cosign, a missing PEM, or a digest mismatch is `unavailable` → error.
5. The sidecar's `fingerprint` equals `sha256(document bytes)`, `key_id` equals the
   document's `root_key_id`, and the cosign signature over the document bytes
   verifies under the same PEM.
6. `epoch` equals `root/revocations.json:epoch`. If the epoch moved, the approval
   is stale — fail closed, re-sign.
7. `approved_at <= now < expires_at`, and the TTL is at most 72 h.

The nonce is recorded in the verdict report and in the signed report's digest
chain (`report.json`, which is what the App publishes). There is no durable
nonce store; replay within the TTL is blocked by `head_sha` being immutable for
one approved change plus the owner deleting the approval artifact after merge.
That is recorded below as a known gap, not claimed as done.

### 4. Wiring, in four places, one of which is a bug fix

**a) `verdict.yml` `Recompute trusted evidence` — this is the load-bearing fix.**

Because `verify_documents` refuses every C0 permit, the C0 path in CI has never
produced a permit. Three steps in `verdict.yml` skip C0 outright:

```yaml
# verdict.yml:306, plus the `if:` forms at :135, :195, :283, :402
if [ "$RISK" != "R0" ] && [ "$RISK" != "C0" ]; then
```

The C0 branch does not run `trusted_evidence.py` with a verification report. So
for a C0 change, `permit_issue.py` reaches
`scripts/permit_issue.py:64` (`"{risk} change requires a verification report"`)
and dies. `verify_documents` at lines 461-462 is never reached because there is
no permit to verify.

**Measured:** `ci_evidence.py` run on a green C0 change against a `verify.py`
one-line edit produced `verdict: PASS`, `risk_class: C0`, `gate_verdict: PASS`,
and — on `main` — **no `policy_block` key at all**, because #364 is not merged.
The bundle is green and the block is invisible until three jobs later.

So the wiring order is: fix `trusted_evidence.py` / `verdict.yml` so C0 reaches
`permit_issue.py`, *then* the verifier check.

**b) `verdict.yml` `Sign, consume, verify`.** Add `--root-approval <path>` to the
`ch verify` and `ch consume` invocations, plus the approval path as a job
artifact download. The verifier reads it only for `risk_class == "C0"`.

**c) `cli.py`.** Add `--root-approval` and `--root-approval-bundle` to `verify` and
`consume` (three `add_argument` lines each), and pass them through.

**d) `change-harness-enforce.yml`.** The enforce workflow is the consumer
variant; it repeats the same skips. It needs the same two arguments wherever it
calls `ch verify` / `ch consume` on a C0 change.

### 5. Minimal implementation

| File | Change | Size |
|---|---|---|
| `src/change_harness/verify.py` | Replace 2 lines with `errors.extend(_c0_approval_errors(...))`; add `_c0_approval_errors` and imports | +110 |
| `src/change_harness/cli/main.py` | 2 args × 2 subcommands, 1 pass-through | +10 |
| `src/change_harness/root_approval.py` (new) | Schema load, digest recompute, cosign port wrapper | +90 |
| `scripts/build_root_approval.py` (new) | Reads git, writes the document, refuses if `HEAD != PR tip` | +70 |
| `.github/workflows/verdict.yml` | C0 branch in `Recompute trusted evidence`; artifact download; `--root-approval` | +15 |
| `.github/workflows/change-harness-enforce.yml` | Same | +8 |
| `tests/test_verify.py` | Amend `test_c0_requires_root_approval`; add 6 vectors | +120 |
| `root/gates.lock` | `verifier_digest` re-pinned, `gate_scripts_digest` re-pinned via `tools/live_pins.py` | 2 values |

That is six files, roughly 420 lines, two of them new scripts. `ch root sign` and
`ch root verify` (PR #365) supply the offline signing half; this ADR does not
depend on their internal names, only on the envelope schema they emit, which is
already frozen in that PR and pinned by `parse_bundle`'s `expected` set.

### 6. The owner's commands, tonight, for one PR

Everything runs on the owner's own machine, against the PR branch, with the
offline key on a removable medium. Cosign must be installed; the repo's CI
installs it but the owner's Windows box does not have it in `PATH` today.

```powershell
$env:HTTPS_PROXY="http://127.0.0.1:9676"; $env:HTTP_PROXY="http://127.0.0.1:9676"
cd D:\project\change-harness
git fetch origin --prune

# 1. Work from the exact PR head, in a disposable worktree (never on main).
#    Fetch the PR head as a real ref; `origin/pull/N/head` does not exist by default.
$PR = 364
git fetch origin "refs/pull/$PR/head:refs/remotes/pr/$PR"
git worktree add --detach D:\project\approve\pr364 "refs/remotes/pr/$PR"
cd D:\project\approve\pr364
$HEAD = git rev-parse HEAD
$BASE = git merge-base HEAD origin/main
if ("$HEAD" -ne (git rev-parse "refs/remotes/pr/$PR")) { throw "head moved" }

# 2. Build the unsigned document (reads git; refuses if HEAD moved)
python scripts\build_root_approval.py `
  --repo Agentic-Harness-Stack/change-harness `
  --base $BASE --head $HEAD `
  --base-repo ..\change-harness `
  --gates root/gates.lock `
  --revocations root/revocations.json `
  --key-id root-2026-01 `
  --ttl 86400 `
  --out D:\project\approve\pr364\root-approval.json

# 3. Inspect by eye. This is the only human judgment in the whole flow.
Get-Content D:\project\approve\pr364\root-approval.json

# 4. Sign offline (interactive confirmation; cosign handles the key)
python -m change_harness.cli root sign `
  --document D:\project\approve\pr364\root-approval.json `
  --key D:\secure\offline\change-harness-root-2026.pem `
  --key-id root-2026-01
# writes root-approval.json.bundle

# 5. Verify locally before anyone uses it
python -m change_harness.cli root verify `
  --document D:\project\approve\pr364\root-approval.json `
  --bundle D:\project\approve\pr364\root-approval.json.bundle `
  --public-key root/trustees.public.pem
# must print verdict "ok", exit 0

# 6. Attach. Either (a) upload the pair as an artifact on a manual run of
#    verdict.yml, or (b) place both files in the PR's approval artifact.
#    There is no ref, no commit, no branch write.
```

Step 6 has two supported forms and the ADR picks one: **upload both files to the
`root-approval` artifact of the verdict run for that PR.** The run's `head_sha`
must equal the document's `head_sha`; the job refuses otherwise. The alternative
in the superseded draft — a `refs/heads/change-approval/<pr>` branch — is
rejected because it is a new ref namespace, a new ruleset, a new drift check,
and a new place for an agent with branch-write rights to place bytes.

After merge, the owner deletes the artifact. A stale artifact for a moved head
fails closed on `head_sha`, so deletion is hygiene, not a security control.

#### Addendum, 2026-11-28: how the pair actually gets uploaded (this ADR, amended)

§ 6 step 6 described the destination and left the transport unstated, so the
verdict job could download a `root-approval` artifact that nothing produced.
That is now closed, with **option A**: the owner starts `verdict.yml` itself
with `workflow_dispatch` and passes the pair in that run's inputs.

**Why A, and not the `refs/heads/change-approval/<pr>` branch (option B).**

| Constraint | A (dispatch + artifact) | B (approval ref) |
|---|---|---|
| New branch-write surface for an agent | none; the write is a dispatch, and the value is verified anyway | a new ref namespace, and the first place an agent with branch-write rights could try to place bytes |
| New workflow file | none — the trigger is added to `verdict.yml` | none, but the ref needs a protection rule, a drift job, and a cleanup job |
| Gate digest surface | one existing file (`GATE_WORKFLOW_FILES` already hashes `verdict.yml`) | new rule + new job = more pinned surface |
| Who reads the bytes | the same workflow that consumes them, by the name § 4 b) already specified | a second reader, over `git show` |
| Failure mode | the dispatch itself | silent drift between ref content and PR head |

The deciding fact is the first row. ADR 0013 § 2 says an approval an agent can
produce is not an approval. A branch is the one place every agent with push
rights can already produce bytes; the dispatch is not. A dispatched run is
scoped to its own run id, so the artifact cannot leak into a `workflow_run`
execution, and the bytes still have to verify under the pinned root key against
the PR's live `base`/`head`/`result_tree_sha` — exactly as if they had never
been uploaded.

**The pieces.**

| Piece | Where | What it does |
|---|---|---|
| `on.workflow_dispatch` with `pr`, `root_approval_b64`, `root_approval_bundle_b64` | `.github/workflows/verdict.yml` | the only entry point for the pair |
| `jobs.root-approval-upload` | `.github/workflows/verdict.yml` | decodes both files, shape-checks them, uploads one artifact named `root-approval`. No secrets, no verifier, `permissions: contents: read` |
| `root_approval_upload` module | `src/change_harness/root_approval_upload.py` | shape-checks the pair and builds the dispatch request, with the transport injected |
| `ch root upload-approval` | `src/change_harness/cli/main.py` | one `gh api` POST; `--print-plan` shows the request without sending it |
| C0 download | `.github/workflows/change-harness-enforce.yml` | the consumer variant now downloads the same artifact; before this it passed `--root-approval` a directory it never populated, so a consumer C0 change could never pass |

The dispatched run is the upload only: `inspect`, `test`, `verify`, and `merge`
stay `workflow_run`-only jobs (`tests/test_root_approval_upload.py` asserts
that, and that the upload job holds no secret and runs no verifier). The
`concurrency` group separates the two event kinds, so a dispatch is never
cancelled by a fresh evidence run.

**Owner steps, for one PR.** Steps 1–5 of § 6 are unchanged. Step 6 becomes:

```powershell
$env:HTTPS_PROXY="http://127.0.0.1:9676"; $env:HTTP_PROXY="http://127.0.0.1:9676"
cd D:\project\change-harness

# 6a. (optional) Inspect the request. Writes nothing, calls nothing.
python -m change_harness.cli root upload-approval `
  --document D:\project\approve\pr364\root-approval.json `
  --bundle   D:\project\approve\pr364\root-approval.json.bundle `
  --pr 364 `
  --repo Agentic-Harness-Stack/change-harness `
  --print-plan

# 6b. Send it. Requires `gh auth status` to be green for this repository.
python -m change_harness.cli root upload-approval `
  --document D:\project\approve\pr364\root-approval.json `
  --bundle   D:\project\approve\pr364\root-approval.json.bundle `
  --pr 364 `
  --repo Agentic-Harness-Stack/change-harness

# 6c. Confirm the run went green and produced the artifact.
gh run list --workflow verdict.yml --limit 3
gh run view <run-id> --json conclusion,event
gh run view <run-id> --log                 # must print `head_sha=<40 hex>`
```

Then push a new commit to the PR (or re-run `evidence`) so a `workflow_run`
fires; the verdict download picks the pair by name from the dispatched run.
Without `--print-plan` and without `gh` on `PATH`, the command refuses instead
of silently skipping — the approval does not exist until the run is green.

A mistake in step 6 is recoverable and cheap: re-dispatch with a corrected
document. Every wrong field (`head_sha`, `result_tree_sha`, `epoch`, digest,
signature) is the same fail-closed error, and a new dispatch cannot widen
anything the verifier would not have allowed.

**How much room is in the dispatch (measured, not estimated).** The pair travels
base64'd inside `workflow_dispatch.inputs`. A real approval built by
`scripts/build_root_approval.py` and signed by `ch root sign` is 734 bytes for
the document and 242 for the sidecar; base64'd that is 980 + 324 characters, and
the whole request body (one `ref` plus three inputs) is 1416 bytes. GitHub caps a
request body at 64 KiB, so the headroom is **64120 bytes (97.8%)**. The pair is
92% of the body, so the ceiling is the approval itself: it would have to reach
~89 KiB, about 120x this one, before the channel is the limit. No mechanism
change is needed; the margin is recorded so a future field cannot consume it
unnoticed.

**What a green upload means.** It means the pair was saved for this PR, its PR
number was written beside it, and its `head_sha` matched the PR's live head at
that moment. It does **not** mean the change is approved. The job's run summary
says exactly that, so a green upload cannot be read as a verdict.

**Covered by tests, not by this paragraph.**
`tests/test_root_approval_upload.py` runs the real CLI, replays the workflow's
decode on the captured payload, and then calls the real
`verify_documents` with the delivered files: the pair passes, no pair fails with
the unchanged `C0 change requires root approval`, and one flipped `head_sha`
character fails with that same string plus the specific reason. Two mutations
of that test (verify ignores the uploaded document; the negative case flips
`result_tree_sha`) each turn it red, so the green result is produced by the
uploaded bytes and not by the fixture.

### 7. Failure modes, stated

| Failure | Result |
|---|---|
| Owner loses the key | The approval path is unusable. No agent gains authority. Recovery is the ADR 0002 ceremony: re-key, bump `revocations.json:epoch`, re-sign trust policy and gates. Every approving artifact is invalidated by the epoch bump. **The loss is recoverable by ceremony, not by bypass.** |
| Owner approved the wrong head | Re-sign against the new head. The old document fails on `head_sha`. Nothing to "revoke" — approvals are single-use by construction. |
| Owner approved the wrong file set | `result_tree_sha` and `c0_paths_digest` both fail. Re-sign. |
| Approval expires mid-queue | Re-sign (one command). TTL is a choice, default 24 h, max 72 h. |
| Revocation bumps epoch | Every approval fails on `epoch`. That is the intended blast radius: revoking a key must not leave approved changes queued. |
| cosign missing on the verify runner | `unavailable` → the same C0 error. Fails closed, never open. The detail now names the missing tool ("cosign is not on PATH") and a remedy (`--cosign <path>`), so "your machine lacks a tool" is not confused with "trust cannot be established". |
| Approval offered for one PR, verdict on another | Refused. The upload run writes `{"pr": N}` beside the pair and ships it in the artifact; the verdict run passes `--root-approval-pr $PR` and refuses a missing or different number. `head_sha`/`base_sha`/`result_tree_sha` are the second, independent line of defence. |
| Approval built before the PR moved | The upload reads the PR's live head and refuses before dispatch; the verdict run would also refuse on `head_sha`. |
| Approval present but bundle absent | Envelope missing → error. The pair is atomic. |
| The verifier's own bug lets a bad approval through | The approval is still bounded by `result_tree_sha` and `head_sha`. A malformed approval cannot broaden authority because the schema rejects unknown fields and the key is pinned upstream. |

One irreversible step in the whole flow: the owner's private key never leaves the
offline medium. `ch root sign` refuses to read it; cosign does the cryptography
in a subprocess and the module rejects any envelope field containing `PRIVATE`
or `BEGIN ` (`root_sign.py:_reject_private_material`). That is a real defense and
it is already tested.

## Classification correction: this ADR is R0, and the C0 PRs are two classes

**Measured, not inferred.** Running `policy.classify()` on `main@708c6c6`:

| Paths | Risk | `c0` |
|---|---|---|
| `docs/adr/0013-c0-change-approval-path.md` | **R0** | false |
| `docs/adr/0013-c0-change-approval-path.md` + `docs/adr/README.md` (this PR) | **R3** | false |
| `docs/**` not listed in `r0`/`r3` | R0 | false |
| `docs/status.md`, `docs/plan.json`, `docs/roadmap.md`, `docs/design/**` | R3 | false |
| `tests/**` | R1 | false |
| `src/change_harness/cli/main.py`, `forge.py` | **R2** | false |
| `src/change_harness/verify.py` | C0 | true |
| `src/change_harness/root_approval.py` (new module) | C0 | true |
| `scripts/**`, `.github/**`, `root/**`, `policies/**`, `pyproject.toml` | C0 | true |
| `Dockerfile` (unmatched) | C0 | true |

So the PR #367 draft's premise is wrong twice:

1. **This ADR is not C0.** The ADR file alone is R0 (`**/*.md` is in `r0`); the
   PR that also edits `docs/adr/README.md` classifies as **R3** (`docs/**` minus the
   `r0`-listed names), which needs a standing grant plus quorum, not a root
   approval. Neither is C0. It needs no root approval to merge — **provided the implementing PR is
   doc-only.** The policy floors a change at its worst path: adding any `scripts/`
   or `src/` helper to the same PR makes the whole change C0. Land the doc alone,
   then land the code. The draft's "Self-application"
   section claimed it was C0 and needed one signature; that is false and it is
   the reason the draft spent a whole section explaining a chicken-and-egg that
   does not exist. The fix: land this ADR like any other doc.
2. **The queue is not homogeneous.** `#365` (`feat/ch-root-sign-verify`) touches
   `src/change_harness/cli/main.py`, `root_sign.py` (new, matches `default_risk: C0`), and
   `.github/**` → C0. `#364` touches `scripts/ci_evidence.py` → C0. `#359` touches
   `.github/**` → C0. But `#367` is R0 and `#368`'s test-only slice is R1.

ADR 0002 draws a distinction the verifier does not implement, and this ADR keeps
that distinction:

- **C0-scoped** changes are a bounded C0 policy/schema scope. They require a
  per-change root threshold plus two C0-scoped seats; **no C0 standing grant**
  is accepted.
- **C0-critical** changes — `root/`, gate/verifier, signing keys, agent
  permissions, required checks — require the same per-change root threshold
  plus two C0-scoped seats and may never be self-authorized.

`verify_documents` today refuses *all* C0 with one string, so it conflates the
two. The verifier change in §3 accepts a root approval for every C0 class; it
does not introduce a standing-grant shortcut, because `authorize_c0` is not
wired into `verify_documents` at all and this ADR does not wire it. That keeps
the authority model at "one signed diff, one approval" and defers standing
grants to a separate, larger decision.

Keep `default_risk = C0`. It is the correct backstop for unmatched paths. The
problem was never the default; it was that a legitimate approval was
unrepresentable. Once §3 lands, the default is livable, and a later ADR can
reassess with data on what the default actually catches.

## Alternatives rejected

- **Root edits the policy to lower `default_risk`.** Rejected: it is a strictly
  weaker gate, it is itself C0, it requires re-deriving the C0 set, re-running
  parity (`policies/parity/cases.json`), and re-signing. It fixes the symptom by
  deleting the control.
- **An agent-signed approval.** Rejected by ADR 0002 and by construction: the
  verifying key is pinned offline. An agent-signed document verifies under nothing
  the gate trusts.
- **A standing grant covering all of `src/**` or all of `scripts/**`.** Rejected:
  `grants.authorize_c0` requires scoped `paths`, `forbidden_paths`, and an agent
  quorum — it is a different authority class. Using it to reach `verify.py` would
  be granting C0-critical by breadth, which is the thing ADR 0002 forbids.
- **An indefinite bypass list / ruleset bypass.** Rejected: no artifact, no
  expiry, unanswerable afterwards. "Did root approve this?" must be answerable
  from the repo's own event log.
- **Merging because "only the C0 check is red".** Rejected: that disables the
  gate rather than satisfying it.
- **The `refs/heads/change-approval/<pr>` branch from the superseded draft.**
  Rejected: new ref namespace, new ruleset, new drift job, and the first place an
  agent with branch-write rights could try to place bytes. The artifact path uses
  a mechanism the verdict job already owns.
- **A new `change-approval/v0.1` schema.** Rejected: `root-approval/v0.1` is
  already pinned in `gates.lock` and enforced by `check_trust_policy.py`. Adding a
  second schema means two contracts for one decision.

## Known gaps, stated

1. **No durable nonce store.** Replay inside the TTL is prevented by `head_sha`
   immutability and by deleting the approval artifact after merge. A second
   `workflow_run` for the same PR head can re-read a still-present approval. This
   is bounded (same change, same tree), but it is a gap, not a design.
   *Update:* the artifact now carries its PR number (`pr.json`), written by the
   upload run from `inputs.pr` and compared by the verdict run to the PR it is
   deciding, so a pair for PR A cannot be consumed while verifying PR B. That
   narrows this gap to "the same PR, the same head", which is the bounded case.
2. **`root-approval.schema.json` is the sole C0-critical schema not pinned in
   `trust-policy.json`.** `evidence` and `permit` public keys are double-pinned
   (policy + gates). The root approval's trust anchor is `gates.lock:schemas.public-key`
   only. Adding `root.public_key_digest` to `trust-policy.json` closes the asymmetry,
   but it requires re-signing the trust policy by root, which is itself the thing
   being approved. Do it in the same PR as §3.
3. **Cosign is not installed on the owner's Windows machine.** `ch root sign`
   requires it. Step 4 above is a hard prerequisite; install pinned cosign before
   signing.
4. **`scripts/ceremony/root_sign_grants.ps1` and `root_sign_policy.ps1` sign policy and
   grants, not approvals.** None of the existing PowerShell ceremony scripts
   produce a `root-approval` document; `build_root_approval.py` is genuinely new.
5. **No clap-free `build_root_approval.py` exists yet.** It is § 5's deliverable
   and is C0 itself.
6. **`verdict.yml` is UTF-16 LE.** Every `git show`/`sed`/`awk` pipeline over it
   on Windows produces mojibake or invalid re-encodings; edit it as UTF-16 and
   re-check with `tools/check_encoding.py`. This bites the implementation PR.

## Verification checklist for the implementing PR

Run all five on the final merged tree; each must pass:

```powershell
python tools\live_pins.py --root .           # exit 0, prints both digests
python tools\check_encoding.py               # exit 0
python -m unittest tests.test_verify         # includes the amended C0 vectors
python -m unittest discover -s gate\admission-tests   # invariants unchanged
python -m change_harness.cli verify --help   # shows --root-approval
```

And one end-to-end, on a green C0 change with a valid approval, in a scratch
worktree: `ci_evidence.py` → `permit_issue.py` → `ch verify` must exit 0, and with
the approval's `head_sha` changed by one character it must exit non-zero with
`"C0 change requires root approval"`. That pair of runs is the acceptance test for
this ADR.

## References

- `src/change_harness/verify.py:461-462` — the stub this ADR replaces
- `tests/test_verify.py::test_c0_requires_root_approval` — the behavior to preserve
- `spec/admission/schemas/root-approval.schema.json` — the document, unchanged
- `root/gates.lock` `schemas.root-approval` (`ea8ccd57…), `schemas.public-key` (`65b3f18b…)
- `root/trustees.yaml`, `root/trust-policy.json`, `root/revocations.json`
- `scripts/check_trust_policy.py:344` — schema pin enforcement
- `scripts/permit_issue.py:64` — the C0 permit dead end behind the workflow skip
- `src/change_harness/grants.py:39` (`authorize_c0`), `src/change_harness/admission.py:26` (`_ROOT_RISKS`)
- `.github/workflows/verdict.yml:306, :402` (and `:135, :195, :283`) — the C0 skips
- `docs/design/authority/c0-and-root.md` — the original root-approval design
- `docs/adr/0002-agent-native-authority.md` — C0-scoped vs C0-critical
- `docs/adr/0004-c0-minimization.md`, `0007-root-is-per-deployment.md`
- PR #365 — `ch root sign` / `ch root verify`
- PR #364 — makes the C0 block legible at evidence time (a prerequisite, not a substitute)
