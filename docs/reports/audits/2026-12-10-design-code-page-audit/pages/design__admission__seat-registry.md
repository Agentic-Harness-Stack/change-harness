# Page audit: docs/design/admission/seat-registry.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: target (the page says target design and not a current implementation claim)
Audit state: code-verified
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: the header is explicit: "Status: **target design**, 2026-12-10" and
"not a current implementation claim" (L3-5). Section 8 separately states the
current/target boundary (L150-157). The page does not present the v1 registry as
live. The main label defect is a field-name conflict: the target registry uses
`provider` (L60, L79, L98, L101), while the current registry, attestation, and
role contract use `vendor` (`src/change_harness/verification/attestation.py:106`;
`spec/admission/schemas/attestation.schema.json:24-29`).

## Claims

Status vocabulary: `verified` = checked against code/tests/artifacts at base;
`contradicted` = false at base or conflicts with another current/target artifact;
`not-found` = named artifact/behavior does not exist; `not-applicable` = target
statement with no implementation expected, with label/dependencies checked.

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: **target design**, 2026-12-10 ... This is a design contract for the root-signed seat/identity registry ... It is not a current implementation claim." (L3-5) | status | target | Page L3-5; `src/change_harness/custody/registry.py:1-25` (current `change-harness/seat-registry/v0.1`); `root/seat-registry.example.json:1-20` (example only); `docs/operations/r1/r1-readiness.md:32-33` (no live registry) | verified | Label is correct. |
| C2 | Without a registry: reviewers can self-register or change their claims; "independent" is a string comparison; functionary maps cannot tell verified from claimed; revocation has no identity object; R1/R2 quorum cannot be deterministic (L18-25). | problem/current gap | current | Current loader binds `(seat, principal)` to vendor/model/framework/context and one key/identity (`custody/registry.py:1-25,147-168`); quorum compares self-reported strings (`verification/attestation.py:333-365,512-544`); no functionary map; `root/revocations.json` is empty and not consumed by reviewer quorum | verified | The gap is real; the current registry is a binding list, not the target identity/trust-domain object. |
| C3 | In scope: root-signed `SeatRegistry` with identities, keys, provider/model/framework/context claims, trust-domain/credential refs (target), revocation; digest/version/epoch bound into policy, attestation, evidence, permit; claimed vs verified rules; rotation/revocation (L32-38). Out of scope: new IdP/VC-DID stack, agent self-registration, per-PR human approval (L40-45). | scope/authority | target | Page L32-45; no v1 schema under `spec/`; current v0.1 fields do not include trust-domain, credential, revocation, status, or validity (`custody/registry.py:1-25,147-168`) | not-applicable | Target scope is coherent; it is not implemented. |
| C4 | `SeatRegistry` v1 fields: `registry_id`, version/epoch, issued/expires, `root_manifest_digest`, signer role/key_ids/threshold, seats with principal/keys/provider/model_family/framework/context/trust_domain/credential/status/valid_from/valid_until, revocations, digest (L49-69). | schema | target | Page L49-69; no `spec/admission/schemas/seat-registry.schema.json`; no `SeatRegistry` v1 parser/builder; current v0.1 schema is `custody/registry.py:41` with `schema/version/epoch/description/bindings/signature` | not-found | Target schema only. The v1 field set is materially larger than v0.1. |
| C5 | The registry is a DSSE object with a unique `payloadType`; signatures are over PAE and excluded from the payload digest; signed by the policy role threshold (or root for genesis/rotation) and pinned in the root manifest (L71-76). | schema/authority | target | Page L71-76; current registry signature is a single `{key_id,payload,digest,value}` envelope over canonical sorted JSON (`custody/registry.py:9-18,172-198,280-300`); no DSSE, no threshold, no root-manifest pin | not-found | Target only. Current code has one signer, not a policy/root threshold. |
| C6 | "A seat has one or more content-signing keys; a GitHub token/App key is not a content-signing key." (L77-78) | schema/security | target | Page L77-78; current `SeatBinding` carries exactly one of `key_id` or `identity` (`verification/attestation.py:169-180`; `custody/registry.py:147-155`); no key list or token/App-key type check | not-found | Target only; current binding is one key/identity. |
| C7 | `provider`/`model_family`/`framework`/`context` are self-reported unless provider/gateway-signed; the registry records the provenance level (L79-80). | schema/provenance | target | Page L79-80; current fields are `vendor`/`model_family`/`framework`/`context` (`attestation.py:106-109`; schema `attestation.schema.json:24-29`); no provenance field or signature | contradicted | Target names `provider`, current/admission names `vendor`; a v1 registry cannot bind existing attestations without a rename or explicit mapping. The "provenance level" field is target-only. |
| C8 | `trust_domain`/`credential` are target fields; if absent, independence is `claimed`, not `verified` (L81-82). | schema/independence | target | Page L81-82; `Attestation` has no credential/trust_domain (`attestation.py:94-120`; `attestation.schema.json:8-50`); current registry has no such fields | not-applicable | Target; the page correctly warns not to claim verified independence. |
| C9 | Every registry change bumps version/epoch; seat/key revocation is permanent for the effective epoch; registry digest/version are bound into policy, attestation, evidence, and permit (L83-85). | schema/timing | target | Page L83-85; v0.1 loader supports expected version/epoch (`custody/registry.py:460-500`); no revocation list in the registry; permit has no registry digest/version/epoch fields (`spec/admission/schemas/merge-permit.schema.json:7-30`); no evidence collection schema | not-applicable | Target only. Version/epoch exist as loader inputs, not as a revocation discipline or cross-object binding. |
| C10 | Verification: verify attestation signature with an active seat key; verify registry signature/threshold and root/policy pin; check version/epoch/digest against policy/permit; check validity/revocation (L91-94). | verification/authority | target | Page L91-94; current `verify_registry` checks one signature, known key ids, expected version/epoch (`custody/registry.py:400-460`); `verify_quorum` checks seat binding (`attestation.py:512-544`); no threshold/root pin | not-applicable | Signature/version/epoch primitives exist; threshold, root pin, and revocation are target-only. |
| C11 | Independence: claimed = distinct seat ids and public keys, self-reported fields; verified = plus verified trust-domain/credential or provider-signed provenance; quorum counts distinct seat ids/public keys; author overlay excludes matching attestations but is not a quorum input; a seat without a content signer is advisory (L98-108). | authority/independence | current + target | Current `SeatRegistry` rejects duplicate key ids/identities (`attestation.py:191-214`); quorum rejects duplicate seat/principal (`:556-600`); keyring/per-seat verifier support exists (`scripts/check_admission_inputs.py:432-450`); no trust-domain/credential fields | verified | Claimed half is implemented; verified-independence half is target. |
| C12 | Lifecycle GENESIS/ADD/SUSPEND/REVOKE/ROTATE/RECOVER, with epoch bumps, invalid attestations, overlap windows, quarantine (L112-121). | lifecycle | target | Page L112-121; registry build/sign and `root/revocations.json` exist, but no registry lifecycle state machine, no seat/key revocation enforcement, and the revocation document says it does not block anything until the gate checks it (`root/revocations.json:4`) | not-applicable | Target only. The current artifact is a signed candidate and an unused revocation list. |
| C13 | Integration: role contract binds seat/key; EvidencePolicy functionaries reference registry seats; verifier provenance builder may be a seat; permit/DecisionReceipt carry `registry_digest`/`registry_version`/`registry_epoch`/`independence_class`; root lifecycle pins the registry (L125-133). | integration | target | Page L125-133; attestation binds seat/principal and registry is checked (`attestation.py:94-120,512-544`); no EvidencePolicy schema/module; permit has `admission_quorum_digest` but no registry fields (`merge-permit.schema.json:7-30`); no DecisionReceipt implementation | not-applicable | Only the attestation binding is current; the rest is target integration. |
| C14 | Failure modes: missing/expired/unsigned registry => INCOMPLETE; mismatch => refused; revoked/suspended => invalid; duplicate key/seat => quorum error; unlisted signer => claimed/raw; missing trust domain => claimed; self-registered => refused; revoked key in new attestation => incident (L139-146). | failure/authority | target | Page L139-146; current loader fails closed on malformed/duplicate/unverified registry (`custody/registry.py:210-260,400-500`); quorum fails closed on unlisted seat (`attestation.py:512-544`); no trust-domain/revocation/incident path | not-applicable | Partial current primitives; target semantics are not fully enforced. |
| C15 | Current: author-agnostic admission, reviewer attestations, and a root-signed registry concept exist in code/ops; there is no live root-signed registry as the design source of truth; R1 remains blocked by the absent live registry and per-seat content signers. Target: signed v1 registry, root/policy pin, cross-object digest/version/epoch, claimed/verified independence. Do not claim verified independence until live (L150-157). Open questions point to the design decision register (L161-163). | status/boundary | current/target | Current code/ops: `custody/registry.py`, `scripts/root_registry.py`, `scripts/root_sign_registry.py`, `scripts/check_admission_inputs.py:432-450,568`; no `root/seat-registry.json` (only `root/seat-registry.example.json`); workflow requires `CHANGE_HARNESS_SEAT_REGISTRY*` (`.github/workflows/change-harness-enforce.yml:785-787,861-873,967`); R1 blocked (`docs/operations/r1/r1-readiness.md:19,32-33`); decision register has D33/D36/D37 decided and D34 deferred | verified | The current/target boundary is accurate. "Open questions" is a pointer only; the register reports 0 open decisions, with D34 deferred. |

