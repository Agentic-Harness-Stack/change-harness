# ADR 0013: An executable per-change C0 approval path

## Status

Proposed on 2026-11-28. Documentation only: this ADR changes no code. It describes the
mechanism to be implemented, the verifier change it requires, and a classification
correction. None of those three slices is implemented by this document, and none of them
can be implemented without one root approval (see "Self-application").

## Context

Three facts, all measured against the tree in this repository:

1. `policies/change-harness.policy.json` sets `"default_risk": "C0"`, and the `c0`
   list is large. Any path that is not explicitly routed, and every gate-critical
   module, classifies as C0. There is no "avoid the C0 path" workaround: adding a new
   helper under `src/change_harness/`, touching `scripts/`, or editing a workflow is C0
   by default.
2. `verify_documents()` in `src/change_harness/verify.py` appends the error
   `"C0 change requires root approval"` whenever `permit["risk_class"] == "C0"`, with no
   condition and no artifact it could ever accept. The behavior is pinned by
   `tests/test_verify.py::test_c0_requires_root_approval`. The workflows repeat the same
   conclusion structurally: `verdict.yml` and `change-harness-enforce.yml` skipped every
   admission step for risk `C0` (`if: ... risk != 'R0' && risk != 'C0'`), so a C0 change
   could not even produce a verdict, let alone a merge.
