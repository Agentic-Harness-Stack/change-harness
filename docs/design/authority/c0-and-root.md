# C0, Embedded Root, and Trusted Gate

> **Canonical definition:** [c0-definition.md](c0-definition.md) is normative.
> **Profile rule (ADR 0053):** `single-owner` and `multi-custodian` are the two
> canonical C0 profiles. The threshold C0Approval model below is normative for
> `multi-custodian`; `single-owner` uses per-change owner-signed root approval
> verified by the verdict and makes no independent multi-party claim. Legacy
> `minimal`/`threshold` are input aliases only.
> The current effective C0 map is available with
> `PYTHONPATH=src python3 tests/contract/authority/c0_effective_map.py --check`.
> This page is the implementation/current-state map. If this page and the
> canonical definition disagree, the canonical definition wins.

## Why C0 exists

At L5, agents may merge product changes without human approval. C0 is the set of changes that can alter what agents may do or how the system decides. If an agent can change C0, it can authorize itself; the rest of the controls become decorative.

C0 is not a risk class. It is the authority class (internal "constitutional"
framing; public language is gated by ADR 0045 until the root ceremony, #672, and
a C0 drill exist). Target root lifecycle:
[Root lifecycle](root-manifest-lifecycle.md) (ADR 0046).

> **Profiles and live status (ADR 0053).** `single-owner` is the current default
> profile for the reference deployment (protected `main`, required trusted
> `change-harness/verdict`, per-change owner-signed root approval, no bypass);
> `multi-custodian` is optional/non-live until independent custodians and an
> independent security seat exist. Live enforcement, protection evidence, and
> current deployment state are tracked in `docs/program-status.md` and the
> C0 approval runbook; this page defines the control model and does not turn
> design state into a live claim.

## C0 mapping

The canonical target is **C0-Critical** (never delegated) plus **C0-Scoped**
(profile-selected per-change approval, no C0 grant) in
[c0-definition.md](c0-definition.md). The effective C0 map is generated from
current policy and pins; do not duplicate a mutable path list here. Invariant:
a path that can alter who decides, what counts as evidence/permission, or the
verdict/actuator generating code is C0; classification failure fails closed
upward; ordinary R2 pin moves must be separated from C0-C by the target
manifest/lock split.