## Findings

- `C7` is the material page-level defect: the target registry calls the
  vendor dimension `provider`, while the attestation schema, current registry,
  role contract, and quorum code call it `vendor`
  (`attestation.py:106-109`; `attestation.schema.json:24-29`;
  `custody/registry.py:147-168`). A v1 registry using `provider` would not bind
  an existing attestation's `vendor` field without a rename or an explicit
  compatibility mapping. Fix the target field name to `vendor` or define both
  with a migration rule.
- `C4`/`C5`/`C9`/`C13`: the target object is materially ahead of the shipped
  v0.1 registry. v0.1 is a single-signature binding list with `schema`,
  `version`, `epoch`, `description`, `bindings`, and `signature`
  (`custody/registry.py:1-25,41,147-198`). It has no `registry_id`,
  `root_manifest_digest`, signer threshold, key list, trust-domain, credential,
  status, validity, revocation list, DSSE envelope, or cross-object digest
  fields. The page labels these as target, so this is not a current-state
  overclaim.
- `C9`/`C12`/`C14`: revocation is the weakest target dependency. The registry
  schema has no revocation list; `root/revocations.json` says an entry "does not
  by itself block anything until the gate checks it" (`root/revocations.json:4`),
  and reviewer quorum does not consume revocations. The page's suspension and
  permanent-revocation rules cannot be implemented by editing the registry
  alone; they need a verifier path and an epoch binding.