3. Because of (1) and (2), every C0 PR is red on exactly one check and green on the
   rest. The open PRs at the time of writing (#359, #364, #365) are all in that state,
   including #364, whose purpose is to make the C0 failure legible. Tonight's queue
   (root policy, onboarding, status, the Zeren rehearsal) is entirely C0.

Root is offline: the private key behind `root/trustees.public.pem` lives on an offline
machine as a passphrase-encrypted file (`root/trustees.yaml`, `key_custody:
offline-encrypted-file`), and ADR 0002 forbids an agent from self-authorizing. Note the
anchor asymmetry that this creates: `root/gates.lock` already pins the *evidence* and
*permit* public keys by digest, but it pins only `root/trustees.public.pem` as a path
(and `root/trust-policy.json` pins the root *fingerprint*, not that PEM's digest). The
verifier today therefore has no key digest to check a root signature against; adding one
is part of this decision. That
constraint is not the problem to solve. The problem is that the verifier has no
representation of a legitimate root approval at all, so "root approved this" and
"nobody approved this" produce the same result. A correct C0 gate must be able to say
*no*, and it must also be able to say *yes* when the owner actually signed.

### What already exists and can be reused

- `ch root sign` / `ch root verify` (**PR #365 — not on `main` yet**) signs a JSON
  document with the offline root key on the operator's machine and writes a sidecar
  `<document>.bundle` (`schema: change-harness/root-signature/v0.1`) that binds the exact
  bytes by fingerprint. It refuses to sign non-JSON, refuses private material in the
  signature, requires interactive confirmation, and never reads the key itself: cosign
  does. As of this writing `git grep verify_root_document origin/main` returns nothing,
  so **every use of it below is contingent on #365 merging first**. This ADR does not
  depend on the function name or the module path; it depends on the envelope schema and
  on cosign verifying the bytes, both of which are what #365 implements.
- `CosignVerifier` (`src/change_harness/signature.py`) already verifies a cosign
  signature against a public key **pinned by digest** and fails closed when the key,
  the digest, or cosign is missing.
- `verify_documents()` already binds a bundle and a permit to the same
  `repo`/`change_id`/`base_sha`/`head_sha`/`tree_sha`/`policy_digest`/`contract_digest`.
- The CI context of a `workflow_run` already carries the PR number
  (`github.event.workflow_run.pull_requests[0].number`) and base/head SHAs.

No new cryptography, no new signer, and no new trust anchor is required. What is missing
is a *document* that root signs, a *field* that carries it, and a *check* that reads it.

## Decision

### 1. The approval artifact

A C0 approval is a root-signed JSON document, `change-approval.json`, produced by the
existing offline ceremony and shipped as `change-approval.json` plus
`change-approval.bundle` (the `ch root sign` sidecar). It is a pull-request artifact in
the strict sense: it is not committed to the branch it approves.

```json
{
  "schema": "change-harness/change-approval/v0.1",
  "repo": "Agentic-Harness-Stack/change-harness",
  "pr_number": 364,
  "base_sha": "<40-hex>",
  "head_sha": "<40-hex>",
  "risk_class": "C0",
  "files_digest": "sha256:<hex>",
  "c0_paths_digest": "sha256:<hex>",
  "policy_digest": "sha256:<hex>",
  "epoch": 1,
  "root_key_id": "root-2026-01",
  "approved_at": "2026-11-28T02:30:00Z",
  "expires_at": "2026-11-29T02:30:00Z",
  "nonce": "<16+ random hex>"
}
```

Every field exists to stop a specific abuse:

| Field | Abuses it blocks |
|---|---|
| `repo`, `base_sha`, `head_sha` | Moving the approval to another repository or another commit |
| `pr_number` | Replaying an approval in a second PR that happens to share SHAs (merge-queue candidates) |
| `files_digest` | A "digest of the ordered `(status, path, blob_sha)` triplets of the diff base→head". Signing a three-line docs change and then adding a `verify.py` edit under the same approval |
| `risk_class` | Downgrading the record of what was approved |
| `c0_paths_digest` | The approval silently covering a C0 set that was edited in the same PR |
| `policy_digest` | Approving under one policy version and consuming under another |
| `epoch` | Using an approval after revocation bumped the epoch (`epoch` here means the
  **revocation epoch** in `root/revocations.json`, not the `epoch` in `root/gates.lock` or
  `root/trust-policy.json`; see Known gaps 3) |
| `root_key_id` | Presenting a signature by a key that is not the pinned root key |
| `nonce` | Replay within the TTL window after the original run |
| `expires_at` | Approvals that outlive the change they cover |

`files_digest` is defined once, here, and the definition is normative:

```text
line(status, path_for_hash, blob_sha) = f"{status} {path_for_hash} {blob_sha}"
files_digest = sha256( "\n".join(sorted(lines)) + "\n" )
```

with `status ∈ {A,M,D,R}` and `blob_sha` the head-side git object id (`D` uses the
base-side id). `path_for_hash` is, for every status, **the head-side path**, except for
`D`, where it is the base-side path. For `R` the digest uses **only the head-side
(new) path**; the old path is recorded in the git-visible detail but does not enter the
hash. Sorting is Python `sorted()` on the assembled line strings (code-point order),
not on paths — both sides must use the same rule, and that rule is this one. The
verifier recomputes the value from the base and head trees it already checks out; it
never trusts a list supplied by the submitter.

The ADR ships three test vectors (A/M, D, and R) in the implementation PR; a vector that
does not reproduce byte-for-byte means the two sides disagree and the approval must
fail closed.

The document is produced by a small, typed serializer, not by hand-editing. The
serializer takes only the facts above, reads them from git (`merge-base`, `diff
--name-status -z`), and refuses to write if `head_sha` is not the tip of the PR branch.
This is the only new step in the ceremony; the signing itself is unchanged.

### 2. Where the approval lives

| Stage | Location | Who can write it |
|---|---|---|
| Owner signs | `~/approvals/<repo>/<pr>/change-approval.{json,bundle}` on the offline/owner machine | owner only |
| Attached | Committed by the owner to a dedicated ref `refs/heads/change-approval/<pr>`, which is created from `main` and never merged into `main` | owner only; agents hold no ref of that shape |
| Read by the gate | The `verdict.yml` run (triggered by `workflow_run`, never by the PR branch) resolves `refs/heads/change-approval/<pr_number>` from the API, downloads exactly `change-approval.json` and `change-approval.bundle`, and checks `git rev-parse refs/heads/change-approval/<pr>:change-approval.json` against the blob digest it fetched | read-only; both files are hashed before use |

The owner's exact steps, with the tooling that exists today plus the ceremony script this
ADR specifies:

```powershell
# 0. on the offline/owner machine, inside a checkout of the PR branch (not on the PR itself)
$PR = 364
$BASE = git merge-base origin/main (git rev-parse HEAD)   # one line: $BASE = (git merge-base origin/main (git rev-parse HEAD))
$HEAD = git rev-parse HEAD

# If the inline form above errors in Windows PowerShell 5.1, use this explicit form:
#   $MB = git merge-base origin/main $(git rev-parse HEAD)
#   $BASE = $MB
#   $HEAD = git rev-parse HEAD

# 1. build the approval body (serializer reads git itself; refuses if HEAD is not the branch tip)
python scripts/build_change_approval.py `
  --repo Agentic-Harness-Stack/change-harness --pr $PR `
  --base $BASE --head $HEAD `
  --policy policies/change-harness.policy.json `
  --gates root/gates.lock `
  --epoch 1 --ttl 86400 `
  --out $env:USERPROFILE\approvals\ch\364\change-approval.json

# 2. sign it with the offline root key (interactive, cosign only)
python -m change_harness.cli root sign `
  --document $env:USERPROFILE\approvals\ch\364\change-approval.json `
  --key-id root-2026-01 `
  --key D:\secure\offline\change-harness-root-2026.pem `
  --public-key root/trustees.public.pem

# 3. verify locally before moving the files
python -m change_harness.cli root verify `
  --document $env:USERPROFILE\approvals\ch\364\change-approval.json `
  --bundle $env:USERPROFILE\approvals\ch\364\change-approval.bundle `
  --public-key root/trustees.public.pem
# require: verdict ok (exit 0)

# 4. publish the signed pair to the approval ref (owner's own credential)
gh api -X POST repos/Agentic-Harness-Stack/change-harness/git/refs `
  -f ref=refs/heads/change-approval/364 -f sha=(git rev-parse origin/main)
python scripts/attach_change_approval.py `
  --repo Agentic-Harness-Stack/change-harness --pr $PR `
  --approval $env:USERPROFILE\approvals\ch\364

# 5. re-run the verdict workflow on the PR (owner can re-run the workflow_run by
#    pushing nothing; the approval ref is read at verify time, not at trigger time)
gh workflow run "change-harness-verify" -R Agentic-Harness-Stack/change-harness
```

`attach_change_approval.py` is a thin `gh api` wrapper: it `PUT`s the two blobs, creates
the tree containing them at top level, commits with message
`change-approval: <repo>#<pr> <head_sha>` and author = the owner's own GitHub identity, and
fast-forwards `refs/heads/change-approval/<pr>`. It refuses if the ref already carries a
*different* approval for the same PR (a re-approval must bump the PR or delete the ref
first), and it never touches `main`.

Why a ref and not a workflow artifact or a PR comment: an artifact must be produced by a
workflow, and a workflow that runs from the PR branch is exactly what `verdict.yml`
refuses to trust. A commit on `change-approval/<pr>` is created from `main` by an
owner-held credential, is auditable in the repository's event log, and carries the
GitHub author identity as an additional (non-authoritative) signal. It is never a required
check and is never merged.

The approval is read at verify time against `head_sha`; if the owner pushes to the PR after
signing, `head_sha` no longer matches and the approval fails closed. Re-signing is one
command.

The essential property: an agent that opens a PR cannot add a file to it that the
verdict job would read as an approval, and an approval cannot be produced without the
offline key.

### 3. Verifier change

Replace the unconditional line in `verify_documents()` with a conditional that fails
closed. The new logic, in order:

```text
if permit["risk_class"] != "C0":
    # unchanged path
elif not bundle.get("change_approval"):
    errors.append("C0 change requires root approval")          # unchanged message
else:
    errors.extend(change_approval_errors(bundle, permit, now=current, gates=...))
```

`change_approval_errors()` returns a non-empty list for every failure and `[]` only when
all of the following hold:

1. The approval body parses under `change-harness/change-approval/v0.1`; unknown fields
   reject (no smuggling).
2. `repo`, `base_sha`, `head_sha`, `risk_class`, `policy_digest` equal the permit's values.
3. `pr_number` equals the PR number carried by the run.
4. `c0_paths_digest` equals `digest(policy["c0"])` recomputed from the base-tree policy.
5. `files_digest` equals the value recomputed from the base and head trees.
6. `root_key_id` equals the `key_id` in `root/trustees.yaml`; the approval's signature
   verifies only under `root/trustees.public.pem`; and `sha256(root/trustees.public.pem)`
   equals a new `root_key_digest` that this ADR adds to `root/gates.lock` and to
   `root/trust-policy.json` (signed by root at that time). The verifier learns the key
   from the pinned digest, never from the approval.
7. The signature over `change-approval.json` verifies under that key, using the
   `change-harness/root-signature/v0.1` envelope: the `fingerprint` field of the
   envelope equals `sha256` of the approval bytes, and `root_sign.verify_root_document`
   returns verdict `ok` (not `mismatch`, not `unavailable`) with `known_key_ids` set to
   the trustee key id and its `cosign_verifier` bound to `root/trustees.public.pem`.
   Item 6 is what makes that PEM the right key. A missing bundle, missing cosign, a
   digest mismatch, or an untrusted `key_id` is an error, never a pass.
8. `epoch` equals the current epoch in `root/revocations.json`.
9. `approved_at <= now < expires_at`, TTL ≤ 72h, and `approved_at >= base_sha's commit
   time` (the approval cannot predate the change).
10. The nonce has not been consumed. There is no ledger for approvals today, so the nonce
    check is specified as: the verify job records `nonce` in the run's verdict report and
    the same run's OIDC-bound request id; replay protection within the TTL relies on
    `pr_number` + `head_sha` being immutable for one approval and on the owner deleting
    the `change-approval/<pr>` ref after merge. A durable nonce store is follow-up work,
    recorded here as a known gap rather than claimed as done.
11. The C0 change is still bound to the rest of the verdict: admission quorum,
    deterministic tests, verification report, and OIDC evidence all still must pass.
    The approval gates *who may admit*, never *what evidence is required*.

Items 1–10 are deterministic and content-free; none of them is a judgment call, and none
can be satisfied by an agent because the key is offline. This is the important design
property: **the verifier does not learn a new capability. It learns one pinned anchor
(the existing root public key) and one document shape.** Everything else is recomputation.

Consequences of the shape:

- There is no "C0 becomes R3" shortcut. R3 is a standing grant plus quorum; C0 is one
  signature bound to one PR. The two never merge: a standing grant cannot satisfy (7).
- There is no fail-open. Every failure mode, including "approval present but cosign not
  installed", ends in the unchanged error string, so the PR is red, not green.
- The single existing test is amended rather than deleted: `test_c0_requires_root_approval`
  keeps asserting the error when there is no approval, and a second test asserts a
  correctly bound approval passes and a single tampered field fails.

### 4. CI wiring

Two structural blocks remain after the verifier learns the approval, and both are
small:

- `verdict.yml` and `change-harness-enforce.yml` currently skip the admission steps for
  `C0`. The skip becomes: run admission for C0, with `change-approval` downloaded and
  passed to `verify_documents`; skip only what genuinely cannot apply (nothing, as far as
  this ADR can see).
- `merge` job: the same `if: conclusion == 'success'` path applies; the approval is in
  the signed report's digest chain and the merged tree is the same tree that was
  approved. No second signature is needed at merge, because the approval's `head_sha`
  and the report's `tree_sha` are both checked.

These workflow edits (`.github/**`) are C0 themselves.

### 5. Classification: is `default_risk = C0` right?

It is defensible and it is not the cause of the blockage; the cause is that the approval
was never representable. But we should be precise about what it costs and whether it
earns its keep.

Arguments for keeping it: it fails closed for paths nobody has thought about
(`Dockerfile`, a new top-level directory, a new `src/change_harness/foo.py` that later
gains a gate call). ADR 0004 and `docs/design/c0-and-root.md` both rely on the default to
be a backstop for *new* gate surface.

Arguments against: today it is a *classification decision*, not a backstop. Most of what
it catches is ordinary source work, and the result — a hard, unconditional red on an
otherwise green PR — trains people to treat C0 red as noise. A fail-closed default is
only useful if a legitimate pass path exists; otherwise it is a tripwire nobody can
disarm and therefore one people learn to jump over (by not opening small C0 PRs, or by
batching them until the owner is available, which is what the queue is doing now).

Decision: **keep `default_risk = C0`, but only once the approval path exists.** The
default is the right backstop and changing it is a larger, more dangerous change (it
requires re-deriving the C0 set, re-running parity, and re-signing). The approval path is
the thing to build first, and it makes the default livable. A later ADR may reassess
`default_risk` once there is data on what the default actually catches; this ADR does
not propose changing it.

Explicitly not proposed here: "default R1 plus an explicit C0 list". It would be a
strictly weaker gate with no compensating benefit while the approval path is missing, and
it would be C0 itself.

### 6. Self-application, stated plainly

Every slice of this ADR — the verifier change (`src/change_harness/verify.py`), the
serializer (`scripts/`), the workflow edits (`.github/**`), and the policy or anchor
changes — is C0. Under the rule above, each of those PRs needs one root approval. That is
not a chicken-and-egg bug; it is the system working. The owner will sign approvals for
tonight's queue with the offline key, one per PR, and the gate will verify them the same
way it verifies every other C0 approval. If the queue is too long for the owner's
availability, the answer is fewer, larger, well-scoped C0 PRs — not a weaker gate.

The first PR to land under this ADR is the verifier change itself. It will be approved by
the *owner's own* hand using the approval format as specified above, produced and signed
by the ceremony just described. The approval for that PR cannot be verified by the code
it introduces (it is not merged yet); it is verified by hand during the transition, once,
and the evidence of that manual verification is recorded in the PR body. After merge, no
further manual verification is needed for later C0 PRs.

## Consequences

- A C0 PR can be approved and merged, and the approval is bound to the repository, the
  PR, both SHAs, the exact changed files, the C0 set, the policy version, the epoch, and
  a TTL.
- The agent cannot produce an approval, because the only key that verifies is offline and
  the verifier never reads a key from the approval.
- The failure modes are the same failure modes: no approval, expired approval,
  replayed approval, tampered approval, wrong key, missing cosign, all fail with the same
  error string. There is no new "looks fine, trust me" path.
- Cost: the owner must be available to sign. One signature per C0 PR. Signing is
  minutes; waiting is the queue the owner chooses.
- The approval envelope created by `ch root sign` carries a `key_id` but no key
  fingerprint of the signing key, and the trust anchor that binds that `key_id` to the
  private key is the trustees PEM. This ADR therefore adds one field,
  `key_fingerprint` (the cosign/OpenSSL SHA-256 of the public key), to the envelope and
  to the pinned `root_key_digest`, so that `key_id` strings cannot be swapped across key
  pairs. Without it, `known_key_ids` alone would accept any key whose id string matches.
- The `change-approval/<pr>` ref is an owner-owned branch; a ruleset must forbid its
  modification by Apps and agents, and the drift job must check that.

## Alternatives considered

- **Standing grant covering `src/**`.** Rejected: a standing grant cannot bind one
  change, so it is a broader authorization than the change needs, and it collapses C0
  into R3 in everything but name. ADR 0002 forbids delegating C0-critical.
- **Merge because "only the C0 warning is red".** Rejected: that is the gate being
  disabled, not the change being approved.
- **Downgrade `default_risk` to R1.** Rejected for now: strictly weaker, and it does not
  create the approval path that is actually missing.
- **Root bypass flag.** Rejected: a bypass leaves no artifact, and "did root approve?"
  becomes unanswerable after the fact. A signed approval is the same effort and leaves a
  record.

## Known gaps (stated, not hidden)

1. `ch root sign`'s envelope has no `key_fingerprint`; see the consequence above. The
   binding currently rests on the `key_id` string plus the pinned PEM digest, which is
   weaker than pinning the fingerprint.
2. There is no durable nonce store for approvals; see the decision above.
3. **Three different `epoch` fields carry the same name.** `root/gates.lock` has
   `epoch: 1` (the lock's own revision), `root/trust-policy.json` has `"epoch": 1` (the
   trust-policy revision), and `root/revocations.json` has `"epoch": 0` (the revocation
   epoch). Item 8 of the verifier change means **the revocation epoch**, and only that
   one. The approval document's `epoch` field must be documented as the revocation epoch
   and renamed in the schema to `revocation_epoch` before implementation, so that a
   future reader cannot bind the approval to the lock's revision by mistake.
4. `scripts/build_change_approval.py` and `scripts/attach_change_approval.py` do not
   exist; they are the concrete deliverables of the first implementation PR, which is
   itself C0.

## References

- `src/change_harness/verify.py` (`verify_documents`, the current unconditional C0 error)
- `tests/test_verify.py::test_c0_requires_root_approval`
- `src/change_harness/signature.py` (`CosignVerifier`)
- `src/change_harness/grants.py` (why a standing grant is not enough)
- `src/change_harness/admission.py` (`_ROOT_RISKS`, grant verification)
- `policies/change-harness.policy.json`, `root/trustees.yaml`, `root/trust-policy.json`,
  `root/gates.lock`, `root/revocations.json`
- `.github/workflows/verdict.yml`, `.github/workflows/change-harness-enforce.yml`
- `docs/design/c0-and-root.md` (specifies a root approval but no binding detail or
  verifier behavior for it)
- `docs/design/c0-standing-grants.md`
- `docs/adr/0002-agent-native-authority.md`, `0004-c0-minimization.md`,
  `0007-root-is-per-deployment.md`
- PR #365: `ch root sign` / `ch root verify`
