# C0, Embedded Root, and Trusted Gate

> **Canonical definition:** [c0-definition.md](c0-definition.md) is normative.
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

> **Declared vs effective (2026-12-09).** The policy declares
> `autonomy: R3-unrestricted`/`risk_ceiling: R3` as the target architecture, but
> the reference deployment is **R0-only** (`root/authority.yaml`
> `current_mode: R0-only-preview`). R1/R2/R3 are not enabled by the live
> required-check/quorum/root path. #672 was closed without applying the
> control: the ruleset still requires only `test`, `test-311`, and
> `ledger-integrity`, with an `always` bypass and no verdict/root-approval
> check. Treat the gate as unmet until the ruleset and a negative C0 test prove
> otherwise.

## Current C0 mapping (2026-12-11)

The canonical target is C0-Critical (never delegated) + C0-Scoped (same per-change
root + quorum, no C0 grant) in
[c0-definition.md](c0-definition.md). The current conservative self-policy still
uses a three-pattern classification:

Only these are C0 by **current self-policy classification**:

- `root/**` — keys, trustees, trust policy, `gates.lock`, and root approval anchors.
- `spec/**` — schemas and conformance fixtures that define evidence, permits,
  receipts, and root approvals.
- `.github/workflows/**` — a PR that can edit the pinned `uses:` line chooses
  which code judges it (ADR 0034 §4).

Known non-C0 paths must be explicitly tiered; a path no lower rule names still
falls to `default_risk: C0`. Gate code, policy material, profiles, trusted
scripts, tools, and build inputs (`Makefile`, `pyproject.toml`,
`.gitattributes`) are R2 in the policy. Files in `GATE_SCRIPT_FILES` are pinned;
changing one moves `root/gates.lock`, which is C0, so the current effective C0
is larger than the three-pattern classification. This is the current
conservative implementation, not the canonical C0-C/C0-S split. Pinning is
integrity, not authority.

The trusted CLI/evidence closure is not closed. `evidence/__init__.py`
eagerly imports `evidence.intoto` and `evidence.junit`; all three are R2 and
outside the pin set. `scripts/check_admission_inputs.py` reaches an unpinned
review/hosts closure. Startup hooks and test configuration (root `setup.py`,
`setup.cfg`, `conftest.py`, `.pth`, `sitecustomize`/`usercustomize`,
`pytest.ini`, `tox.ini`, `pyproject.toml`) are now classified C0 in the
self-policy, but dependency lockfiles remain R2 and outside the pin patterns.
Ceremony `.mjs` files are in `GATE_UNPINNED_DEV`, while the `.ps1` files remain
unpinned. The closure test misses parent package initializers and
`from X import Y` aliases. The required PR check runs the PR's own checker; the
live ruleset does not require the App-owned verdict or root approval. See
[ADR 0036 §Implementation status](../../adr/0036-minimal-c0-trust-base.md#implementation-status-2026-12-10)
and [D-13](../../reviews/README.md). Closing this executable-pin and
import-closure gap is a design/implementation task, not a solved claim.

Truth documents (`README.md`, `README.zh-CN.md`, `docs/design/**`,
`docs/plan.json`, `docs/reviews/**`, `docs/roadmap.md`, `docs/status.md`) are
R3, not C0. The policy and the schemas decide; the documents describe.

Ordinary product modules under `src/change_harness/` (`hosts/forge.py`,
`hosts/github_forge.py`, `hosts/gitlab_forge.py`, `cli/main.py`, `report.py`,
and similar) classify as R2. The enforcement modules are also R2 in this policy
but pinned; a change to one is C0 by composition. See ADR 0036.

Actions/objects:

- changing required checks, rulesets, branch protection
- changing App permissions/installations/webhooks
- minting release/deploy credentials
- changing the autonomy ceiling, C0 list, risk classes, evidence retention
- changing the root trustee set or keys

Policy material is pinned; a policy change moves `root/gates.lock` and is C0 by
composition. A policy packet that can expand auto-merge scope cannot be R2-only.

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

This repository currently has no active root key. Its own C0 changes are
owner-merged under ADR 0037 and do not exercise the path below; consumer
deployments with a root still do. #672 was closed without applying the ruleset
control; the `main protection` ruleset still lacks the verdict/root-approval
check and keeps an `always` bypass.

## Root approval

Every C0 change requires a per-change signed root approval plus two C0-scoped
seat attestations. **C0 standing grants are rejected**; a root-signed standing
grant may cover R3 scope only, not C0. "Root approval" below is always
per-change:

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

The target gate verifies:

- the root threshold proof reaches the profile threshold and every signature
  covers the same C0Approval payload; a singleton root signature is not enough;
- the two C0-scoped seat proofs are distinct principal/key, registered, unexpired, with at least one independent/security seat verified as a different operator/trust domain, and cover
  the same candidate/policy/epoch/C0-paths/evidence;
- `c0_paths_digest` matches the base-tree C0 list;
- `result_tree_sha` matches the candidate tree;
- `policy_digest` matches the policy in force;
- `epoch` matches the current `RootManifest.epoch` and the `root/gates.lock`
  epoch; the approval binds the manifest digest, so a split-source epoch is
  invalid. `root/revocations.json` carries the same counter as metadata.
- every root/seat key is not revoked and the threshold is not rolled back;
- TTL is valid;
- nonce is recorded and checked. The replay store/check is **not implemented**
  in `verification/root_approval.py` (only the schema requires a nonce); C0 is
  target-only until it exists.

Both threshold proofs must carry the same `payload_digest`, equal to
`sha256(JCS(C0Approval without both proof blocks, c0_approval_digest,
payload_digest, and signatures))`; each proof signature covers
`JCS({payload_digest, role, key_ids, threshold})`. A singleton root
approval, a root-only approval, a one-seat approval, or an approval whose
evidence digest differs from the permit is denied.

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

**Target rulesets (not live):**

- `root/**`: required code-owner review, no force-push, no deletion.
- `.github/workflows/**`: no agent write; root approval.
- ledger branch/ref: no force-push, no deletion; exactly one Integration bypass actor for the merger App (required for ledger writes); no human/admin/team/DeployKey bypass. The "no App bypass" rule applies to main/root; the ledger merger exception is explicit and audited.
- one human break-glass identity; no App bypass actor.
- linear history; signed commits where supported.

`root/forge.lock` and a scheduled drift job are **target-only**; no tracked forge lock or drift enforcement exists today. The live main ruleset has an `always` user bypass and no verdict/root-approval check, and the ledger ruleset is empty.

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
- **Current state:** the reference repository has no active root and the live
  ruleset lacks the verdict/root check; do not present the C0 path as exercised.
