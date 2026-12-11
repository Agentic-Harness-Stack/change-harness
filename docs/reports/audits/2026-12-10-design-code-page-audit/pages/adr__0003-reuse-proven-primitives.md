# Page audit: docs/adr/0003-reuse-proven-primitives.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (accepted normative decisions; no implementation-status section)
Audit state: code-verified
Doc reader: batch2-doc-1 (Doc Reader)
Code verifier: Kilo (batch2-verify-pair-1, independent)

## Verification basis

- Read: `docs/adr/0003-reuse-proven-primitives.md`, `src/change_harness/evidence/intoto.py`, `src/change_harness/policy/policy.py`, `src/change_harness/policy/identity.py`, `src/change_harness/verification/admission.py`, `src/change_harness/verification/verify.py`, `src/change_harness/review/merge_queue.py`, `tools/opa_shadow.py`, `policies/parity/README.md`, `policies/parity/policy.rego`, `upstream/README.md`, `upstream/pins.yaml`, `root/trust-policy.json`, `root/gates.lock`, `.github/workflows/ci.yml`, `pyproject.toml`.
- Working tree is at `c632d80` (base plus three commits); the ADR, policy, source, and test files cited here are unchanged from base `2420fd8a`. `root/gates.lock` differs only in pin digest values between base and HEAD; the conflict markers cited in ADR 0004 exist at both.
- Tests run (read-only, `PYTHONPATH=src`): `python3 -m unittest tests.unit.test_intoto -v` -> 9 tests OK; `tests.unit.admission.test_identity` -> 21 OK; `tests.unit.admission.test_merge_queue tests.unit.admission.test_merge_queue_conformance` -> 41 OK; `tests.test_upstream_check` -> 22 OK; `tests.test_policy_parity` -> 13 OK.
- OPA/Conftest binaries are not installed locally; their invocation is verified from the pinned CI workflow (`.github/workflows/ci.yml:486-519`), not by a local `opa`/`conftest` run.
- Live controls: no external live control is needed for this ADR; trust-root and queue claims are checked against repository artifacts.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| A1 | "Adopt the in-toto Statement v1 envelope; keep a custom predicate until a faithful SLSA mapping is verified." (L9) | schema/behavior | current (normative) | `src/change_harness/evidence/intoto.py:10-11` defines `https://in-toto.io/Statement/v1` and `https://changeharness.dev/evidence/v0.1`; `:124-126` emits `_type` and `predicateType`. `tests.unit.test_intoto` (9 tests) asserts the envelope and custom predicate. No `slsa.dev/provenance` predicate exists in `src/`, `tests/`, or `tools/`. | verified | Custom predicate is explicit; no unverified SLSA claim. |
| A2 | "Use OPA as the policy authority and Conftest as the policy test harness; do not use Gatekeeper/Kyverno for source admission." (L10) | authority/architecture | current (normative) | `tools/opa_shadow.py:4-6` says the OPA run "never becomes the admission authority" and "the Python classifier ... remains the gate"; `policies/parity/README.md:3-4,9-11` repeats the shadow-only status. `.github/workflows/ci.yml:490-498` runs OPA shadow/parity and `:511-519` runs Conftest, so Conftest is the test harness. No Gatekeeper/Kyverno runtime config exists (only `tools/oss_candidates.json` and design prose). | contradicted | OPA authority is not implemented; the Python classifier is the authority. Gatekeeper/Kyverno absence is true. |
| A3 | "Adopt SPIFFE/SPIRE identities for agents/services; adapt GitHub/GitLab OIDC as bootstrap/normalization." (L11) | identity/architecture | current (normative) | `src/change_harness/policy/identity.py:100-136` normalizes GitHub/GitLab OIDC claims and only recognizes a `spiffe://` subject as an optional `spiffe_id`; `tests.unit.admission.test_identity:220-228` covers the pass-through. No SPIRE/SPIFFE issuance, SVID verification, or workload API exists in `src/`, `scripts/`, `gate/`, or `deploy/`. `docs/design/research/prior-art.md:97,110-111` records SPIFFE as backlog/deferred. | not-found | OIDC normalization is implemented; the SPIFFE/SPIRE identity adoption is not. |
| A4 | "Adopt TUF-shaped root/targets/snapshot/timestamp metadata for gates, policies, and revocations." (L12) | schema/architecture | current (normative) | `root/trust-policy.json:1-24` carries schema/epoch/validity/root fingerprint and evidence/permit keys, not TUF `root`/`targets`/`snapshot`/`timestamp` roles. `root/gates.lock` and `root/revocations.json` are not TUF metadata. `docs/design/research/prior-art.md:76` states "adopt TUF's root/timestamp lifecycle as a model, not a runtime"; no targets/delegation/snapshot claim. | not-found | Only a root/timestamp-like signed policy exists; four-role TUF metadata is absent. |
| A5 | "Adapt Bors/Zuul/Prow/GitHub candidate-tree semantics behind a provider-neutral MergeQueuePort." (L13) | architecture/path | current (normative) | `src/change_harness/review/merge_queue.py:174-184` defines `MergeQueuePort` with `enqueue`, `plan`, `merge`, `advance_base`; `:210-280` implements `SerialMergeQueue`; `src/change_harness/merge_queue.py:1-20` keeps the compatibility path. `tests.unit.admission.test_merge_queue` and `test_merge_queue_conformance` (41 tests) pass. | verified | Provider-neutral port exists; queue decisions are explicitly not merge permits (`:5,107`). |
| A6 | "Do not use agent orchestration frameworks as authority." (L14) | authority | current (normative) | `pyproject.toml:32` has `dependencies = []`; no orchestration framework is imported in `src/change_harness/` or `services/control-plane/pyproject.toml`. Admission authority is computed from signed permits/evidence in `src/change_harness/verification/verify.py`, not from an agent framework. | verified | Absence-based verification; no framework dependency or authority call site found. |
| A7 | "External dependencies require license/security/version pinning and a parity test before authority switch." (L19) | process/authority | current (normative) | `upstream/pins.yaml` records version/ref/commit/digest/license/owner/expiry for active pins; `upstream/README.md:20-56` documents the fail-closed field contract. `tests.test_upstream_check` (22 tests) enforces it. `policies/parity/cases.json` plus `tools/opa_shadow.py` provide the OPA parity test; `.github/workflows/ci.yml:498` runs bundle parity. | verified | Pin metadata is enforced. No authority switch has occurred, so the "before authority switch" condition is satisfied vacuously. |
| A8 | "The local classifier remains a shadow oracle during migration; it is not a second authority." (L20) | authority/behavior | current | `tools/opa_shadow.py:5-6` and `policies/parity/README.md:9` say the Python classifier "remains the gate"; `src/change_harness/verification/admission.py:526-562` re-derives risk with `policy.classify` before admitting. The local classifier is the sole policy authority, not a shadow oracle. | contradicted | Current authority roles are inverted relative to the ADR sentence; OPA is the shadow. |
| A9 | "No vendor queue or agent framework becomes the trust root." (L21) | authority | current (normative) | `src/change_harness/review/merge_queue.py:5,107` says a queue decision "is not a merge permit and must not authorize an external write by itself." `root/trust-policy.json:1-24` and `root/gates.lock` anchor root/permit/evidence keys; no vendor queue or agent framework is imported as authority. | verified | Trust root remains repository/root-owned; vendor APIs are adapters only. |

