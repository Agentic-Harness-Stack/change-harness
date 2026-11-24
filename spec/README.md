# Change Harness Specifications

`spec/v0.1/` contains the JSON Schema (draft 2020-12) documents for the change
admission pipeline. Schemas are contracts: `spec/` is a C0 path owned by the root
principal (see `.github/CODEOWNERS` and `CONTRIBUTING.md`), so a schema change
needs root review.

The table below is the schema registry. It is parsed by
`tests/test_spec_registry.py`: every `spec/v0.1/*.schema.json` file must appear
exactly once, and every row must point at a file that exists. Do not add a schema
without adding a row.

| Schema file | Purpose | Producer | Consumer | Owner | Validation test |
|---|---|---|---|---|---|
| `spec/v0.1/change-contract.schema.json` | Declares the change identity (repo, base and head SHA), intent, risk class, scope, evidence requirements, and rollback plan that later artifacts bind by digest. | Not implemented. No module emits this document; `scripts/ci_evidence.py` and `scripts/trusted_evidence.py` synthesize a `contract_digest` inline instead of building a contract. Planned producer: change author or change-session contract builder. | Not implemented. Planned consumer: evidence builder and admission gate. `src/change_harness/verify.py` compares `contract_digest` strings but never reads the contract document. | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::SchemaTests::test_schema_files_parse` checks JSON parse plus `$schema`, `title`, and `type`. No instance-level JSON Schema validation exists. `tests/test_spec_registry.py` checks registry coverage. |
| `spec/v0.1/evidence-bundle.schema.json` | Signed evidence record binding the exact base, head, tree, and patch digest to policy, producer, verifier, execution, tests, CI OIDC claims, gate verdict, and final verdict. | `scripts/ci_evidence.py` creates raw CI evidence and `scripts/trusted_evidence.py` creates main-run trusted evidence. `scripts/attach_oidc.py` and `scripts/inspect_artifact.py` mutate or re-verify the `ci_oidc` block before signing. | `src/change_harness/verify.py`, `src/change_harness/permit.py`, and `src/change_harness/intoto.py` read it. `scripts/attach_oidc.py` and `scripts/inspect_artifact.py` validate and rewrite it. | Root principal `@ralf003` (`spec/` is C0). | `tests/test_verify.py` builds conforming bundles, `tests/test_intoto.py`, `tests/test_attach_oidc.py`, and `tests/test_inspect_artifact.py` exercise producers and consumers, and `tests/test_schemas.py` checks the schema document. No instance-level JSON Schema validation exists. |
| `spec/v0.1/merge-permit.schema.json` | Single-use, short-lived authorization bound to the exact result tree, merge group, policy, evidence bundle, authority set, epoch, revocation digest, ledger sequence, and CI OIDC claims. | `src/change_harness/permit.py` (`build_permit`) through `scripts/permit_issue.py`; `scripts/permit_sign.py` attaches a cosign signature. | `src/change_harness/verify.py` checks it structurally, `src/change_harness/ledger.py` consumes and looks it up, `scripts/permit_verify.py` verifies its signature, `scripts/merge_pr.mjs` gates the merge on it, and `.github/workflows/verdict.yml` wires the flow. | Root principal `@ralf003` (`spec/` is C0). | `tests/test_permit.py::PermitTests::test_ci_oidc_matches_permit_schema` reads this schema and checks the emitted `ci_oidc` keys. `tests/test_verify.py` and `tests/test_ledger.py` use conforming permits, and `tests/test_schemas.py` checks the schema document. |
| `spec/v0.1/policy-decision.schema.json` | Deterministic policy outcome (`ALLOW`, `DENY`, or `ESCALATE`) with reasons, obligations, policy and input digests, authority set hash, and epoch. | Not implemented. No OPA bundle or decision emitter is wired. The local shadow classifier `src/change_harness/policy.py` emits `change-harness/shadow-decision/v0.1` and `scripts/policy_verify_report.py` emits `change-harness/verify-report/v0.1`; neither is this schema. Planned producer: OPA/Rego policy engine. | Not implemented. Planned consumer: trusted verifier, admission composition, and permit issuance. | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::SchemaTests::test_schema_files_parse` checks JSON parse plus `$schema`, `title`, and `type`. `tests/test_policy_parity.py` tests the local classifier corpus, not this schema. No instance-level JSON Schema validation exists. |
| `spec/v0.1/receipt.schema.json` | Tamper-evident record of a merge lifecycle state and landed tree, chained to the previous receipt and signed. | Not implemented. The merger writes `change-harness/ledger-event/v0.1` events to `ledger/events.jsonl` through `scripts/merge_pr.mjs`, and the local ledger writes `change-harness/local-ledger-record/v0.1` through `src/change_harness/ledger.py`; neither emits this schema. | Not implemented. Planned consumer: persistent ledger, audit export, and `ch why` reconstruction. | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::SchemaTests::test_schema_files_parse` checks JSON parse plus `$schema`, `title`, and `type`. No instance-level JSON Schema validation exists. |
| `spec/v0.1/root-approval.schema.json` | Offline root authorization for a C0 change, bound to the repo, base, head, result tree, C0 path digest, policy digest, epoch, nonce, expiry, and root key. | Not implemented. RootApproval automation is post-v0.1 (`docs/releases/v0.1.md`); the current C0 break-glass is a ruleset bypass, and `scripts/root_sign_policy.ps1` and `scripts/root_sign_grants.ps1` sign policy and standing grants, not this artifact. | Not implemented. `src/change_harness/verify.py` fails closed with `C0 change requires root approval` but does not read a root-approval document. Planned consumer: trusted verifier and admission gate. | Root principal `@ralf003` (`spec/` is C0). | `tests/test_schemas.py::SchemaTests::test_schema_files_parse` checks JSON parse plus `$schema`, `title`, and `type`. No instance-level JSON Schema validation exists. |

## Registry rules

- The registry lists exactly the files matched by `spec/v0.1/*.schema.json`.
- A row points at a repository-relative path of the form
  `spec/v0.1/<name>.schema.json`; absolute paths, traversal, and remote URLs are
  not registry entries.
- The first column is the schema file, followed by purpose, producer, consumer,
  owner, and validation test. Mark an unknown or unimplemented producer or
  consumer explicitly instead of guessing a component name.
- Schema documents stay dependency-free: no `jsonschema` runtime or test
  dependency. Validation is structural parse plus fixture-level checks until a
  dependency is approved.
- Every schema file keeps `$schema`, `title`, and `type`.

## Upstream registry schemas

`spec/upstream.schema.json` (JSON Schema draft 2020-12) defines the two
upstream registry documents, `upstream/pins.yaml` (validated after YAML
parsing) and `upstream/compatibility.json`. It is intentionally outside the
`spec/v0.1/` admission table above, so it is not a row in that registry and is
not part of the admission pipeline.

The schema is executable documentation: `upstream/upstream_check.py` enforces
the same enums and required-field sets, and
`tests/test_upstream_check.py::test_schema_contract_matches_checker` fails when
the schema and checker drift. Because `spec/` is C0, changing this schema needs
root review.

## Adding a schema

1. Add the JSON Schema under `spec/v0.1/` with `$schema`, `$id`, `title`, and
   `type`.
2. Add exactly one registry row with an accurate producer, consumer, owner, and
   the test that exercises it.
3. Add positive and negative fixtures where the producer or consumer is real.
4. Run `tests/test_spec_registry.py`, `tests/test_schemas.py`, and the full test
   suite.