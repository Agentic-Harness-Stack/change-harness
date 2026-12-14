# Page audit: docs/design/verification/fixtures/public-profile-bundles/README.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: target/draft design fixtures
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/design/verification/fixtures/public-profile-bundles/README.md`, the four fixture JSON files, `tests/contract/schemas/test_public_bundle_fixtures.py`, `spec/public/schemas/decision-receipt.schema.json`, `spec/public/schemas/landing-receipt.schema.json`, `spec/public/schemas/verification-bundle.schema.json`, `spec/public/README.md`, `docs/design/verification/schemas/README.md`.
- Command run (read-only): `PYTHONPATH=src python3 -m unittest tests.contract.schemas.test_public_bundle_fixtures` (4 OK).
- Inspected fixture `bundle_type` values: `decision-bundle.json` = `decision`; `landing-bundle.json` = `landing`; receipt fixtures use `change-harness/decision-receipt/v1` and `change-harness/landing-receipt/v1`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **draft design fixtures**, 2026-12-13." (L3) | status | current | Page and fixture READMEs label these as draft design fixtures, not production records. | verified | — |
| C02 | "These are payload examples for the published v1 public schemas, not production records or a conformance claim." (L3-4) | status/publication | current | The six v1 draft schemas are under `spec/public/schemas/`; `spec/public/README.md:3-7` calls them published v1 drafts. `tests/contract/schemas/test_public_bundle_fixtures.py:13,68-80` validates these fixtures against those schemas. | verified | Locally true. Note the cross-page contradiction: `docs/design/verification/schemas/README.md:3-5` still says the schemas are not published. |
| C03 | Four fixture roles: `decision-receipt.json` pre-landing DecisionReceipt; `landing-receipt.json` post-landing LandingReceipt; `decision-bundle.json` decision-stage VerificationBundle; `landing-bundle.json` landing-stage VerificationBundle. (L6-11) | schema/role | current | All four files exist. `decision-receipt.json` carries decision fields and no permit binding; `landing-receipt.json` carries `permit_digest`, `landed_tree`, `consumed`; bundle files have `bundle_type` `decision`/`landing`. | verified | — |
| C04 | "They are consumed by `tests/contract/schemas/test_public_bundle_fixtures.py`." (L13-14) | test/path | current | The test loads the four fixtures from this directory (`test_public_bundle_fixtures.py:13`); ran 4 OK. | verified | — |
| C05 | "The published schemas remain the normative shapes." (L14-15) | schema/authority | current | The test validates receipts against `decision-receipt.schema.json`/`landing-receipt.schema.json` and both bundles against `verification-bundle.schema.json` (`test_public_bundle_fixtures.py:68-80`). | verified | The publication status is as stated in `spec/public/README.md`; see C02 note. |
| C06 | DecisionReceipt fixture has the required decision fields (`schema`, `decision_id`, `landing_object_id`, `candidate_tree`, `policy_digest`, evidence digests, ledger/root/seat fields, `verdict`, `coverage`, `issued_at`, `expires_at`, `nonce`). (L8; implied by fixture role) | schema/fields | current | `test_public_bundle_fixtures.py:15-28` asserts these fields; `decision-receipt.json` passes. | verified | — |
| C07 | LandingReceipt fixture has the required landing fields (`receipt_id`, `decision_receipt_digest`, `permit_digest`, `landing_object_id`, `landed_tree`, `landed_members`, `consumption_seq`, ledger checkpoint, `coverage`, `issued_at`, `nonce`). (L9; implied) | schema/fields | current | `test_public_bundle_fixtures.py:29-38` asserts these fields; `landing-receipt.json` passes. | verified | — |
| C08 | Decision bundle is a decision-stage VerificationBundle with a decision receipt and no landing receipt/consumption proof. (L10; implied) | schema/stage | current | `test_public_bundle_fixtures.py:55-67` asserts `bundle_type == decision`, decision receipt non-null, landing receipt null; passes. | verified | — |
| C09 | Landing bundle is a landing-stage VerificationBundle with decision and landing receipts plus a consumption proof. (L11; implied) | schema/stage | current | Same test asserts `bundle_type == landing`, both receipts non-null, consumption proof non-null; passes. | verified | — |
| C10 | The fixtures are not production records or a conformance claim. (L4) | status | current | Fixtures use test/draft data and the test only checks structural fields/schema shape; no production verifier or external consumer is involved. | verified | Correctly draft. |
| C11 | The bundle fixtures have the required top-level `BUNDLE_FIELDS` and no duplicate JSON keys. (L13-15; implied by "consumed by" test) | schema/fields | current | `test_public_bundle_fixtures.py:39-54` asserts `BUNDLE_FIELDS`; `:82-94` rejects duplicate keys; passes. | verified | — |

## Findings

- No local drift: all four fixtures exist, have the stated roles, validate against the published v1 draft schemas, and are exercised by the named test.
- Cross-page publication-label contradiction: this page says "published v1 public schemas" (supported by `spec/public/README.md:3-7`), while `docs/design/verification/schemas/README.md:3-5` says the same schemas are "not published C0 contracts" and still require root/C0 approval. The fixtures page itself is consistent with the spec publication; the contradiction is in the sibling design page. The owner should align the status vocabulary ("published v1 draft" vs "not published").
- `C10` — no conformance claim is made and none should be inferred: the fixtures are structural examples validated against draft schemas, not an external producer/consumer conformance run.

## Proposed disposition

- `drift_type`: `none` for this page; the publication-label contradiction is owned by `docs/design/verification/schemas/README.md` and the external review packet.
- `design_disposition`: `keep-current`.
- `repair_target`: none.
- `owner_decision`: no for this page; the root/publication owner decision on the canonical publication status is tracked in the schemas README and external-review-packet reports.
- Next action: no change to this page; when the publication-status vocabulary is resolved, make sure this page's "published v1 public schemas" wording remains consistent with `spec/public/README.md`.
