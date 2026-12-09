# ADR 0004: C0 minimization to gate, root, and security boundaries

## Status

Accepted. Amended by ADR 0036 (2026-12-08): the C0 path list in §Decision is
superseded by ADR 0036 and `policies/change-harness.policy.json`. C0 is now the
minimal trust base (`root/**`, `spec/**`, `.github/workflows/**`); gate code,
policy material, and build inputs are R2 but pinned, so a change is C0 by
composition through `root/gates.lock`. The minimization principle, migration
rule, and fail-closed default remain in force. The R0-only gate remains the
current containment.

## Context

`src/**` was previously listed as a whole in C0. That made every product module a constitutional change, even modules such as forge adapters, the CLI, reports, and merge-queue plumbing that cannot alter how a change is classified, admitted, verified, signed, or recorded.

C0 exists to protect the decision boundary. A blanket `src/**` rule obscured which files actually require root authority and weakened the signal that C0 is for gate-critical code.

## Decision

C0-critical remains explicit and includes:

- gate, root, and security paths: `.github/**`, `root/**`, `scripts/**`, `spec/**`, `policies/**`, `profiles/**`, `Makefile`, `pyproject.toml`, `AGENTS.md`, `SECURITY.md`, `.kilo/**`, `kilo.json`, and lockfiles;
- build/test execution hooks (conftest, pytest plugins, `.pth`, customizers);
- gate-critical modules under `src/change_harness/`: `verification/verify.py`, `verification/permit.py`, `verification/signature.py`, `policy/policy.py`, `verification/admission.py`, `verification/attestation.py`, `verification/runtime.py`, `verification/verification.py`, `policy/roles.py`, `root/grants.py`, `evidence/artifact.py`, `verification/ledger.py`, `verification/verify_profile.py`, `evidence/intoto.py`, `evidence/dsse.py`, and `policy/identity.py`.

Ordinary product modules under `src/change_harness/` classify as R2, not C0. Examples include `hosts/forge.py`, `hosts/github_forge.py`, `hosts/gitlab_forge.py`, `cli/main.py`, `report.py`, and `review/merge_queue.py`, unless they are explicitly promoted after gaining gate authority.

This does not open autonomy. `default_risk` stays `C0`, so an unrouted path still fails closed to C0. `risk_ceiling` stays `R0`, and R1, R2, and R3 remain `auto_merge: false` in `root/authority.yaml`. R1/R2 are still blocked by the gate.

## Migration rule

Do not lower protection until admission, agent quorum, deterministic verification, merge-queue/candidate-tree recheck, and the secret/environment boundary are wired and independently tested.

- Moving a module between R2 and C0 is a policy change: update the policy, parity corpus, and tests together.
- A module that gains gate, policy, signing, verification, admission, identity, or evidence authority must be promoted to C0 before that authority ships.
- A new gate-critical path must be explicitly C0; the fail-closed default is a backstop, not a classification decision.
- Removing an explicit C0 rule requires the same root approval as changing the C0 set.

## Consequences

- Routine product work is classified as R2 instead of being mislabeled C0, but it remains unmergeable under the current R0-only gate.
- C0 now names the files that can change classification, admission, verification, signing, identity, or evidence.
- The fail-closed default is unchanged. New, unknown, and Dockerfile-style paths remain C0 because they do not match a lower rule.
- This is a classification and visibility change, not a reduction in merge authority.
