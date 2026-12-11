# Page audit: docs/design/admission/c0-standing-grants.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (explicitly not current enforcement; v0.1 is ADR 0040)
Audit state: design-judged
Doc reader: Kilo (batch4-target-3)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit and correct. The page opens with "Target design, not current
enforcement. v0.1 is ADR 0040; standing C0 grants are not live" (L3), and the
implementation section states "Engine exists; live path absent" (L56). The page
does not present grants as live. The defects are inside the target contract and
its implementation section, not in the current/target label.

Code evidence is read at base `2420fd8`; the working tree is `c632d80`.
Post-base changes are noted only where they move a dependency.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Target design, not current enforcement. v0.1 is ADR 0040; standing C0 grants are not live." (L3) | status | target | Same page L3, L56; `root/authority.yaml:20-24` (R0-only preview; R1-R3 blocked); ADR 0040 remains current. | verified | Correct target label. |
| C02 | "R0-R3: agent-native path; no human per PR. R3 uses a root-signed standing grant plus independent reviewer attestations." / "C0-scoped: allowed only inside a root-signed standing grant, with two independent reviewer seats ... and deterministic evidence." / "C0-critical: gate/verifier/root/signing keys/agent permissions/required checks. Per-change root signature or explicit root bypass; no standing grant can delegate it." (L10-12) | authority/classification | target | `docs/adr/0005-human-minimal-operating-policy.md:28-31,41-43`; `docs/adr/0002-agent-native-authority.md:12-14`; `src/change_harness/review/review_policy.py:105-133`. | verified | The layers match ADR 0002/0005. The live path does not exercise them. |
| C03 | Standing-grant example: `schema`, `grant_id`, `issued_by`, validity, scopes with `risk: C0-scoped`, `required_seats`, `require_distinct_vendor: true`, and `forbidden_paths` (L16-35). | schema/fields | target | `spec/admission/schemas/standing-grant.schema.json:7,18-33` has `additionalProperties: false` and allows only `paths`, `risk`, and `required_seats` in a scope; `require_distinct_vendor` is not a schema property. `root/standing-grants.example.json:1-11` omits it. | contradicted | The page's own example is not schema-valid. The page also says credential/trust-domain fields are not enforceable (L41), so `require_distinct_vendor` is a dead target field or needs a verified field and an enforcement path. |
| C04 | "Target: the C0 path is matched against signed, unexpired grants from `root/`." / "If no grant: fail closed (current behavior)." (L39-40) | authority/behavior | target/current | `src/change_harness/verification/verify.py:1798-1800` refuses when `base_policy["c0_delegation"]` is absent; `policies/change-harness.policy.json` has no `c0_delegation` key; `root/standing-grants.json` is absent. Current behavior is fail closed. | verified | Current fail-closed behavior is correct. No live grant path exists. |
| C05 | "If grant: require two reviewer attestations (distinct principal/seat plus the claim fields actually present ...), no test-file changes ... signed evidence, and a valid report." (L41) | authority/quorum | target | `src/change_harness/root/grants.py:174-241` requires a grant signature, a validity window, at least two distinct C0-scoped seats, and `quorum_ok`; `:244-275` checks distinct seats/principals/key ids. It does not verify attestation signatures or recompute quorum. | partial | Seat/principal distinctness is implemented for the C0 grant path. Signed evidence/report and no-test-change are target only (see C11/C12). |
| C06 | "C0-critical always fails without a per-change root approval." (L42) | authority/behavior | target | `_c0_delegation_errors` (`verify.py:1798-1885`) checks changed paths and the grant, but has no C0-critical risk-label rejection. `src/change_harness/review/r3_seats.py:517-522` rejects C0/C0-critical grant risks, but that is R3 readiness, not the admission path. The hard-protected list (`grants.py:30-82`, `verify.py:26-43`) omits `.kilo/agent/**` and `tests/`. | contradicted | A grant can declare a C0-critical scope over a non-protected path and the live delegation path does not reject the risk label. The page's hard C0-critical guarantee is not structural today. |
| C07 | "The grant and quorum cover reviewer seats only. Author and fixer identity, vendor, model, framework, and context are not grant fields or quorum inputs. Self-review prevention is out of scope." (L52) | authority/policy | target | `docs/adr/0009-author-agnostic-admission.md:22,26,28`; `spec/admission/schemas/attestation.schema.json:8-28` (seat/principal/vendor/model/framework/context, no author); grant schema has no author fields. | verified | Consistent with ADR 0009. |
| C08 | "Engine exists; live path absent. `src/change_harness/root/grants.py` implements grant signing/verification and `verification/verify.py` delegates a C0 check." (L56-57) | implementation-state | current | `grants.py:163-300` (`load_grants`, `authorize_c0`, `verify_grant`) implements loading and verification, not signing; signing is the ceremony script `scripts/ceremony/root_sign_grants.ps1:26-45`. `verify.py:1796-1878` imports and evaluates the grant path. Unit coverage exists (`tests/unit/admission/test_grants.py`, `test_c0_delegation.py`). | partial | The engine exists; "signing" is external to `grants.py`, and the path is not wired to a live grant. |
| C09 | "The admission verifier reads `base_policy["c0_delegation"]`; no live admission loader reads `root/standing-grants.json` (`review/r3.py` reads it only for R3 readiness), and no such file or policy key is live." (L59-61) | behavior/path | current | `verify.py:1798`; `src/change_harness/review/r3.py:685` reads `root/standing-grants.json` for readiness; `root/standing-grants.json` is absent; `policies/change-harness.policy.json` has no `c0_delegation`. | verified | Correct current gap. |
| C10 | "`trusted_evidence.py` passes `grant_verifier=None`, so the live path does not verify a grant." / "the verifier trusts policy-provided `quorum_ok`/`seats` and does not verify attestation signatures or recompute quorum in this C0 path." (L62-65) | authority/quorum | current | `scripts/trusted_evidence.py:1295-1304` passes `grant_verifier=None`; `verify.py:1866-1874` passes `delegation.get("quorum_ok")` and `delegation["seats"]` directly to `verify_grant`. No attestation signature check occurs in `_c0_delegation_errors`. | verified | The page accurately describes the current gap. |
| C11 | "credential/trust-domain distinctness is not enforceable because `Attestation` has no such fields" (L66-67). | schema/fields | current | `spec/admission/schemas/attestation.schema.json:8-28` requires seat/principal/vendor/model/family/framework/context but has no credential or trust-domain field; ADR 0009:22 says the same. | verified | Accurate. Vendor/model/framework/context are self-reported claims, not credential/trust-domain evidence. |
| C12 | "`tests/` is not in the protected-prefix set, so 'no test-file changes' is not structurally enforced." (L67-68) | path/classification | current | `src/change_harness/root/grants.py:30-82` has `root/`, `.github/`, `spec/`, `policies/`, `gate/`, selected source modules, and `scripts/ops/build_action_bundle.py`; `tests/` is absent. `verify.py:26-43` repeats the same list. | verified | Correct. The policy has a `test_paths` key (`policies/change-harness.policy.json`), but the grant barrier does not use it. |
| C13 | "To make this real: choose one root-grant delivery path (artifact vs policy embedding), verify its signature/scope/expiry and recompute quorum, remove or extend the credential/trust-domain requirement, and enforce the no-test-change boundary. Keep C0-critical root-only." (L70-74) | design/prerequisite | target | Same page L70-74; no live loader or policy key; `verify.py` currently accepts policy-provided quorum/seats. | not-applicable | Correct prerequisite list. It is not an implementation claim. |
| C14 | "This is the minimal-human path; it does not remove root." (L76) | design/authority | target | Page L76; ADR 0002/0005 retain root authority and C0-critical per-change root. | verified | Correct design boundary. |

