# ADR 0004: C0 minimization to gate, root, and security boundaries

> **Canonical C0 definition (2026-12-11):**
> [c0-definition.md](../design/authority/c0-definition.md) is the normative
> authority model. This ADR is the historical minimization decision; its
> §Decision C0 list is not the current authority map. The current conservative
> implementation is recorded in [c0-and-root.md](../design/authority/c0-and-root.md).


> **Current-state note (2026-12-11):** owner decision: `services/**` and
> `deploy/**` are **R3**; `templates/**` and `examples/**` are **R2** (their
> `README.md` files remain R3 truth docs). `services/` and `templates/` are
> removed from `GATE_SCRIPT_FILES`/`GATE_SCRIPT_PATTERNS`, so they are no longer
> C0 by composition. The default-C0 backstop remains for unclassified paths.

## Status

Accepted 2026-11-23; **amended, not superseded**. The minimization principle,
the no-lowering condition, and the `default_risk: C0` backstop remain in force.
The explicit C0 inventory in §Decision is historical: ADR 0036 (2026-12-08),
clarified by ADR 0040 (2026-12-09), sets C0 **by classification** to `root/**`,
`spec/**`, and `.github/workflows/**`. Gate code, policy material, profiles,
trusted scripts, tools, build inputs, and test-execution hooks are R2; files in
`GATE_SCRIPT_FILES` are pinned, so changing one moves `root/gates.lock` and is
C0 **by composition**. Lockfiles and most agent configuration are R2 and are
not currently pinned; truth documents are R3. The policy declares
`risk_ceiling: R3` as the target; the reference deployment is
`current_risk_ceiling: R0`. The 2026-12-11 owner decision explicitly tiers
`services/`/`deploy/` as R3 and `templates/`/`examples/` as R2, and removes the
service/template pin coupling. ADR 0044 records target-only adjudicator/merger
authority and does not change current classification. The admission-import and
executable-hook pin closure is an open follow-up, not a solved control. See
§Amendment history.

## Amendment history

| Date | Amender | Effect |
| --- | --- | --- |
| 2026-11-23 | Original decision | Accepted. Applied to `policies/change-harness.policy.json`; the C0 path list in §Decision was the operative list. |
| 2026-12-08 | [ADR 0036](0036-minimal-c0-trust-base.md) | Supersedes the §Decision C0 path list. C0 is exactly `root/**`, `spec/**`, and `.github/workflows/**`; gate code, policy material, profiles, trusted scripts, tools, and build inputs are R2; pinned changes are C0 by composition. New executables must be pinned, explicitly allowlisted, or fall to the C0 backstop. |
| 2026-12-09 | [ADR 0040](0040-v0-1-authority-decisions.md) | Confirms the three-pattern C0 and the default-C0 backstop; requires known non-C0 top-level paths to be explicitly tiered; keeps the no-root preview and R0-only containment. |
| 2026-12-09 | [ADR 0044](0044-managed-app-key-custody-and-merge-authority.md) (target) | Records the adjudicator/merger split and permit-based merge authority. Target-only: it amends this ADR's merge-authority discussion, not the §Decision C0 list or the current R0-only containment. |
| 2026-12-11 | Owner decision | Explicitly tiers `services/**` and `deploy/**` as R3, `templates/**` and `examples/**` as R2; removes service/template pin coupling. README truth docs remain R3. See the current-state note. |

**Still in force.**

- C0 protects the decision boundary; it is a constitutional class, not a
  directory inventory.
- Do not lower protection until admission, reviewer quorum, deterministic
  verification, merge-queue/candidate-tree recheck, and the secret/environment
  boundary are wired and independently tested.
- `default_risk: C0` remains the fail-closed backstop for any path no lower rule
  names.
- Moving a path between C0 and a lower tier, or removing a C0 rule, is a policy
  change requiring root approval. A pin move is C0 by composition through
  `root/gates.lock`, not by a growing C0 glob.

**Historical.**

- The explicit C0 file/directory inventory in §Decision, including
  `.github/**` (only `.github/workflows/**` is C0 now), `scripts/**`,
  `policies/**`, `profiles/**`, `Makefile`, `pyproject.toml`, `AGENTS.md`,
  `SECURITY.md`, `.kilo/**`, `kilo.json`, lockfiles, build/test execution
  hooks, and the named gate-critical `src/change_harness/` modules.
- The rules that a gate-critical module "must be promoted to C0" and that a new
  gate-critical path "must be explicitly C0". Under ADR 0036 the requirement is
  pinning or explicit allowlisting; classification stays R2 unless the path
  matches one of the three C0 patterns.
- The consequence "C0 now names the files that can change classification,
  admission, verification, signing, identity, or evidence."
- The sentence "`risk_ceiling` stays `R0`". The policy target is `R3`; the
  reference deployment keeps `current_risk_ceiling: R0`.
- The 2026-11-23 status line "Applied to
  `policies/change-harness.policy.json`" as a description of the current
  policy.

**Current authority and evidence.**

- [ADR 0036](0036-minimal-c0-trust-base.md) §§1–2: three-pattern C0 and
  pin-coupled changes.
