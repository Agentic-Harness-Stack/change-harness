# ADR 0036: The minimal C0 trust base and pin-coupled changes

> **Canonical C0 definition (2026-12-11):**
> [c0-definition.md](../design/authority/c0-definition.md) is normative. This
> ADR's three-pattern self-policy and pin-coupled implementation remain the
> current conservative map; the canonical target treats C0-Critical and
> C0-Scoped as per-change root threshold + two C0-scoped seats (no C0 standing
> grant) and treats pins as integrity rather than authority.


- Status: Accepted, 2026-12-08; amended by ADR 0040 (2026-12-09).
- Implementation: partial (2026-12-10). The three-pattern C0 classification and
  C0-by-composition through `root/gates.lock` are current and checked by the
  required trust-policy job. Executable-hook and admission-import pin closure is
  not shipped.
- Scope: transitional. **Current:** C0 by classification and C0 by composition.
  **Target:** close the executable-hook and admission-import gaps and exercise
  the C0 root-approval path. The reference repository has no active root, #672
  is not applied, and D-13 custody remains open.
- Amends: ADR 0004 (C0 path list; §Decision is historical).
- Related: ADR 0004 (C0 minimization), ADR 0012 (CLI boundary), ADR 0034
  (workflow pin line), ADR 0037 (no-root bootstrap), ADR 0040 (authority
  decisions), `policies/change-harness.policy.json`,
  `scripts/check_trust_policy.py`, `root/gates.lock`,
  [D-13](../reviews/README.md), [G-01](../operations/gate/launch-gates.md).

## Amendment history

| Date | Amender | Effect |
| --- | --- | --- |
| 2026-12-08 | Original | Accepted; C0 minimized to three patterns; a pin move is C0 by composition. |
| 2026-12-09 | [ADR 0040](0040-v0-1-authority-decisions.md) | Confirms the default-C0 backstop and explicit non-C0 classifications; keeps the reference deployment R0-only. |
| 2026-12-10 | Implementation review | Implementation marked partial; scope marked transitional. The three-pattern model and pin movement remain current, but the executable-hook and admission-import closure is not shipped. See §Implementation status. |
| 2026-12-11 | Owner decision | Explicitly tiers `services/**` and `deploy/**` as R3 and `templates/**`/`examples/**` as R2; removes service/template pin coupling. Gate/policy/scripts/tools pins remain C0 by composition. |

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

## Implementation status (2026-12-11)

- `services/**` and `deploy/**` are explicit **R3**; `templates/**` and
  `examples/**` are explicit **R2** (README truth docs remain R3). `services/`
  and `templates/` are removed from `GATE_SCRIPT_FILES` and
  `GATE_SCRIPT_PATTERNS`; changes there no longer move `root/gates.lock`.
- Gate/policy/scripts/tools pins remain C0 by composition. The gate-import
  closure test exists and is pinned; an `extends` subset test is still absent.
- Executable hooks and package-initializer closure remain open (see below).

## Decision

### 1. C0 classification is the minimal un-pinnable trust base

`policies/change-harness.policy.json` currently keeps exactly three C0 patterns
(this is the conservative implementation, not the canonical C0-C/C0-S range):

- `root/**` — keys, trustees, trust policy, `gates.lock`, root approval anchors.
- `spec/**` — schemas and conformance fixtures that define evidence, permits,
  receipts, and root approvals.
- `.github/workflows/**` — a PR that can edit the pinned `uses:` line chooses
  which code judges it (ADR 0034 §4).

Everything else is explicitly R2, R3, R1, or R0; an unclassified path still
falls to the C0 backstop.

### 2. A pin move is C0 by composition (target; enforcement incomplete)