## Findings

- The target labeling is correct and the page is unusually honest about the
  live gap. The engine (`grants.py`) is real, but there is no live grant file,
  no `c0_delegation` policy key, and the production verifier passes
  `grant_verifier=None`.
- `C03` is an internal contract defect: the example uses
  `require_distinct_vendor`, which the v0.1 schema rejects because scope objects
  are `additionalProperties: false` and the field is not defined. The same page
  says credential/trust-domain fields are not enforceable (C11). The page must
  either remove the field or add it to the schema and to a verifier that can
  check it; the current wording cannot be implemented as written.
- The grant object is missing the fields ADR 0005 requires: `revocation_epoch`,
  policy binding, and evidence binding (`docs/adr/0005...:31`). The schema
  (`standing-grant.schema.json:9-44`) has only validity, scopes, seats,
  forbidden paths, and a signature. Root rotations therefore cannot invalidate
  grants, and the root-lifecycle page's "grants invalid after rotation" rule
  (`root-manifest-lifecycle.md:233`) has no field to carry the epoch.
- `C06` is a security gap, not just an implementation gap. The live delegation
  path has no explicit C0-critical risk check; `r3_seats.py` validates the risk
  label only in the R3-readiness path. The hard-protected path table covers
  `root/`, `.github/`, `spec/`, `policies/`, `gate/`, and selected modules, but
  not `.kilo/agent/**`, `tests/`, or all "agent permissions" surfaces. A grant
  that omits its own `forbidden_paths` can therefore reach some C0-critical
  classes.
