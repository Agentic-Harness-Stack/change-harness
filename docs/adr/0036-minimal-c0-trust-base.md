# ADR 0036: The minimal C0 trust base and pin-coupled changes

- Status: Accepted, 2026-12-08; amended by ADR 0040 (2026-12-09) for the default-C0 backstop and explicit non-C0 classifications.
- Related: ADR 0004 (C0 minimization), ADR 0012 (CLI boundary), ADR 0034
  (workflow pin line), `policies/change-harness.policy.json`,
  `scripts/check_trust_policy.py`, `root/gates.lock`.

## Context

ADR 0004 minimized C0, then commit 58565eb split the consumer floor
(`policies/universal.policy.json`) from this repository's self-policy
(`policies/change-harness.policy.json`). Later commits re-grew the self-policy's
C0 list to cover gate code, policy files, profiles, scripts, tools, and truth
documents. The result was three problems:

1. C0 stopped naming authority and started naming directories, so it drifted
   with every new module.
2. The policy file was moved between R2 and C0 across commits (the base of this
   change has it at C0) and was never pinned. In the R2 window — or in a
   consumer overlay that adds `r2` — a policy-only PR could change the rules
   that judge it without moving the root lock, and the parity corpus and docs
   disagreed about the tier.
3. Root workload grew with the C0 list even though most of those files were
   already digest-pinned. The pin, not the C0 label, was doing the work.

## Decision

### 1. C0 classification is the minimal un-pinnable trust base

`policies/change-harness.policy.json` keeps exactly three C0 patterns:

- `root/**` — keys, trustees, trust policy, `gates.lock`, root approval anchors.
- `spec/**` — schemas and conformance fixtures that define evidence, permits,
  receipts, and root approvals.
- `.github/workflows/**` — a PR that can edit the pinned `uses:` line chooses
  which code judges it (ADR 0034 §4).

Everything else is R2, R3, R1, or R0.

### 2. A pin move is the C0 act

Gate code, policy material, profiles, trusted scripts, tools, build inputs, and
agent configuration are R2 (or R3 for truth documents). The files that decide or
supply a verdict are members of `GATE_SCRIPT_FILES`; changing one changes
`gate_scripts_digest` in `root/gates.lock`. Because `root/**` is C0, the change
is C0 **by composition** even though the file itself is R2. Call this a
**pin-coupled C0 change**.

Pinning is integrity, not classification. The following are therefore not C0
files, but their edits are still root-approved through the lock:

- `policies/*.policy.json` and the parity corpus;
- `gate/**` and the enforcement modules under `src/change_harness/`;
- `scripts/**` that run in the trusted admission path;
- `profiles/change-harness.json`;
- `tools/**` that run in a workflow;
- `Makefile`, `pyproject.toml`, lockfiles, `.gitattributes`, and the workflows.

A new executable file is not accepted because a broad `r2` glob matches it. It
must be added to `GATE_SCRIPT_FILES`, to the explicit R2 allowlist, or to
`GATE_UNPINNED_DEV` (tracked scripts/tools with no admission closure reach);
the latter is still an explicit review decision, not a glob. Otherwise
`gate-scripts-extra` fails, and a new unlisted path still falls to
`default_risk: C0`.

### 3. Truth documents are R3, not C0

`README.md`, `README.zh-CN.md`, `docs/design/**`, `docs/plan.json`,
`docs/reviews/**`, `docs/roadmap.md`, and `docs/status.md` describe the system;
they do not decide admission. They are R3 (standing grant plus reviewer quorum),
not C0. The machine-checked contracts remain in `spec/**` and the policy.

### 4. `default_risk` stays C0

The fail-closed backstop is unchanged. A path the policy does not enumerate is
C0 until someone classifies it. The C0 list is short because the *known* paths
are pinned, not because unknown paths are trusted.

## Bootstrap rule

The base of this change classifies `policies/**` and the truth documents as C0,
and this PR changes those paths plus `root/gates.lock`; it is therefore C0 under
the base policy. The transition is one bootstrap: demote the paths and add the
pin in the same change. Do not split the demotion (or a later promotion) from
the pin move; a policy-only diff that relies on the new R2 tier would be a hole.
After the merge, any policy change moves the lock and is C0 by composition.

## Consequences

- The C0 path list is three entries, not a directory inventory. The root's
  review surface is `root/**` and the pin diff in `root/gates.lock`.
- Policy, gate code, and trusted scripts are editable at R2 only if their pin
  moves; the pin move makes the change C0. The signal that an edit is
  root-relevant is the lock, not a widening C0 glob.
- `scripts/**`, `profiles/**`, `upstream/**`, `Makefile`, `pyproject.toml`,
  `.gitattributes`, agent configuration, and truth docs are no longer C0 by
  classification. Their docs must say R2/R3 and, where applicable, "pinned".
- The pin set is now the throughput bottleneck. Keep it minimal: pin the trusted
  import closure and gate inputs, not every developer utility. The follow-up is
  a closure test that derives the trusted entrypoint's import set instead of
  growing `GATE_SCRIPT_FILES` by review.
- The trusted CLI/evidence closure (`__init__`, `cli`, `audit`, `report`,
  `repo_root`, `self_review`, `verification_report`) is pinned in this change.
  Isolating the admission entrypoint from the product CLI remains a follow-up.

## Alternatives rejected

- **Blanket C0 for every directory that can execute code.** This is directory
  membership, not authority, and it makes the root a bottleneck without adding
  a control that the pin does not already provide.
- **Demote the ADRs and README to R2.** This normalizes self-amendment and
  hides the pin-coupled reality.
- **Pin-only without an independent check.** The pin must be enforced before the
  pinned code runs; new files must fail closed. Otherwise "R2 + pin" is only a
  drift alarm.
- **`extends: universal` as a shortcut.** The self-policy would inherit
  `universal`'s C0 list, but `_resolve_extends` path handling and the raw
  `check_trust_policy` reader do not agree with the real classifier today. Use
  explicit entries plus a subset test until that is fixed.