- [ADR 0040](0040-v0-1-authority-decisions.md) Q1: confirmation and explicit
  non-C0 classification.
- [ADR 0044](0044-managed-app-key-custody-and-merge-authority.md): target
  merge authority.
- `policies/change-harness.policy.json` (`c0`, `r2`, `default_risk`),
  `root/gates.lock` (`gate_scripts_digest`, `gate_workflows_digest`), and
  [C0 and root](../design/authority/c0-and-root.md).

## Context

`src/**` was previously listed as a whole in C0. That made every product module
a constitutional change, even modules such as forge adapters, the CLI, reports,
and merge-queue plumbing that cannot alter how a change is classified, admitted,
verified, signed, or recorded.

C0 exists to protect the decision boundary. A blanket `src/**` rule obscured
which files actually require root authority and weakened the signal that C0 is
for gate-critical code.

## Decision

> **Historical (2026-11-23).** Superseded by ADR 0036 (2026-12-08), clarified by
> ADR 0040 (2026-12-09). The list below is retained for history and is **not**
> the current C0 set. Do not cite it as current; see §Amendment history.

C0-critical remains explicit and includes:

- gate, root, and security paths: `.github/**`, `root/**`, `scripts/**`, `spec/**`, `policies/**`, `profiles/**`, `Makefile`, `pyproject.toml`, `AGENTS.md`, `SECURITY.md`, `.kilo/**`, `kilo.json`, and lockfiles;
- build/test execution hooks (conftest, pytest plugins, `.pth`, customizers);
- gate-critical modules under `src/change_harness/`: `verification/verify.py`, `verification/permit.py`, `verification/signature.py`, `policy/policy.py`, `verification/admission.py`, `verification/attestation.py`, `verification/runtime.py`, `verification/verification.py`, `policy/roles.py`, `root/grants.py`, `evidence/artifact.py`, `verification/ledger.py`, `verification/verify_profile.py`, `evidence/intoto.py`, `evidence/dsse.py`, and `policy/identity.py`.

Ordinary product modules under `src/change_harness/` classify as R2, not C0.
Examples include `hosts/forge.py`, `hosts/github_forge.py`,
`hosts/gitlab_forge.py`, `cli/main.py`, `report.py`, and
`review/merge_queue.py`, unless they are explicitly promoted after gaining gate
authority.

This does not open autonomy. `default_risk` stays `C0`, so an unrouted path
still fails closed to C0. At the 2026-11-23 decision `risk_ceiling` was `R0`; the policy target is now
`R3`, while `root/authority.yaml` declares `current_risk_ceiling: R0`. Its
`auto_merge: false` fields are declarations marked `NOT ENFORCED`. The enforce
workflow exists, but the live ruleset does not require the verdict check, so
"blocked" is a code-path/declaration claim, not a live required-check
guarantee.

## Migration rule

> **Partly historical.** The "promote to C0" and "new gate-critical path must
> be explicitly C0" bullets below are superseded by ADR 0036 §2. The
> no-lowering condition and the root-approval requirement for removing a C0
> rule remain in force.

Current mechanics: a new tracked file matching `GATE_SCRIPT_PATTERNS` must join
`GATE_SCRIPT_FILES`, the explicit R2 allowlist, or `GATE_UNPINNED_DEV`;
otherwise `gate-scripts-extra` fails closed. This does not cover executable
hooks, package initializers, local actions, dependency lockfiles, or dynamic
loads; see [ADR 0036 §Implementation
status](0036-minimal-c0-trust-base.md#implementation-status-2026-12-10). A path
matching an explicit lower-tier rule does not fall to `default_risk: C0`; the
backstop is for unclassified paths. Moving between pinned and unpinned, or
between R2/R3/R1/R0/C0, is a policy change; a pin move is C0 by composition only
when the check runs from a trusted copy.

Do not lower protection until admission, agent quorum, deterministic
verification, merge-queue/candidate-tree recheck, and the secret/environment
boundary are wired and independently tested.

- Moving a module between R2 and C0 is a policy change: update the policy, parity corpus, and tests together.
- A module that gains gate, policy, signing, verification, admission, identity, or evidence authority must be promoted to C0 before that authority ships.
- A new gate-critical path must be explicitly C0; the fail-closed default is a backstop, not a classification decision.
- Removing an explicit C0 rule requires the same root approval as changing the C0 set.

## Consequences

> **One bullet is historical.** "C0 now names the files..." was superseded by
> ADR 0036. The R2 classification, fail-closed default, and no-merge-authority
> reduction remain current. The current C0 list is three patterns; the lock, not
> a directory inventory, is the signal that a pinned R2 change is C0 by
> composition.

- Routine product work is classified as R2 instead of being mislabeled C0; it is still subject to the declared R0-only authority and the enforce workflow, but the live ruleset does not currently require the verdict check.
- C0 now names the files that can change classification, admission, verification, signing, identity, or evidence.
- The fail-closed default is unchanged. New, unknown, and Dockerfile-style paths remain C0 because they do not match a lower rule.
- This is a classification and visibility change, not a reduction in merge authority.
