# Page audit: docs/design/verification/schemas/README.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: target/design drafts (publication status disputed by sibling pages)
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/design/verification/schemas/README.md`, `spec/public/README.md`, `spec/public/profile.md`, `spec/public/schemas/*.schema.json`, `docs/design/verification/schemas/evidence-collection.schema.json`, `tests/contract/schemas/test_public_schemas.py`, `tests/contract/schemas/test_public_bundle_fixtures.py`, `docs/design/verification/public-profile.md`, `docs/design/research/external-review-packet.md`.
- Commands run (read-only): validate all five R2 fixture `collection` objects against `spec/public/schemas/evidence-collection.schema.json` (all OK); `PYTHONPATH=src python3 -m unittest tests.contract.schemas.test_public_schemas tests.contract.schemas.test_public_negative_fixtures` (4 OK); `diff -u` the local design draft vs the published EvidenceCollection schema.
- Publication check: six schemas under `spec/public/schemas/` carry `"$schema": "https://json-schema.org/draft/2020-12/schema"` and `$id` values rooted at `https://changeharness.dev/spec/public/v1/`.
- The local design draft differs from the published EvidenceCollection schema only in `$id` and `title` (`change-harness.dev/schema/draft/...` vs `changeharness.dev/spec/public/v1/...`).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **design drafts**, 2026-12-13." (L3) | status | current | The directory contains a design draft copy and a publication-links README; `spec/public/README.md:3-7` calls the published forms "published public draft v1". | verified | "Design drafts" is fair for this directory; the publication claim in C02-C04 is the issue. |
| C02 | "These schemas are not published C0 contracts" (L3-4) | publication/authority | current | `spec/` is a C0 path (`spec/public/README.md:3-4`); `spec/public/README.md:4-6` says the publication is authorized by the root principal; six schemas exist under `spec/public/schemas/`. The local draft itself is not the published contract, but the published forms are C0-path drafts. | contradicted | The sentence conflates "this local draft copy" with "the published v1 drafts". |
| C03 | "do not have stable `$id`s" (L4) | schema | current | The six published schemas have `$id`s under `https://changeharness.dev/spec/public/v1/`; `tests/contract/schemas/test_public_schemas.py:41-58` asserts `$id` presence and prefix; `spec/public/README.md:22-24` says versioned `$id`s are immutable/never edited in place. The local draft has a draft `$id` (`https://change-harness.dev/schema/draft/evidence-collection/v1`). | contradicted | Both the draft and published copies have `$id`s; "stable" needs a precise definition (publication ID vs final namespace). |
| C04 | "`spec/public/profile.md` and the versioned production schemas still require root/C0 approval." (L4-5) | authority | current | `spec/public/README.md:3-6` says "published public draft v1 ... `spec/` is a C0 path; this publication is authorized by the root principal." `spec/public/profile.md:3-5` repeats the authorization. The "production schemas" wording is ambiguous; the v1 drafts are published. | contradicted | If the root principal has not actually approved publication, `spec/public/README.md` is wrong; if it has, this sentence is stale. |
| C05 | EvidenceCollection, EvidencePolicy, and EvidenceSummary v1 drafts are published under `spec/public/schemas/`. (L7-8) | path/publication | current | All three files exist under `spec/public/schemas/`; tests load them; `spec/public/README.md` lists them as v1 drafts. | verified | — |
| C06 | DecisionReceipt, LandingReceipt, and VerificationBundle v1 drafts are also published there. (L8-9) | path/publication | current | All three files exist under `spec/public/schemas/`; `test_public_bundle_fixtures.py:68-80` validates against them. | verified | — |
| C07 | "This directory keeps the design drafts and publication links:" followed by one EvidenceCollection link. (L9-13) | path | current | `docs/design/verification/schemas/evidence-collection.schema.json` exists and is a near-copy of the published schema; the README gives one link to the local draft, not direct links to the other five published schemas. | verified | Minor: "publication links" is plural but only one link is present. |
| C08 | The EvidenceCollection draft "validates all five R2 fixtures with Draft 2020-12." (L12-13) | test/behavior | current | Read-only validation of all five `docs/design/verification/fixtures/public-profile/r2-*.json` `collection` objects against the local draft and the published schema returned OK; the published schema test suite also passes. | verified | Correct for the local draft and the published schema. |
| C09 | "Publication gate: schema `$id`, versioning, DSSE payloadType, executable vectors, and an external producer/consumer." (L15-16) | status/gate | current | `$id`s and versioning exist; executable R2 fixtures exist; DSSE payload types are defined in `spec/public/profile.md`; an external producer/consumer does not exist. The sentence reads as if all gates are open. | contradicted | Split the gate into "published draft v1" (done) and "conformance/interop" (external producer/consumer still open). |
| C10 | The schemas are drafts, not conformance certificates. (L3; implied by status) | status | current | No external conformance run exists; `spec/public/README.md:3-6` also disclaims a conformance certificate. | verified | — |
| C11 | The published v1 schemas use Draft 2020-12 and are object schemas. (L12-13; implied by "Draft 2020-12") | schema | current | All six files use `"$schema": "https://json-schema.org/draft/2020-12/schema"` and `"type": "object"`; `test_public_schemas.py:41-58` asserts these shape properties. | verified | — |

## Findings

- `C02`/`C03`/`C04`/`C09` — a publication-status contradiction cluster. `spec/public/README.md:3-7` says the v1 drafts are published and the C0 publication is authorized by the root principal; the six schemas have versioned `$id`s (`tests/contract/schemas/test_public_schemas.py:41-58`). This page says the schemas are not published C0 contracts, do not have stable `$id`s, and still require root/C0 approval. The same stale language also appears in `docs/design/verification/public-profile.md:60,73-76` ("schema `$id` is not yet published"; "not a published C0 schema"). Either the root authorization in `spec/public/README.md` is correct and these design pages/packet need updating, or the publication claim is premature and the spec README needs correction. This is an owner decision, not a doc-only preference.
- `C07` — "publication links" is plural but only the local EvidenceCollection draft is linked. If the directory is meant to index all six published schemas, add links; if it only keeps the local draft, reword.
- `C08` — the local design draft and the published EvidenceCollection schema differ only in `$id`/`title`, so "validates all five R2 fixtures" is true for both. The draft `$id` (`change-harness.dev/schema/draft/...`) is a second identifier; the page should not imply there is no `$id`.
- `C09` — the "publication gate" mixes two different states: draft publication (already present) and conformance/interop (external producer/consumer still missing). The current wording can be read as "nothing is published yet", which is contradicted by the spec tree.

## Proposed disposition

- `drift_type`: `sync-drift`/`doc-drift` — the design page and the published spec tree disagree on publication status and `$id` stability.
- `design_disposition`: `update-doc` (align this page with `spec/public/README.md` and the published schemas) or, if the owner decides publication was premature, `fix-implementation`/`update-doc` in the spec tree first.
- `repair_target`: both (doc alignment; possible spec/root authorization correction).
- `owner_decision`: yes — root/publication owner must confirm whether the v1 public profile and six schemas are root-authorized as `spec/public/README.md` states, and what "stable `$id`" means (versioned publication ID vs final neutral-namespace ID).
- Next action: if publication is authorized, rewrite this page's status to "published v1 drafts under `spec/public/schemas/`; design draft copy remains here for reference", state that the `$id`s are versioned publication IDs, and split the gate into "external producer/consumer / conformance" only. If not authorized, correct `spec/public/README.md` and `spec/public/profile.md` first, then this page. No source or ledger edits from this report.