- `C05`/`C10`: the engine checks seat/principal/key-id distinctness, but the
  seats and `quorum_ok` come from the policy document, not from verified
  attestations. The page correctly says so. This is not safe to wire as-is.
- The page's `forbidden_paths` example lists `.kilo/agent/**` (L33), but the
  code's hard-protected table does not. The safety property depends on the
  grant author remembering the list, which is exactly what the hard table is
  meant to prevent.
- Target claims correctly not implemented (not stale): the signed live grant
  path, policy-independent quorum recomputation, no-test-change enforcement,
  and C0-critical risk rejection. C03 is contradicted by the schema, not merely
  unimplemented.

## Dependencies and blockers

- ADR 0002 target authority and ADR 0005 policy are accepted, but ADR 0005's
  rollout wording is already in conflict with ADR 0042 (separate page finding).
- A root ceremony and an active root; #672's verdict/root-approval control is
  not live (`docs/program-status.md:8-10`; `root/authority.yaml:20-24`). No
  root means no signed grant can be issued in the reference deployment.
- A live grant delivery decision (artifact vs policy embedding), a
  `c0_delegation` policy key or file loader, and a verifier that recomputes
  quorum from verified attestations.
- Grant schema changes for `revocation_epoch`, policy/evidence bindings, and a
  consistent distinct-vendor/trust-domain field if the page keeps the claim.
- Hard-protected additions for `tests/`, `.kilo/agent/**`, and the full
  C0-critical path set, plus a C0-critical risk-label rejection in the
  admission path.
- Attestation signature verification and a quorum recomputation path; the
  current C0 path trusts policy-provided values.
- R3 readiness (`review/r3.py:685`) already expects
  `root/standing-grants.json`; that artifact and its signing ceremony are
  absent.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | Delegated C0 execution is the right way to minimize human involvement without giving agents root; the grant/quorum shape is coherent. |
| Authority/security fit | adequate | Root-signed scopes, expiry, hard path barriers, and distinct seats fit the trust model. C0-critical rejection, attestation verification, and epoch binding are missing. |
| Advancedness | strong | Scoped grants, two-seat quorum, structural path barriers, and author-agnostic reviewer rules are advanced. |
| Dependency readiness | weak | No live grant, no `c0_delegation`, no root, no #672, and no verified-quorum path. |
| Operability | weak | The live deployment is R0-only; grant issuance/rotation and C0-critical handling are target only. |
| Alternatives | adequate | ADR 0002/0005 provide the root-only fallback and reviewer-quorum alternative; the page itself does not enumerate alternatives. |
| Cost/benefit | high but gated | The value is high (fewer per-PR humans), but the remaining work spans schema, verifier, root ceremony, and admission wiring. |

## Proposed disposition

