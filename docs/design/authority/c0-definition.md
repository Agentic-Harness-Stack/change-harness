# C0 definition (canonical)

Status: **normative model for the optional threshold profile**, owner consensus
2026-12-11. **ADR 0053 (Accepted 2026-12-20)** makes the minimal single-owner C0
profile the current default for this reference deployment: protected `main`,
required trusted `change-harness/verdict`, human approval by a principal outside
the agent's write/approval scope, and no bypass. The root-threshold + two
C0-scoped-seat model below applies only when a deployment has at least three
independent root custodians, a genuinely independent security seat, out-of-band
fingerprints, and an unbypassable merge path; otherwise it is optional and
non-live. The reference repository remains the ADR 0040 no-root preview, and
the current implementation is mapped in
[Current implementation status](#current-implementation-status-2026-12-11);
until migration/enforcement lands, the policy/pin configuration remains
authoritative.

## First principle

C0 is an **authority class**, not a risk tier and not "the important files".
It is the minimal set whose compromise lets an agent:

- grant itself authority;
- change who may decide;
- change what counts as a valid decision/evidence;
- choose the code or actuator that produces the merge verdict; or
- fake the green result.

A file is C0 only when changing it can do one of those things. Importance,
ownership, pinning, product criticality, or being executable are not sufficient.

## Authority rings

### C0-Critical (C0-C): never delegated

C0-C is enumerated by a root-signed manifest of exact files and hashes. The
manifest, not a directory convention, is the authoritative range. It contains:

| Capability | Range examples | Why C0-C |
|---|---|---|
| Root trust anchor | `root/**`: keys, trustees, trust policy, authority, revocation, root-signed manifest, C0 lock; see [root continuity](root-continuity.md) for loss/rotation/re-adoption | Changing it changes the root itself |
| C0 invariants | The C0 set/default/no-demotion rule, risk ceiling and autonomy ceiling | An agent that changes this can authorize itself |
| Verifier kernel | The small root-signed verification kernel/hash that validates policy, evidence, permits, signatures, attestations, quorum and verdicts | It decides whether evidence is valid |
| Merge actuator | Required verdict App/check, ruleset/branch-protection binding, and any workflow that can emit or act on that verdict | It can merge without a verdict |
| Hidden oracle | Hidden/admission test code, runner image/harness digest and isolation boundary | It is the authoritative source of "green" |

C0-C paths cannot be changed by a standing grant or by a C0-scoped seat quorum
alone. Every C0-C change requires a per-change C0Approval: root threshold + two C0-scoped seat proofs (at least one
verified independent/security), bound to the exact candidate/policy/epoch/
C0-path/evidence. A root-only or singleton approval is invalid. C0-C is intentionally
small; if a change does not affect these capabilities, it does not belong here.

### C0-Scoped (C0-S): bounded authority, same per-change approval

C0-S is authority-bearing but bounded. It contains:

- policy thresholds, tier mappings and profiles;
- additive/compatible evidence, permit and receipt schema fields;
- verifier configuration that is not part of the kernel;
- bounded gate-upgrade parameters explicitly named by a root-signed grant.

Every C0-S change requires the same per-change approval as C0-C:

1. a root threshold proof over the exact candidate/policy/epoch/C0-path/
   evidence;
2. two C0-scoped seat proofs in distinct principal/key seats, bound to the same
   object; at least one independent/security seat must be `verified` against an
   operator/trust domain different from the author, root, and the other seat;
3. a kernel invariant check proving the change does not alter C0-C, expand C0,
   or lower `default_risk`;
4. a transparency/audit record and revocation path. **No C0 standing grant is
   allowed**; a grant may cover R3 only.

C0-S is a **scope within the C0 authority class, not a delegated C0 grant**.
It is not routed in the current reference deployment; the current `C0` route is
root-only with zero reviewers, which is a known gap. The target is root
threshold + two C0-scoped seats for both C0-C and C0-S. Do not describe C0-S as
a standing grant or use it to claim autonomous C0 policy changes.

### R2: integrity-governed product/gate surface

R2 covers code and configuration that can evolve without root, provided the
C0-C kernel does not trust its self-report as authority:

- gate adapters/checkers and scripts/tools outside the kernel;
- ordinary tests and test fixtures;
- build/test scripts and dependency updates;
- product modules under `src/change_harness/` outside the kernel;
- `examples/**` and `templates/**` (R2; a copied active consumer workflow
  becomes C0 in that consumer's own root);
- non-truth docs and metadata.

### R3: product/service surface and truth documents

`services/**` and `deploy/**` are product/deployment R3 risk, not C0. ADRs,
design/reviews, README and other truth documents are also R3. They describe or
decide architecture, but they do not directly execute admission. Changing them
cannot by itself authorize a merge. A policy/schema document that is an input
to the kernel is C0-S or C0-C according to its capability, not because it is
Markdown.

R2 may be pinned for integrity and reproducibility. A pin is an integrity
control, not an authority label: changing an R2 pin is not C0-C unless it
changes a C0-C manifest entry or a C0-S scope.

## Decision procedure

For each changed path, ask in order:

1. Can it replace root keys, trustees, revocation or the root-signed manifest? -> **C0-C**.
2. Can it change C0 invariants, the verifier kernel, merge actuator or hidden
   oracle identity? -> **C0-C**.
3. Can it change policy/schema/verifier configuration within a root grant? -> **C0-S**.
4. Does it execute in the trusted kernel/oracle path, or produce the authority's
   evidence? -> C0-C if it is part of that kernel/oracle; otherwise R2 and it
   must be sandboxed/verified by C0-C.
5. Is it product, deployment, example, template or ordinary test code? -> **R2**.
6. Is it a product/service/deployment surface or truth/design document? -> **R3**.
7. Unknown/unclassified -> **C0-C** (fail closed), then classify explicitly.

## Pin versus authority

Pins answer "has this artifact changed?"; they do not answer "is this artifact
authority?". The target has two manifests:

- `root/c0.lock` (or equivalent root-signed manifest) for C0-C files and kernel
  hashes;
- a non-root R2 integrity manifest for gate adapters, tools, tests and build
  inputs.

A change to an R2 artifact updates the R2 manifest and is R2. A change to a
C0-C artifact updates the root C0 manifest and is C0-C. Do not infer C0-C from
a pin alone.

## What is explicitly not C0

- `services/**` and `deploy/**` (R3 product/deployment surface);
- `examples/**`, `templates/**` (R2; a copied active consumer workflow becomes
  C0 in that consumer's own root);
- ordinary `tests/**`, test fixtures and test-only helpers (R2/R1);
- README, ADRs, design/audit documents (R3);
- dependency updates and lockfiles (R2 integrity, unless they are part of the
  C0-C kernel/oracle image);
- any file whose only reason for C0 is that it is pinned (pin != authority).

## Effective map (Phase 1)

The read-only map tool makes the current union visible without changing policy,
pins, or authority:

```bash
PYTHONPATH=src python3 tests/contract/authority/c0_effective_map.py --check
PYTHONPATH=src python3 tests/contract/authority/c0_effective_map.py --json
```

It reports:

- paths that are effective C0 because of policy, the consumer floor, the
  protected barrier, or the current pin set;
- `hidden C0`: paths the self-policy labels R0-R3 that are still effective C0;
- default-C0 paths with no explicit policy match;
- pin-registration gaps and executable/install hooks that are not yet effective
  C0;
- **pin-coupled R2** paths (lock-split candidates), **protected R2** paths
  (barrier-overreach candidates), and **universal-only C0** paths (consumer-floor
  paths not yet pinned/protected in self-policy).

`--check` only enforces mechanical map invariants (missing pins, undeclared
pattern matches, non-empty conservative hidden C0). It does not grant root
authority and does not make the canonical C0-C/C0-S migration live.

## Current implementation status (2026-12-11)

This section is deliberately explicit; it is not the normative target.

- **Single-owner profile routing (ADR 0053):** the shipped self-policy sets
  `c0_profile: single-owner` (legacy input alias `minimal`; canonical names are
  `single-owner` and `multi-custodian`). In that profile the trusted verifier still checks the
  full evidence/permit subject but does not require a root-approval artifact;
  `verdict.yml` skips the root-approval upload only for this profile. Human
  approval outside agent scope and the required `change-harness/verdict` check
  remain protected-branch/ruleset controls and are not yet live. The threshold
  profile retains the root/seat approval path and remains optional/non-live.
- `policies/change-harness.policy.json` currently classifies exactly
  `root/**`, `spec/**`, and `.github/workflows/**` as C0, with
  `default_risk: C0`.
- `policies/universal.policy.json` is the consumer floor and has a larger C0
  list, including `gate/**` and verifier-core modules.
- The monolithic `root/gates.lock` pins `GATE_SCRIPT_FILES` and
  `GATE_SCRIPT_PATTERNS`; changing a pinned R2 file moves the root lock, so the
  current effective C0 is larger than the three-pattern classification. This
  is a conservative implementation, not yet the C0-C/C0-S split.
- `src/change_harness/root/grants.py` has a separate non-delegable
  `PROTECTED_PATH_PATTERNS` barrier; it does not yet equal the canonical C0-C
  manifest.
- `policy/roles.py` now routes `C0` with 2 reviewers + per-change root and
  verifier/adjudicator/merger roles; there is no separate C0-Scoped profile.
  The shipped self-policy now declares `c0_approval` with root_threshold=2 and
  seat_threshold=2; without a verified live binding and nonce store it fails
  closed. The legacy `c0_delegation` branch is guarded off and does not
  independently verify signatures/quorum. The live C0 path still lacks an
  active root and required verdict, so C0 is not live.
- The live ruleset requires only `test`, `test-311`, and `ledger-integrity`;
  it does not require the verdict/root-approval check and still has an
  `always` bypass. C0 is therefore a **declared** control, not live
  enforcement, until #672-style authority is applied.
- The trusted install/test closure is incomplete: test/import startup hooks
  and configuration (root `setup.py`, `setup.cfg`, `conftest.py`, `.pth`,
  `sitecustomize`/`usercustomize`, `pytest.ini`, `tox.ini`, `pyproject.toml`)
  are now classified C0 in the self-policy, but evidence package
  initializers/imports, review/hosts closure, executable ceremony hooks and
  dependency lockfiles remain not fully pinned.

## Critical review findings (2026-12-12)

The 2026-12-12 lease-model alignment (`#905`) deliberately removed C0 standing
grants. The critical review found and resolved these design inconsistencies:

- **ADR 0002/0005 drift — corrected.** Both still described C0-scoped as a
  root-signed standing-grant delegation. They are amended to the canonical
  model: R3 may use a root-signed standing grant; C0-C and C0-S both require a
  per-change root threshold plus two C0-scoped seats. No C0 standing grant.
- **C0-C wording — corrected.** "Cannot be changed by a C0-scoped quorum" was
  ambiguous; the rule is "not by a standing grant or a C0-scoped seat quorum
  alone" and the per-change root threshold is still required.
- **C0-S is not autonomy — clarified.** It is a bounded policy/schema scope,
  not a delegated C0 authority path. The rings differ by scope and invariant
  checks, not by a lower approval bar. Autonomy for non-C0 changes remains
  R3/standing-grant and R0-R2.
- **Open implementation gaps** (not resolved by the model): root-threshold and
  seat-proof nonce replay, the root-signed C0-C manifest, the lock split,
  required verdict/docs-only coverage, and D-13 local key custody.

Acceptance for the design: no C0 standing grant is accepted; C0-S cannot expand
C0-C or lower `default_risk`; R3 grants cannot cover C0; a C0 change without
the per-change root threshold plus two distinct C0-scoped seats fails closed.

`src/change_harness/root/c0_approval.py` contains the per-change approval rules
(two root proofs, two distinct C0-scoped seats with at least one verified
independent/security seat, verifier provenance digest binding, expiry, nonce
replay, wrong payload). `verify.py` has a `c0_approval` policy branch that requires a verified
live binding; the shipped self-policy declares it with 2/2 thresholds, but no
root-signed manifest/seat registry/live verdict exists. It is not live C0.

## Migration order

1. Freeze the C0-C kernel boundary and generate a root-signed C0-C manifest ([manifest design](c0-critical-manifest.md)).
2. Split the monolithic gate lock into the C0-C manifest and an R2 integrity
   manifest; stop treating ordinary R2 pin moves as root changes.
3. Move policy/schema/verifier configuration into the C0-S per-change path and wire
   signature/quorum/invariant verification.
4. Move ordinary gate adapters, tests, scripts and product paths to R2 with
   explicit evidence and sandboxing.
5. Make the required verdict/documentation check live before claiming any C0
   enforcement; keep C0-S disabled until its verification is real.

Until steps 1-5 land, the current conservative policy remains in force. This
page is the canonical target; code and policy comments should link here rather
than redefine C0 independently.