Gate code, policy material, profiles, trusted scripts, tools, build inputs, and
agent configuration are R2 (or R3 for truth documents). Files in
`GATE_SCRIPT_FILES` are pinned; changing one moves `gate_scripts_digest` in
`root/gates.lock`. Because `root/**` is C0, a change that also moves that lock
is C0 **by classification**. Call this a **pin-coupled C0 change**. It is not
yet an exercised root-approval path in this reference repository (ADR 0037;
#672), and the pin set is not yet the full admission import closure.

Pinning is integrity, not classification. The following are R2 with
pin-coupled C0 status, except workflow files, which are C0 by classification
and additionally pinned:

- `policies/*.policy.json` and the parity corpus;
- `gate/**` and the enforcement modules under `src/change_harness/`;
- `scripts/**` that run in the trusted admission path;
- `profiles/change-harness.json`;
- `tools/**` that run in a workflow;
- `Makefile`, `pyproject.toml`, and `.gitattributes`; dependency lockfiles are
  R2 and are not currently pinned. Workflow files are C0 by classification
  (§1); the workflow pin is an additional control.

The registration rule covers only `GATE_SCRIPT_PATTERNS`: a new tracked file
matching those patterns must be added to `GATE_SCRIPT_FILES`, the explicit R2
allowlist, or `GATE_UNPINNED_DEV`; otherwise `gate-scripts-extra` fails when
code pins are checked. It does not cover executable hooks outside those
patterns (`conftest.py`, pytest plugins, `.pth`, `sitecustomize`/
`usercustomize`, `setup.py`/`setup.cfg`), `scripts/**` extensions other than
`.py`/`.mjs`, local actions, dependency lockfiles, or dynamic
`spec_from_file_location`/`runpy` loads. Those are R2 and unpinned today. A path
matching an explicit lower-tier rule does not fall to `default_risk: C0`; the
backstop is for unclassified paths, not a substitute for closure.

The executable-hook and admission-import gaps are open, not solved. See
§Implementation status.

### 3. Truth documents are R3, not C0

`README.md`, `README.zh-CN.md`, `docs/design/**`, `docs/plan.json`,
`docs/reviews/**`, `docs/roadmap.md`, and `docs/status.md` describe the system;
they do not decide admission. They are R3 (standing grant plus reviewer quorum),
not C0. The machine-checked contracts remain in `spec/**` and the policy.

### 4. `default_risk` stays C0

The fail-closed backstop is unchanged. A path the policy does not enumerate is
C0 until someone classifies it. The C0 list is short because the *known* paths
are pinned, not because unknown paths are trusted.

## Implementation status (2026-12-10)

This section records what is enforced today; it does not change §§1–4.

### Current

- C0 by classification is exactly `root/**`, `spec/**`, `.github/workflows/**`;
  unknown paths fall to `default_risk: C0`.
- `GATE_SCRIPT_FILES` and `GATE_WORKFLOW_FILES` are digest-pinned in
  `root/gates.lock`; `gate-scripts-extra` fails on new tracked files matching
  `GATE_SCRIPT_PATTERNS`.
- The required `test` job runs `scripts/check_trust_policy.py`; a pin move is
  visible as a `root/gates.lock` change.

### Open

1. **The pin set is an allowlist, not a closure.** The pinned verifier executes
   `evidence/__init__.py`, which eagerly imports `evidence/intoto.py` and
   `evidence/junit.py`; all three are in `GATE_R2_ALLOWLIST`, not the pin set.
   `check_admission_inputs.py` reaches a larger unpinned review/hosts closure.
   The closure test misses parent package `__init__.py` files and
   `from X import Y` aliases, so the gap passes today.
2. **The pin check is self-referential and C0 is not enforced at merge.**
   `ci.yml` runs the checker from the pull-request tree; `tools/live_pins.py`
   imports that checker. The live `main` ruleset does not require the
   App-owned verdict or root-approval check, keeps an `always` bypass actor,
   has no required approving reviewers, no strict up-to-date policy, and no
   merge queue (#672; ADR 0037; D-13). Root-approval nonce uniqueness/replay is
   schema-only.
3. **Executable hooks and build inputs are outside the pin set.** Root-level
   `setup.py`, `setup.cfg`, `conftest.py`, `**/*.pth`, `sitecustomize*`,
   `usercustomize*`, pytest config, and `uv.lock`/`requirements*.txt`/
   `package-lock.json` are R2 and unpinned. Adding one can execute in
   `pip install`, test startup, or the trusted test environment without moving
   the lock. The shipped consumer base-ref template is not hardened with the
   `-S`/isolated path used by `trusted_tests.py`; `change-harness-verify.yml`
   defaults `harness-ref` to `main`, and the reviewer template uses mutable
   action tags.
4. **Workflow coverage is narrower than the execution surface.** Only
   `.github/workflows/*.yml` is discovered; `.yaml` workflows and local actions
   under `.github/actions/**` (none today) are not pin-coupled.
5. **The trusted test authority is broader than the pin.** `tests/**` is R1,
   the closure test is R1, and `trusted_tests.py` parses stdout from a process
   that imports head modules; an unpinned head module can forge the observed
   test result. Hidden tests are a partial oracle, not a complete one.
6. **Pin operations are still manual and bloated.** The list is 189 files,
   including service READMEs/tests that do not decide or supply a verdict;
   merge-tree pin freshness is a manual `tools/live_pins.py` step, not a
   landing check. `tools/trust_policy_pin.py` is in `GATE_UNPINNED_DEV`, and the
   "independent" `tools/gate_digest.py` imports the checker it is meant to
   cross-check.

### Exit conditions

This section may be deleted only when all of the following are measured, not
asserted:

1. The live ruleset requires the App-owned verdict and root-approval decisions,
   with no bypass actor, required approving reviewers, strict up-to-date or a
   merge queue.
2. CI and evidence execute the pin checker from a base/main-controlled tree; a
   hidden test fails when a base-controlled pinned path changes without moving
   `root/gates.lock`.
3. The closure covers every privileged entrypoint, heredoc/`python -c` import,
   parent package `__init__.py`, `check_admission_inputs.py`, the review/hosts
   closure, executable hooks, dependency inputs, local actions, and the trusted
   test closure.
4. `setup.py`, `setup.cfg`, `.pth`, `conftest.py`, `sitecustomize`/
   `usercustomize`, pytest config, and dependency lockfiles are pinned or fail
   closed; the consumer base-ref path uses the hardened base worktree and
   `harness-ref` is the pinned workflow SHA.
5. `tests/**` is pinned where it can alter the trusted verdict, or it is
   removed from merge authority and the pinned hidden oracle is the only test
   authority.
6. The pin set is closure-derived and minimal; a merge-tree/merge-group
   freshness check is required; pin tools are pinned or explicitly
   non-admissible as review evidence; root-approval nonces have a replay store.
7. ADR 0037's no-root bootstrap is closed and D-13 custody is no longer
   co-located with the agent account.

## Bootstrap rule

The base of this change classifies `policies/**` and the truth documents as C0,
and this PR changes those paths plus `root/gates.lock`; it is therefore C0 under
the base policy. The transition is one bootstrap: demote the paths and add the
pin in the same change. Do not split the demotion (or a later promotion) from
the pin move; a policy-only diff that relies on the new R2 tier would be a hole.
After the merge, a change to a pinned policy file moves the lock and is C0 by
composition only when the pin check runs from a trusted copy; today the pull
request's own checker runs first.

## Consequences

- The C0 path list is three entries, not a directory inventory. Once the pin
  closure and enforcement gaps close, the root's review surface is `root/**`
  plus the pin diff in `root/gates.lock`.
- Policy, gate code, and trusted scripts are editable at R2 only if their pin
  moves, and the pin move is C0 only when the pin check runs from a trusted
  copy. Today `root/gates.lock` is a drift alarm over the pinned subset, not
  proof that an R2 edit cannot change the gate.
- `scripts/**`, `profiles/**`, `upstream/**`, `Makefile`, `pyproject.toml`,
  `.gitattributes`, agent configuration, and truth docs are no longer C0 by
  classification. Their docs must say R2/R3 and, where applicable, "pinned".
- The pin set is not yet closure-derived or minimal: it includes service
  READMEs/tests, and merge-tree regeneration remains a manual preflight. Derive
  it from the trusted entrypoint closure, remove non-verdict pins, and add a
  merge-tree freshness check before describing it as minimal.
- The trusted CLI/evidence closure is not closed: `evidence/__init__.py`,
  `evidence/intoto.py`, `evidence/junit.py`, and the review/hosts closure
  reached by `check_admission_inputs.py` are R2 and outside the pin set. The
  closure test misses parent package initializers and `from X import Y`
  aliases. See §Implementation status.

## Alternatives rejected

- **Blanket C0 for every directory that can execute code.** This is directory
  membership, not authority, and it makes the root a bottleneck without adding
  a control that the pin does not already provide.
- **Demote the ADRs and README to R2.** This normalizes self-amendment and
  hides the pin-coupled reality.
- **Pin-only without an independent check.** The pin must be enforced before the
  pinned code runs; new files must fail closed. Otherwise "R2 + pin" is only a
  drift alarm. Today the required `test` job runs the checker from the pull
  request tree, so this alternative is the current state; see §Implementation
  status.
- **`extends: universal` as a shortcut.** The self-policy would inherit
  `universal`'s C0 list, but `_resolve_extends` path handling and the raw
  `check_trust_policy` reader do not agree with the real classifier today. Use
  explicit entries plus a subset test until that is fixed.