- `C15`: the current boundary is accurate. The code and ops concept exists
  (`scripts/root_registry.py`, `scripts/root_sign_registry.py`,
  `custody/registry.py`) and the live workflow requires registry variables, but
  the repository has only the example artifact. `r1-readiness` still records
  "not created" and "R1 remains blocked" (`r1-readiness.md:19,32-33`).
- Design/implementation conflict: C7 (provider vs vendor) and the v1/v0.1
  schema gap. The v1/v0.1 gap is correctly labeled target; the field name is a
  design consistency defect, not an implementation gap.
- Target claims correctly not implemented at base: C3-C6, C8-C10, C12-C14.
  C11's claimed-independence half is current; its verified half is target.

## Proposed disposition

- `drift_type`: `valid-unimplemented` for the v1 registry and trust-domain
  work; `sync-drift` for the `provider`/`vendor` field name and the cross-object
  digest/version claims if the page is read as an implementation contract.
- `design_disposition`: keep the target design, but (a) rename `provider` to
  `vendor` or define a compatibility mapping, and (b) state that the target v1
  object supersedes the v0.1 binding list and cannot be implemented by extending
  the current schema in place.
- `repair_target`: both. Doc repair for the field name and v0.1/v1
  relationship; implementation repair for the target registry, revocation path,
  and cross-object binding.
- `owner_decision`: yes (registry signer/threshold per profile D33, trust-domain
  source D34 deferred, registry cadence/expiry D36, author-overlay interaction
  D37, and whether v1 replaces or wraps v0.1).
- Next action: fix the field name; then implement in this order: registry v1
  schema/loader, root/policy pin, revocation consumption, attestation/permit
  binding. Do not claim verified independence before the live registry and
  per-seat signers exist.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98` (#1001/#1037 C0 approval branch+binding, #1039 C0 route, #1045 durable nonce store).

### Fixed claims
- C0 integration is now recorded and verified: `docs/design/admission/seat-registry.md:127-130` says `roles.py` routes C0 with two reviewers + root, no shipped `c0_approval` policy/root exists, and C0 remains target-only. `src/change_harness/policy/roles.py:153-167` sets C0 reviewers=2 with root/verifier/adjudicator/merger; `tests/contract/authority/test_c0_standing_grant_guard.py` rejects `c0_approval` in shipped policies and passes.
- The new opt-in `c0_approval` branch, mandatory nonce store, and durable `FileNonceStore` do not make a live registry; the page's target/current boundary (L152-161) remains accurate (no `root/seat-registry.json`, only the example; R1 blocked).

### Remaining contradictions
- `C7` remains: `seat-registry.md:60,79,98,101` uses `provider`, while current attestation/schema/registry use `vendor` (`spec/admission/schemas/attestation.schema.json:16,39`; `src/change_harness/verification/attestation.py:106`; `src/change_harness/custody/registry.py:46,161`). Current registry schema is v0.1 (`custody/registry.py:41`); no v1 seat-registry schema/loader exists.
- Target v1 fields, DSSE/threshold signing, trust-domain/credential, revocation lifecycle, and cross-object digest/version/epoch binding remain unimplemented (valid-unimplemented).
- The report's v1-replaces-vs-wraps-v0.1 relationship is still not recorded; D34 is deferred; D33/D36/D37 are decided.

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible as written: the active `provider`/`vendor` contradiction and unrecorded v1-vs-v0.1 relationship remain. No live registry owner approval is requested by this target page; the remaining design work is target/deferred once those two design/doc points are resolved.

### Owner decisions
- D33 (signer/threshold), D36 (cadence/expiry), D37 (author-overlay interaction) decided; D34 (trust-domain/credential source) deferred (`docs/design/research/design-decision-register.md:49-53`). Record whether v1 supersedes v0.1 or carries an explicit compatibility mapping.

### Evidence
- `PYTHONPATH=src python3 -m unittest tests.unit.verification.test_c0_per_change tests.unit.root.test_c0_approval tests.contract.authority.test_c0_standing_grant_guard tests.contract.authority.test_c0_authority_consistency tests.unit.policy.test_roles -q` -> 44 tests OK.
- Field-name grep above; `root_state_audit.py` remains historical-root-no-active-signer; no live registry artifact in `root/`.