- `recommendation`: **implement-later** (keep the standing-grant/quorum model;
  do not wire it live until the contract repairs and root/#672 exist).
- `drift_type`: `valid-unimplemented` for the live engine/grant path plus
  `design-gap` for C03, C06, and the missing epoch/policy/evidence fields.
- `repair_target`: both. Page/schema repairs for the example and field list;
  implementation for the live loader, verified quorum, and C0-critical
  rejection.
- `owner_decision`: yes for the grant contract, the C0-critical path table, and
  any live delegation of C0-scoped authority.
- Prerequisites: (a) remove `require_distinct_vendor` or add it to the schema
  and a verifier that can check it; (b) add `revocation_epoch`, policy binding,
  and evidence binding to the grant object, or remove the corresponding ADR
  0005/root-lifecycle claims; (c) add `tests/`, `.kilo/agent/**`, and the full
  C0-critical surface to the hard barriers and reject C0-critical grant scopes
  in the admission path; (d) choose the artifact-vs-policy delivery path and
  add a live loader/policy key; (e) verify attestation signatures and recompute
  quorum from attestations, not policy-supplied values; (f) complete the root
  ceremony and apply #672; (g) add the no-test-change rule.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-04.
- **Pages/claims**: `design/admission/c0-standing-grants` C03-C06, C09-C12;
  related `adr/0005` C05/C06, `design/authority/root-manifest-lifecycle`,
  `spec/admission/schemas/standing-grant.schema.json`,
  `src/change_harness/verification/verify.py`,
  `src/change_harness/root/grants.py`.
- **Decision requested**: Repair and accept the standing-grant contract, or
  keep C0 root-only until the grant epoch/attestation/C0-critical gaps are
  closed?
- **Options**:
  - A. Repair the contract first (epoch/policy/evidence fields, verified
    quorum, C0-critical rejection, test/agent path barriers), then implement the
    live path after the root ceremony and #672.
  - B. Keep C0 root-only and do not build the standing-grant path until the
    root lifecycle and verified-attestation dependencies exist.
  - C. Keep the target page but drop `require_distinct_vendor` and the
    no-test-change claim, and defer those capabilities.
- **Evidence**: C03 schema rejection; C06 no C0-critical risk check; C10
  policy-provided quorum; C11 no credential/trust-domain fields; C12 no tests
  barrier; no live grant/`c0_delegation`; R0-only authority.
- **Recommendation (proposed)**: A, with C06 and the epoch fields as the first
  repairs; do not wire the live path before #672 and the root ceremony.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  delegated C0 authority and the root ceremony.

## Current-main revalidation 2026-12-10T15:30Z

**Basis.** Live `main` is `dd7ea5e3d7a1f0a8fa4ae17d8db1d29ce3d45c14` (PR #812) per `git ls-remote`; the task pin `91e32e7` is its parent and the clean worktree `/tmp/kilo/ch-audit-current` is at `91e32e7`. The grant engine, schemas, policy, verifier, and workflow files cited below are byte-identical between the two heads; live main changes only `root/gates.lock`, policy calibration, the WorkBuddy relocation, and docs. Read-only live checks at 15:31Z: no `root/standing-grants.json`, no `c0_delegation` policy key, repository variables only `CI_RUNNER_LABELS`, no `admission` environment variables, zero repository secrets, 10 environment secrets, main ruleset without code-owner review/approvals and with an always-on `User` bypass, ledger ruleset empty. Tests: `tests.unit.admission.test_grants` and `test_c0_delegation` pass inside the 152-test admission/grant/permit run (`Ran 152 tests ... OK`). `root/gates.lock` parses at both heads; pins match their trees.

| Claim | Current status | Revalidation evidence |
|---|---|---|
| C01 target label | remains **verified** | ADR 0005 now explicitly says ADR 0040 is the current v0.1 authority and the policy is target (`docs/adr/0005-human-minimal-operating-policy.md:5-10`); `root/authority.yaml:20-24` remains R0-only; no live grant exists. |
| C02 classification | remains **verified** | ADR 0005 decisions still carry the R0-R3 / C0-scoped / C0-critical split (`docs/adr/0005-human-minimal-operating-policy.md:42-57`); ADR 0002 unchanged; `src/change_harness/review/review_policy.py:105-133`. The page's "independent reviewer" wording still differs from ADR 0009's "distinct claimed seats" rule (same sibling issue as role-contract C60). |
| C03 grant example | remains **contradicted** | `spec/admission/schemas/standing-grant.schema.json` still has `additionalProperties:false` on scope objects (`:19-35`) and no `require_distinct_vendor`; `root/standing-grants.example.json` still omits it. The page example remains schema-invalid. |
| C04 fail-closed current behavior | remains **verified** | `policies/change-harness.policy.json` still has no `c0_delegation`; `src/change_harness/verification/verify.py:1798-1800` still refuses without it; no `root/standing-grants.json`. |
| C05 grant/quorum content | remains **partial** | `src/change_harness/root/grants.py:174-241,244-275` still checks signature, validity, two distinct C0-scoped seats, and `quorum_ok`, but not attestation signatures or recomputed quorum; `verify.py:1866-1874` still passes policy-provided `quorum_ok`/`seats`. |
| C06 C0-critical guarantee | remains **contradicted / security gap** | Neither `grants.authorize_c0` nor `verify._c0_delegation_errors` rejects a `C0-critical` scope risk (`src/change_harness/root/grants.py:174-241`; `src/change_harness/verification/verify.py:1777-1878`). `src/change_harness/review/r3_seats.py:519-522` rejects C0/C0-critical only in the R3-readiness path. The hard-protected tables still omit `tests/`, `.kilo/agent/**`, and the full C0-critical surface (`grants.py:30-82`; `verify.py:26-43`). |
| C08 engine/signing | remains **partial** | `grants.py:163-300` loads and verifies grants; it does not sign them. Signing remains in `scripts/ceremony/root_sign_grants.ps1:26-45`. |
| C09 live loader | remains **verified gap** | `verify.py:1798` still reads `base_policy["c0_delegation"]`; no live loader reads `root/standing-grants.json`; the file and policy key are absent. |
| C10 grant verification in live path | remains **verified gap** | `scripts/trusted_evidence.py:1300` still passes `grant_verifier=None`; `verify.py:1866-1874` still trusts policy-provided quorum/seats; no attestation signature check in `_c0_delegation_errors`. |
| C11 schema fields | remains **verified** | `spec/admission/schemas/attestation.schema.json:7-50` still has no credential/trust-domain field; ADR 0009:22 still says the same. |
| C12 tests barrier | remains **verified gap** | `tests/` is still absent from `grants.PROTECTED_PATH_PATTERNS` (`:30-82`) and `verify._NON_DELEGABLE_PREFIXES` (`:26-43`); the policy's `test_paths` is still unused by the grant barrier. |
| C13 prerequisites | remains **correct**, not implemented | No live grant loader, verified quorum, or anti-test-change barrier exists. The new permit candidate-tree work (#773) does not change this path. |
| C14 root retained | remains **verified** | ADR 0002/0005 and `root/authority.yaml` still retain root authority and per-change C0-critical approval. |

### Fixed

- The ADR 0005/ADR 0042 rollout conflict named in the base report's dependencies is fixed at current main: ADR 0005 now states ADR 0040 is current and ADR 0005 is target (`docs/adr/0005-human-minimal-operating-policy.md:5-10`), and ADR 0042's 2026-12-10 clarification allows a consumer R2 ceiling without claiming R3 (`docs/adr/0042-final-state-authority-and-rollout.md:3-5,65-77`). It is not a page-claim fix, but it removes one dependency blocker.
- `root/gates.lock` conflict markers are gone and the lock parses with matching pins at both heads (see the keyless/transparency addenda).

### Remaining

- `C03`: remove `require_distinct_vendor` from the example or add it to the schema and to a verifier that can check it; the current page cannot be implemented as written.
- `C06`: add an explicit C0-critical risk rejection to the admission delegation path and extend the hard-protected barrier to `tests/`, `.kilo/agent/**`, and the full C0-critical surface.
- Grant schema is still missing `revocation_epoch`, policy binding, and evidence binding required by ADR 0005, so root rotation cannot invalidate grants and the root-lifecycle "grants invalid after rotation" rule has no carrier.
- `C05`/`C10`: verify attestation signatures and recompute quorum from attestations instead of trusting policy-supplied `quorum_ok`/`seats`.
- `C09`: choose the artifact-vs-policy delivery path and add a live loader/policy key; complete the root ceremony and apply #672.
- `root/revocations.json` describes "keys, grants, and seats" revocation, but neither `authorize_c0` nor `verify_quorum` reads it; only permit/root keys and the epoch floor are checked in the admission CLI path (`src/change_harness/verification/verify.py:304-346,382-442,1293-1294`). Grant and seat revocation remain unenforced.

### New

- No new page contradiction was introduced by current main. ADR 0005 is now explicitly target rather than current, which strengthens the page's own "target, not current" label; the implementation and schema gaps are unchanged. The permit v0.2 candidate-tree change is on the permit path, not the C0 grant path.