Pinning is integrity, not authority: changing a pinned gate file moves
`root/gates.lock` and is C0 by composition today, which is why the target
C0-C/C0-S split separates ordinary R2 pin moves from root authority. The trusted
CLI/evidence closure (imports, startup hooks, verifier/kernel, runner closure)
must be included in the authority boundary or fail closed; see
[ADR 0036](../../adr/0036-minimal-c0-trust-base.md#implementation-status-2026-12-10).
The detailed current closure map is generated/operational, not frozen here.

## Migration rule

Do not lower protection until admission, reviewer quorum, deterministic verification, merge-queue/candidate-tree recheck, and the secret/environment boundary are wired and independently tested. Until then the current R0-only ceiling stands: R1, R2, and R3 remain blocked for agents. C0-minimization changes classification visibility, not merge authority. Moving a path between a pinned and unpinned set, or between R2/R3/C0, is a policy change: update the policy, parity corpus, tests, and ADR together. A pinned file change is C0 by composition through `root/gates.lock`.

## Embedded root

```text
change-harness/
  root/
    trustees.yaml
    authority.yaml
    gates.lock
    revocations.json
    trusted-evidence.pub
    trusted-permit.pub
    trust-policy.json
```

- One repository, one root directory.
- Private keys are offline; only public keys and signed policy are committed.
- 1-of-1 solo trustee in v0.1.
- The schema supports 2-of-3 later without changing the model.
- The v0.1 tree has no `root/policy/` directory or `root/forge.lock`; policy material lives under `policies/` and is pinned by `root/gates.lock`.

## Reference repository bootstrap

Historical bootstrap exceptions and current live status are operational facts
tracked in `docs/program-status.md` and the C0 approval runbook. They are not a
standing bypass or a design claim; this page defines the target approval and
enforcement model.

## Root approval

C0 approval is selected by profile (ADR 0053):

- **`single-owner`** requires a per-change root approval signed offline by the
  owner root key and verified by `change-harness/verdict`; no global GitHub
  required-review count is required because the sole owner may be the PR author.
  This profile claims no independent multi-party approval.
- **`multi-custodian`** (optional/non-live until independent custodians,
  independent security seat, out-of-band fingerprints, and an unbypassable path
  exist) requires a per-change signed root threshold approval plus two
  C0-scoped seat attestations.

**C0 standing grants are rejected** in both profiles; a root-signed standing
grant may cover R3 scope only, not C0. Under `multi-custodian`, the target
C0Approval object is:

```text
C0Approval = DSSE({
  repo, base_sha, head_sha, candidate_tree,  # wire alias result_tree_sha; not PR head
  c0_paths_digest, policy_digest, epoch,
  evidence_collection_digest, evidence_summary_digest,
  verifier_provenance_digest,
  root_threshold_proof: {role, key_ids[], signatures[], threshold},
  seat_threshold_proof: {role, seat_ids[2], key_ids[2], signatures[2],
                         threshold: 2, independence: [claimed|verified, ...]},
  nonce, approved_at, expires_at
})
```

Under `multi-custodian`, the target gate verifies:

- the root threshold proof reaches the profile threshold and every signature
  covers the same C0Approval payload; a singleton root signature is not enough;
- the two C0-scoped seat proofs are distinct principal/key, registered,
  unexpired, with at least one independent/security seat verified as a different
  operator/trust domain, and cover the same
  candidate/policy/epoch/C0-paths/evidence;
- `c0_paths_digest` matches the base-tree C0 list;
- `result_tree_sha` matches the candidate tree;
- `policy_digest` matches the policy in force, derived from the PR base tree
  and base harness (never a head-authored policy);
- `epoch` matches the current `RootManifest.epoch` and the `root/gates.lock`
  epoch; the approval binds the manifest digest, so a split-source epoch is
  invalid. `root/revocations.json` carries the same counter as metadata.
- every root/seat key is not revoked and the threshold is not rolled back;
- TTL is valid;
- nonce is recorded and checked; replay protection is mandatory for every C0
  profile. Live implementation/operational status is tracked outside this
  design model.

Both threshold proofs must carry the same `payload_digest`, equal to
`sha256(JCS(C0Approval without both proof blocks, c0_approval_digest,
payload_digest, and signatures))`; each proof signature covers
`JCS({payload_digest, role, key_ids, threshold})`. Under `multi-custodian`, a
singleton root approval, root-only approval, one-seat approval, or an approval
whose evidence digest differs from the permit is denied. Under `single-owner`, a
singleton owner root approval is the explicit profile and is accepted only with
exact base/head/candidate/policy/C0-path/epoch binding, nonce/replay, expiry,
base-tree/base-harness policy provenance, and the active required verdict. Its
approval digest and root key id are persisted in the permit and C0 ledger events;
it is never evidence of independent separation.

Permit verification with `--ledger-dir` also rejects a permit or live anchor
whose epoch is below the highest epoch recorded by a consumed permit. That is
the monotonic floor: rolling the anchors back cannot revive an older permit.

If any check fails, C0 is denied.

## Trusted gate

The gate must not execute from the PR head.

- The verdict check is created by the Change Harness App, not by a reusable workflow.
- If a workflow is used, it only returns data to the App; the App creates the check-run.
- The gate loads `root/gates.lock` from the base/main tree.
- `gate_digest` is recorded in every permit.
- A PR that edits C0 paths is refused before policy evaluation unless a valid root approval exists.

## Forge protection

**Target protection invariants (live state tracked operationally):**

- `root/**`: required code-owner review, no force-push, no deletion.
- `.github/workflows/**`: no agent write; root approval.
- ledger branch/ref: no force-push, no deletion; exactly one Integration bypass actor for the merger App (required for ledger writes); no human/admin/team/DeployKey bypass. The "no App bypass" rule applies to main/root; the ledger merger exception is explicit and audited.
- one human break-glass identity; no App bypass actor.
- linear history; signed commits where supported.

`root/forge.lock` and a scheduled drift job are **target-only**. Live ruleset,
protection evidence, and any bootstrap exceptions are recorded in program status
and the approval runbook; the design invariant remains `bypass_actors=[]`,
App-bound verdict required, and no routine admin bypass.

## Freeze and incident

The offline root key is not suitable for an emergency at 03:00.

Provide a separate freeze mechanism:

- signed freeze file on a protected ref;
- App suspension by the root principal;
- gate-level flag that pauses permit issuance;
- automatic degrade to shadow after N days of root inactivity.

Freeze is not C0: it is the emergency stop. A separate freeze record
(monotonic `freeze_seq`, state, authority epoch) is signed by the
checkpoint/emergency role so freeze does not require the offline root; unfreeze
requires root threshold co-sign and advances `freeze_seq`, not the authority
epoch. Permits bound to an older `freeze_seq` remain invalid and must be
reissued. Lease acquisition must read the pinned current freeze record and its digest,
not only the state embedded in the permit. Re-enabling requires root.

## 1-of-1 safeguards

- Offline hardware key (FIDO2/PIV).
- Air-gapped signing ceremony.
- Pre-published successor key.
- Encrypted offline backup; quarterly restore drill.
- Shamir split for recovery only.
- Explicit statement: loss of the only key may be unrecoverable.
- Incident playbook: rotate App key, uninstall App, revert, reissue root key.

## Residual risk

Embedded root is a logical separation, not physical. A ruleset/admin compromise or App key leak yields total control. Daily drift detection and an external signed digest of the C0 set are mandatory. If the project grows beyond solo, split `root/` into a separate repository.

## Reviewed target: root lifecycle and public language (ADR 0045)

- **Public language:** until the root ceremony, #672's verdict/root check, and a
  C0 drill exist, say **"entrenched human-held policy root"**, not
  "constitutional". The word is an internal philosophy, not a current claim.
- **Root lifecycle:** amendment, succession, rotation, revocation, break-glass,
  and freeze must be explicit. A 1-of-1 offline key is a single point of
  sovereignty, not a constitution; define what happens on loss, compromise, and
  operator change before using the stronger word.
- **C0 binding:** a root approval binds the candidate/landing tree, policy, C0
  set, epoch, nonce, expiry, and root key id; `result_tree_sha` must be the
  candidate tree, not the PR head. The approval is an input to the permit, not
  a substitute for it.
- **Current state:** deployment/live status is tracked in program status and
  the C0 approval runbook; this page does not present the C0 path as exercised
  merely because the design is accepted.
