# C0, Embedded Root, and Trusted Gate

## Why C0 exists

At L5, agents may merge product changes without human approval. C0 is the set of changes that can alter what agents may do or how the system decides. If an agent can change C0, it can authorize itself; the rest of the controls become decorative.

C0 is not a risk class. It is a constitutional class.

## C0 set

C0 is narrower than "all source". It covers what can change the decision boundary.

Paths:

- `root/**`, `policies/**`, `profiles/**`, `spec/**`
- `.github/**` (workflows, actions, ruleset and automation config)
- `gate/**` main-controlled oracle and production merge gate
- `scripts/**` gate and trust entrypoints pending extraction
- gate-critical `src/change_harness/*.py`: `verify`, `permit`, `signature`, `policy`, `admission`, `attestation`, `runtime`, `verification`, `roles`, `grants`, `artifact`, `ledger`, `verify_profile`, `intoto`, `dsse`, `identity`
- `upstream/**`, `root/gates.lock`
- agent definitions and permission manifests (`.kilo/**`, `kilo.json`)
- build/test config that can execute code (`pyproject.toml`, `Makefile`, lockfiles, `conftest.py`, pytest plugins, `.pth`, customizers)
- `AGENTS.md`, `SECURITY.md`

Ordinary product modules under `src/change_harness/` (`forge.py`, `github_forge.py`, `gitlab_forge.py`, `cli.py`, `report.py`, `merge_queue.py`, and similar) classify as R2, not C0. A module is promoted to C0 only when it gains gate, policy, signing, verification, admission, identity, or evidence authority. See ADR 0004.

Default behavior stays fail-closed: `default_risk` is C0, so an unmatched path (including `Dockerfile` and new areas) is C0.

Actions/objects:

- changing required checks, rulesets, branch protection
- changing App permissions/installations/webhooks
- minting release/deploy credentials
- changing the autonomy ceiling, C0 list, risk classes, evidence retention
- changing the root trustee set or keys

All `policies/**` is C0. A policy packet that can expand auto-merge scope cannot be R2.

## Migration rule

Do not lower protection until admission, reviewer quorum, deterministic verification, merge-queue/candidate-tree recheck, and the secret/environment boundary are wired and independently tested. Until then the current R0-only ceiling stands: R1, R2, and R3 remain blocked for agents. C0-minimization changes classification visibility, not merge authority. Moving a module between R2 and C0 is a policy change: update the policy, parity corpus, tests, and ADR together.

## Embedded root

```text
change-harness/
  root/
    trustees.yaml
    authority.yaml
    policy/
    gates.lock
    forge.lock
    revocations/
```

- One repository, one root directory.
- Private keys are offline; only public keys and signed policy are committed.
- 1-of-1 solo trustee in v0.1.
- The schema supports 2-of-3 later without changing the model.

## Root approval

A C0 change requires a signed root approval:

```text
root_approval = DSSE({
  repo, base_sha, head_sha, result_tree_sha,
  c0_paths_digest, policy_digest, epoch,
  nonce, approved_at, expires_at, root_key_id
})
```

The gate verifies:

- signature by the root key;
- `c0_paths_digest` matches the base-tree C0 list;
- `result_tree_sha` matches the candidate tree;
- `policy_digest` matches the policy in force;
- `epoch` matches `root/gates.lock` (single authority; `root/revocations.json`
  carries the same counter as metadata);
- `root_key_id` is not listed in `root/revocations.json` (`revoked[]`);
- TTL is valid;
- nonce is unused.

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

Rulesets:

- `root/**`: required code-owner review, no force-push, no deletion.
- `.github/workflows/**`: no agent write; root approval.
- ledger branch/ref: no force-push, no deletion, no App bypass.
- one human break-glass identity; no App bypass actor.
- linear history; signed commits where supported.

`root/forge.lock` records the expected live configuration. A scheduled drift job compares the live ruleset/App installation to the lock; drift bumps epoch and invalidates permits.

## Freeze and incident

The offline root key is not suitable for an emergency at 03:00.

Provide a separate freeze mechanism:

- signed freeze file on a protected ref;
- App suspension by the root principal;
- gate-level flag that pauses permit issuance;
- automatic degrade to shadow after N days of root inactivity.

Freeze is not C0: it is the emergency stop. Re-enabling requires root.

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
