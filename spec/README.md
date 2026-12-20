# Change Harness Specifications

`spec/admission/schemas/` contains the JSON Schema (draft 2020-12) documents for the change
admission pipeline. Schemas are contracts: `spec/` is a C0 path owned by the root
principal (see `.github/CODEOWNERS` and `CONTRIBUTING.md`), so a schema change
needs root review.

The table below is the schema registry. It is parsed by
`tests/test_spec_registry.py`: every `spec/admission/schemas/*.schema.json` file must appear
exactly once, and every row must point at a file that exists. Do not add a schema
without adding a row.

| Schema file | Purpose | Producer | Consumer | Required fields | Status | Owner | Validation test |
|---|---|---|---|---|---|---|---|
| `spec/admission/schemas/change-contract.schema.json` | Declares the change identity (repo, base and head SHA), intent, risk class, scope, evidence requirements, and rollback plan that later artifacts bind by digest. | Not implemented. No module emits this document; `scripts/ci_evidence.py` and `scripts/trusted_evidence.py` synthesize a `contract_digest` inline instead of building a contract. Planned producer: change-session contract builder; the submitter is not a trust input and the optional `author` field is audit metadata only, never an admission input. | Not implemented. Planned consumer: evidence builder and admission gate. `src/change_harness/verification/verify.py` compares `contract_digest` strings but never reads the contract document. | `schema`, `repo`, `change_id`, `base_sha`, `head_sha`, `intent`, `risk_class`, `rollback`, `created_at` | Planned | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::SchemaTests::test_schema_files_parse` checks JSON parse plus `$schema`, `title`, and `type`. `tests/test_spec_registry.py` checks registry coverage. No instance-level validation exists. |
| `spec/admission/schemas/evidence-bundle.schema.json` | Signed evidence record binding the exact base, head, tree, and patch digest to policy, producer, verifier, execution, tests, CI OIDC claims, gate verdict, and final verdict. | `scripts/ci_evidence.py` creates raw CI evidence and `scripts/trusted_evidence.py` creates main-run trusted evidence. `scripts/attach_oidc.py` and `scripts/inspect_artifact.py` mutate or re-verify the `ci_oidc` block before signing. | `src/change_harness/verification/verify.py`, `src/change_harness/verification/permit.py`, and `src/change_harness/evidence/intoto.py` read it. `scripts/attach_oidc.py` and `scripts/inspect_artifact.py` validate and rewrite it. | `schema`, `bundle_id`, `repo`, `change_id`, `contract_digest`, `subject`, `policy`, `producer`, `verifier`, `execution`, `tests`, `ci_oidc`, `gate_verdict`, `verdict`, `signatures`, `created_at` | Implemented | Root principal `@ralf003` (`spec/` is C0). | `tests/test_verify.py` builds conforming bundles, `tests/test_intoto.py`, `tests/test_attach_oidc.py`, and `tests/test_inspect_artifact.py` exercise producers and consumers, and `tests/test_schemas.py` checks the schema document. No fixture-level validation for this schema yet. |
| `spec/admission/schemas/merge-permit.schema.json` | Single-use, short-lived authorization. v0.2 binds the candidate/landing tree (`candidate_tree_sha`, equal to `result_tree_sha`); v0.1 remains readable with the legacy head-tree binding. Both bind merge group, policy, evidence bundle, authority set, epoch, revocation digest, ledger sequence, and CI OIDC claims. | `src/change_harness/verification/permit.py` (`build_permit`) through `scripts/permit_issue.py`; `scripts/permit_sign.py` attaches a cosign signature. | `src/change_harness/verification/verify.py` checks it structurally, `src/change_harness/verification/ledger.py` consumes and looks it up, `scripts/permit_verify.py` verifies its signature, `gate/github/merge_pr.mjs` gates the merge on it, and `.github/workflows/verdict.yml` wires the flow. | `schema`, `permit_id`, `phase`, `nonce`, `repo`, `change_id`, `contract_digest`, `base_sha`, `head_sha`, `head_tree_sha`, `result_tree_sha`, `candidate_tree_sha` (v0.2), `merge_group_ref`, `policy_digest`, `gate_digest`, `evidence_bundle_digest`, `authority_set_hash`, `risk_class`, `epoch`, `revocation_digest`, `ledger_seq`, `issued_at`, `expires_at`, `consumption_slot`, `app_id`, `installation_id`, `check_run_id`, `ci_oidc`, `signatures` | Implemented | Root principal `@ralf003` (`spec/` is C0). | `tests/test_permit.py::PermitTests::test_ci_oidc_matches_permit_schema` reads this schema and checks the emitted `ci_oidc` keys. `tests/test_verify.py` and `tests/test_ledger.py` use conforming permits, and `tests/test_schemas.py` checks the schema document. No fixture-level validation for this schema yet. |
| `spec/admission/schemas/policy-decision.schema.json` | Deterministic policy outcome (`ALLOW`, `DENY`, or `ESCALATE`) with reasons, obligations, policy and input digests, authority set hash, and epoch. | Not implemented. No OPA bundle or decision emitter is wired. The local shadow classifier `src/change_harness/policy/policy.py` emits `change-harness/shadow-decision/v0.1` and `scripts/policy_verify_report.py` emits `change-harness/verify-report/v0.1`; neither is this schema. Planned producer: OPA/Rego policy engine. | Not implemented. Planned consumer: trusted verifier, admission composition, and permit issuance. | `schema`, `decision_id`, `repo`, `change_id`, `risk_class`, `verdict`, `policy_digest`, `input_digest`, `authority_set_hash`, `epoch`, `created_at` | Planned | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::SchemaTests::test_schema_files_parse` checks JSON parse plus `$schema`, `title`, and `type`. `tests/test_policy_parity.py` tests the local classifier corpus, not this schema. No instance-level validation exists. |
| `spec/admission/schemas/receipt.schema.json` | Evidence record of a merge lifecycle state and landed tree: permit digest, PR, head and authorized tree, landed tree, consumed ledger sequence, merge style, checkpoint records digest, and the previous receipt chain. It carries no embedded signature. | `scripts/receipt_issue.py` builds it over a permit and a verified ledger MERGED event. Optional binding fields are omitted for older documents. | `src/change_harness/verification/receipt.py` (`shape_errors`, `chain_errors`, `binding_errors`) verifies shape, chain, and permit/event/checkpoint binding. | `schema`, `receipt_id`, `permit_id`, `repo`, `change_id`, `base_sha`, `head_sha`, `landed_tree_sha`, `state`, `previous_receipt`, `signatures`, `permit_bundle_digest`, `recorded_at`; optional `permit_digest`, `head_tree_sha`, `result_tree_sha`, `consumption_slot`, `pr`, `consumed_seq`, `ledger_records_digest`, `merge_style` | Implemented | Root principal `@ralf003` (`spec/` is C0). | `tests/unit/test_receipt.py`, `tests/integration/gate/test_receipt_issue.py`, and `tests/contract/schemas/test_schemas.py::SchemaTests::test_schema_files_parse`. |
| `spec/admission/schemas/root-approval.schema.json` | Offline root authorization for a C0 change, bound to the repo, base, head, result tree, C0 path digest, policy digest, epoch, nonce, expiry, and root key. | `scripts/build_root_approval.py` (ADR 0013 §6) builds and writes the unsigned document; it never signs, so signing stays with `ch root sign` on an offline medium. Nothing runs the builder automatically yet, and the current C0 break-glass is still a ruleset bypass. | Partly implemented. `src/change_harness/verification/verify.py` (`_c0_approval_errors`) reads a root-approval document plus its signature bundle through `src/change_harness/verification/root_approval.py` and still collapses every failure into `C0 change requires root approval`; `.github/workflows/verdict.yml` wires the document in. Planned consumer: admission gate. | `schema`, `repo`, `base_sha`, `head_sha`, `result_tree_sha`, `c0_paths_digest`, `policy_digest`, `epoch`, `nonce`, `approved_at`, `expires_at`, `root_key_id`, `signature` | Implemented | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::SchemaTests::test_schema_files_parse` checks JSON parse plus `$schema`, `title`, and `type`. No instance-level validation exists. |
| `spec/admission/schemas/attestation.schema.json` | Signed claim by one agent principal occupying one review seat: subject SHAs, seat and principal identity, verdict, validity window, optional binding digests, and signature. Independence is among reviewer seats only; vendor/model/framework/context are provenance-aware claims (ADR 0009). The document has no `schema` discriminator; see Schema findings. | `scripts/agent_attest.py` (`build_attestation`) validates, canonicalizes, signs, and writes the document. | `src/change_harness/verification/attestation.py` (`verify_quorum`) consumes in-memory `Attestation` objects. No file loader exists yet, so a consumer must reconstruct `Attestation` and strip `key_id`. | `attestation_id`, `change_id`, `repo`, `base_sha`, `head_sha`, `seat`, `principal`, `vendor`, `model_family`, `framework`, `context`, `verdict`, `issued_at`, `expires_at`, `signature`, `tree_sha`, `policy_digest`, `evidence_bundle_digest`, `grant_id`, `key_id`; the four binding fields may be `null` | Implemented | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::AttestationSchemaTests` validates real `scripts/agent_attest.py` output and rejects a missing `key_id`, an unknown verdict, and a malformed SHA. |
| `spec/admission/schemas/standing-grant.schema.json` | Root-authorized standing grant for delegated C0 execution: validity window, scoped path patterns, forbidden paths, and a reviewer quorum requirement. The signature is detached and verified out of band. | The root ceremony authors and signs documents shaped like `root/standing-grants.example.json` through `scripts/ceremony/root_sign_grants.ps1`; no runtime module emits grants. | `src/change_harness/root/grants.py` (`load_grants`, `authorize_c0`, `verify_grant`); `tests/test_grants.py`. | `schema`, `grant_id`, `valid_until`, `scopes[].paths`; `signature` is required for authorization even though `load_grants` does not require it | Implemented | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::StandingGrantSchemaTests` validates the root example and a signed in-memory grant, and rejects a missing `grant_id`, an empty scope list, and a scope without `paths`. |
| `spec/admission/schemas/runtime-evidence.schema.json` | Result of one adopter command executed in a scrubbed environment: command, working directory, exit code, timeout and process-tree outcome, stream digests, optional JUnit counts, and a non-authorizing pass flag. | `src/change_harness/verification/runtime.py` (`run_runtime`). `src/change_harness/verification/verify_profile.py` (`run_profile`) invokes it per phase. | `src/change_harness/verification/verify_profile.py` (`run_profile`) consumes the phase result; no separate file loader exists. | `schema`, `head_sha`, `head_sha_verified`, `command`, `cwd`, `exit_code`, `timed_out`, `killed_tree`, `duration_ms`, `stdout_digest`, `stderr_digest`, `junit`, `passed`, `authorizes_merge`; `junit` is `null`, a detail object, or an error object | Implemented | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::RuntimeEvidenceSchemaTests` executes `run_runtime` and validates the JSON file and the in-memory result, including the JUnit detail branch, and rejects `authorizes_merge: true`, a missing `duration_ms`, and an empty JUnit error. |
| `spec/admission/schemas/verification-profile.schema.json` | Adopter-authored profile mapping cadences (`verify`, `merge`, `daily`, `weekly`) and risk classes (`R0`-`R3`, `C0`) to named phases with commands, timeouts, and optional JUnit paths. | Adopter authors `profiles/*.json`; no runtime emitter. | `src/change_harness/verification/verification.py` (`load_profile`, `plan`), `src/change_harness/verification/verify_profile.py` (`run_profile`), and `scripts/verification_report.py`. | `schema`, `project`, `phases[].command`, `cadences`, `risks`, `autonomy_ceiling` | Input contract | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::VerificationProfileSchemaTests` validates every `profiles/*.json` and `load_profile`, and rejects a missing ceiling, an unknown cadence, and a phase without `command`. |
| `spec/admission/schemas/integration-manifest.schema.json` | Registry entry for one third-party integration: upstream repo/pin/license/channel, adapter, tool, conformance, examples, docs, lifecycle status, and `authority: none`. | Authors maintain `integrations/*.json`; no runtime emitter. | `tests/integration/test_integration_manifests.py` validates every manifest and referenced path. | `schema`, `id`, `upstream.repo`, `upstream.pin`, `upstream.license`, `upstream.channel`, `authority`, `adapter`, `tool`, `conformance`, `examples`, `docs`, `status` | Input contract | Root principal `@ralf003` (`spec/` is C0). | `tests/integration/test_integration_manifests.py` checks the manifest registry plus `tests/test_schemas.py::SchemaTests::test_schema_files_parse` checks the schema document. |
| `spec/admission/schemas/ledger-event.schema.json` | One hash-chained event appended to `ledger/events.jsonl`: sequence, previous-text digest, event type, permit id/digest/consumption slot, subject binding, report and evidence digests, state, optional signature, and type-specific merge outcome fields. | `gate/github/merge_pr.mjs` (`appendLedgerEvent`) and `scripts/ledger_record.py` for recorded bypasses. | `scripts/check_ledger.py`, `ch ledger verify-events`, `scripts/reconcile_ledger.py`, and `scripts/receipt_issue.py`. | `schema`, `seq`, `prev`, `type`, `repo`, `pr`, `permit_id`, `base_sha`, `head_sha`, `result_tree_sha`, `report_digest`, `evidence_bundle_digest`, `at`, `state`; `LEASE_ACQUIRED` adds `lease_owner`, `lease_attempt`, `lease_fence`, and `lease_deadline`; `CONSUMED` may link `lease_seq`; `MERGED` adds `consumed_seq` and `merge_commit_sha`; `FAILED` adds `reason` plus `consumed_seq` or `lease_seq`; optional `permit_digest`, `consumption_slot`, `check_run_id`, `root_key_id`, `decision_receipt_digest`, `c0_approval_digest`, `merge_style`, `signature` | Implemented | Root principal `@ralf003` (`spec/` is C0). | `tests/contract/schemas/test_schemas.py::LedgerEventSchemaTests`, `tests/integration/gate/test_check_ledger.py`, and `tests/integration/gate/test_ledger_record.py`. |
| `spec/admission/schemas/policy-profile.schema.json` | Policy profile mapping path patterns to risk classes and declaring the default risk, ceilings, test paths, and dependency paths. It is configuration, not a policy decision. | The root policy owner authors `policies/*.policy.json` and `scripts/ceremony/root_sign_policy.ps1` signs it; no runtime emitter. | `src/change_harness/policy/policy.py` (`load_policy`, `classify`), `scripts/policy_parity.py`, and `scripts/policy_report.py`. | `schema`, `c0`, `r3`, `r2`, `r1`, `r0`, `default_risk` | Input contract | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::PolicyProfileSchemaTests` validates every `policies/*.policy.json` and `load_policy`, and rejects a missing `c0`, an unknown `default_risk`, and an unknown field. |

## Why schemas are versioned by path

The `v0.1` directory is deliberate, not legacy layout, and must not be flattened.

- Version is intrinsic to the contract. Each instance carries a const schema discriminator such as `change-harness/policy/v0.1`, and every schema `$id` already pins the version. Removing the directory would not remove the version; it would only make the physical path disagree with the `$id`.
- Path versioning keeps each release immutable and lets incompatible revisions coexist, so older data and consumers keep validating against their original schema. This is the standard OpenAPI and Kubernetes API approach.
- A future `v0.2` is added as a sibling directory, never by editing `v0.1` in place.

## Registry rules

- The registry lists exactly the files matched by `spec/admission/schemas/*.schema.json`.
- A row points at a repository-relative path of the form
  `spec/admission/schemas/<name>.schema.json`; absolute paths, traversal, and remote URLs are
  not registry entries.
- The first column is the schema file, followed by purpose, producer, consumer,
  required instance fields, status, owner, and validation test. Mark an unknown or
  unimplemented producer or consumer explicitly instead of guessing a component
  name.
- `Required fields` lists the top-level instance fields a valid document must
  carry. Nested requirements use dot notation (`scopes[].paths`); type-specific
  or conditional requirements are spelled out in the cell.
- `Status` is one of `Implemented` (a real producer and a consumer exist),
  `Input contract` (a real loader validates an authored document), or `Planned`
  (no producer or consumer exists yet).
- Schema documents stay dependency-free: no `jsonschema` runtime or test
  dependency. Instance validation uses the minimal dependency-free validator in
  `tests/test_schemas.py` instead.
- Every schema file keeps `$schema`, `title`, and `type`.

## Public profile (separate registry)

`spec/public/` publishes the draft public evidence profile and its
EvidenceCollection schema. It is intentionally outside the admission schema
registry above; it has its own [README](public/README.md). It is not a
conformance claim and D6 neutral namespace remains open.

## Upstream registry schemas

`spec/upstream/schema.json` (JSON Schema draft 2020-12) defines the two
upstream registry documents, `upstream/pins.yaml` (validated after YAML
parsing) and `upstream/compatibility.json`. It is intentionally outside the
`spec/admission/schemas/` admission table above, so it is not a row in that registry and is
not part of the admission pipeline.

The schema is executable documentation: `upstream/upstream_check.py` enforces
the same enums and required-field sets, and
`tests/test_upstream_check.py::test_schema_contract_matches_checker` fails when
the schema and checker drift. Because `spec/` is C0, changing this schema needs
root review.
## Schema findings

These are recorded observations, not runtime changes. Fixing them needs a
separate reviewed change.

- `attestation.schema.json` does not require a `schema` discriminator because
  `scripts/agent_attest.py` emits a DSSE envelope whose payload has none. A
  consumer must know the document type out of band. `check_admission_inputs.py`
  accepts both plain documents and envelopes and verifies PAE signatures, and
  the `Attestation` dataclass carries `key_id`, so the current producer and
  consumer agree without a discriminator.
- `standing-grant.schema.json` allows a grant without a `signature` because
  `root/standing-grants.example.json` has none and `load_grants` accepts it.
  `authorize_c0` then refuses to authorize it; the schema and the loader are
  intentionally different gates.
- `verification-profile.schema.json` and `policy-profile.schema.json` are
  stricter than their loaders: `load_profile` and `load_policy` ignore unknown
  fields, while the schemas forbid them. All committed profiles and policies
  satisfy the stricter contract.
- `ledger-event.schema.json` is emitted by `gate/github/merge_pr.mjs` on the
  live merge path and by `scripts/ledger_record.py` for recorded bypasses. Its
  tests use producer-shaped fixtures and exercise both the Python append path
  and the merger's Node unit tests; the live merger call still requires GitHub
  App credentials and a pull request.
- `upstream-pins.schema.json` is deliberately absent: pins live in
  `upstream/pins.yaml` (YAML) and no JSON emitter exists. Adding a JSON pin
  document is a separate design change.

## Adding a schema

1. Add the JSON Schema under `spec/admission/schemas/` with `$schema`, `$id`, `title`, and
   `type`.
2. Add exactly one registry row with an accurate producer, consumer, required
   fields, status, owner, and the test that exercises it.
3. Add positive and negative fixture tests in `tests/test_schemas.py` using the
   dependency-free validator. Drive the positive case from the real producer or
   the committed fixture when one exists.
4. Run `tests/test_spec_registry.py`, `tests/test_schemas.py`, and the full test
   suite.