## Findings

- `A2`/`A8`: the page describes the intended migration state, not current behavior. OPA is a shadow implementation and the Python classifier is the admission authority (`tools/opa_shadow.py:4-6`; `policies/parity/README.md:3-4,9-11`). Either implement the OPA authority switch with a signed/pinned bundle and rollback, or mark A2/A8 as target/deferred. This is an implementation gap against the accepted ADR.
- `A3`: OIDC normalization and an optional `spiffe_id` field exist, but there is no SPIFFE/SPIRE runtime, SVID verification, or workload identity. The claim's first half is not implemented; the second half is present. `docs/design/research/prior-art.md:97,110-111` already records SPIFFE as deferred.
- `A4`: no TUF four-role metadata exists for gates, policies, or revocations. The repository has a signed trust policy plus epoch/validity fields, which is modeled on root/timestamp concepts but is not TUF `targets`/`snapshot`/`timestamp` metadata. This is a target/implementation gap.
- `A5`, `A7`, `A9`: verified. The merge queue is a local provider-neutral primitive and not a permit; upstream pins carry license/provenance/expiry and are checked; no vendor queue or agent framework is the trust root.
- `A6`: verified only in the negative/absence sense. The repository contains no orchestration-framework dependency or authority path, but a negative cannot be exhaustively proven from one tree.
- Target claims correctly not implemented: `A3` (SPIFFE/SPIRE) and `A4` (TUF four-role metadata); `A2`/`A8` are treated as current by the page but are also not implemented as described.
- Unverifiable from this tree: the future "before authority switch" condition in `A7`; exhaustive absence of every possible orchestration framework in `A6`/`A9`.

## Proposed disposition

- `drift_type`: proposed `implementation-gap` for A2, A3, A4, and A8 (accepted ADR decisions vs shipped state), with `sync-drift` for the A2/A8 wording that presents the shadow/authority relationship as current. No drift for A1, A5, A6, A7, A9.
- `design_disposition`: proposed `keep-current` for the adoption decisions, plus `repair-doc` to label A2/A3/A4/A8 as target/deferred and to state that the Python classifier is currently the policy authority. Do not silently rename the decisions; make the implementation status explicit.
- `repair_target`: both (doc status labels; implementation if the owner continues the OPA/SPIFFE/TUF adoption).
- `owner_decision`: yes (whether to prioritize OPA authority, SPIFFE/SPIRE, and TUF metadata, or formally defer them in the ADR).
- Next action: ADR owner to add an implementation-status section; implementation owner to either land the OPA authority switch and identity/TUF controls or record them as deferred with an ADR status change.

## Repair applied 2026-12-11T02:40Z

OPA/SPIFFE/TUF implementation-status labels added.
