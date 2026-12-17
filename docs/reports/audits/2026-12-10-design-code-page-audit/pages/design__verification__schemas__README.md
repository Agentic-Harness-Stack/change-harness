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

## Post-merge revalidation 2026-12-17

**Basis.** `HEAD` = live `origin/main` = `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`.
#998 (`01443f24`, commit `faa4350b`, 2026-12-15) rewrote this page's status
paragraph and changed the published schemas/fixtures; it did **not** update
`docs/design/verification/schemas/evidence-collection.schema.json`.
Read-only checks at 5d98d0fd:

- `spec/public/README.md:3-19`: published public draft v1, owner-bootstrap
  (not a root-signed C0 approval; Standard 2-of-3 root still required); seven
  schema files under `spec/public/schemas/` (six wire objects + DSSE envelope),
  ACA planned.
- `tests/contract/schemas/test_public_schemas.py` 4 OK (asserts draft 2020-12,
  object type, title, `$id` prefix `https://changeharness.dev/spec/public/v1/`,
  validates R2 collection/policy/summary + decision envelope);
  `test_public_bundle_fixtures` 4 OK; `test_public_negative_fixtures` 1 OK;
  `test_public_profile_fixtures` 3 OK.
- Local draft vs fixtures: validating each of the five R2 `collection` objects
  against `docs/design/verification/schemas/evidence-collection.schema.json`
  fails **all five** with `$.items[0]: unexpected field 'issued_at'`; the
  published schema validates them.

| Claim (current lines) | Status at 5d98d0fd | Evidence |
|---|---|---|
| C01 status "design sources", 2026-12-14 (L3-5) | verified | Matches `spec/public/README.md:3-6` owner-bootstrap wording; no root-signed approval claim. |
| C02 old "not published C0 contracts" (prior) | resolved by #998 | Current L3-5 states v1 schemas are published under `spec/public/schemas/`; owner-bootstrap is not root-signed C0 approval. |
| C03 old "no stable `$id`s" (prior) | resolved/narrowed | Current page no longer denies `$id`s; published schemas have versioned `$id`s; local draft still has draft ID `change-harness.dev/schema/draft/evidence-collection/v1` (`schema:3`). |
| C04 old root/C0 approval sentence (prior) | resolved | Replaced with owner-bootstrap/Standard 2-of-3 wording matching spec README. |
| C05 published EC/Policy/Summary (L7-8) | verified | Files exist and are loaded by `test_public_schemas.py:40-87`; `spec/public/README.md:12-14`. |
| C06 published Decision/Landing/Bundle (L8-9) | verified | Files exist; `test_public_bundle_fixtures.py:56-79` validates fixtures; DSSE-envelope file also exists but is unlisted here. |
| C07 directory link (L9-13) | verified, minor completeness | Only the local EvidenceCollection draft is linked; wording now says directory keeps design sources. Published schemas are referenced by path, not linked individually. |
| C08 local draft validates all five R2 fixtures (L12-13) | **contradicted** | All five fail against the local draft (`unexpected field 'issued_at'`); published schema passes. The draft is stale vs #998 and no longer differs only in `$id`/`title`. |
| C09 publication gate list (L15-16) | contradicted/ambiguous | `$id`, versioning, DSSE payloadType table, and executable vectors are present/published; only external producer/consumer is missing. Sentence still presents them as one undifferentiated gate. |
| C10 drafts, not conformance certificates (L1-5) | verified | No external conformance run; `spec/public/README.md:6-7` disclaims conformance; `standards-claim-register.md:18-20` says no `conforms` claim. |
| C11 published schemas Draft 2020-12 objects (implied) | verified | All seven `spec/public/schemas/*.schema.json` have Draft 2020-12, `type: object`, title, `$id` prefix; `test_public_schemas.py:40-58` passes. |

### Findings

- **New #998 contradiction: local draft is stale.** Line 12-13 "validates all
  five R2 fixtures with Draft 2020-12" is false for the file linked on that
  line. #998 added required `issued_at` to the published EvidenceCollection
  schema, R2 fixtures, and conformance vectors, but not to the local design
  draft. Either sync the local draft with `spec/public/schemas/evidence-collection.schema.json`
  or change the line to state that the **published** schema validates the
  fixtures (it does; `test_public_schemas.py:59-84`) and the local copy is a
  stale reference.
- **Publication status cluster from the prior audit is resolved by #998**, with
  one nuance: the spec README now says owner-bootstrap publication was
  authorized in session, not root-signed C0 approval. If the root owner
  disputes that wording, `spec/public/README.md`/`profile.md` must change
  first; otherwise this page's status is correct.
- **Gate line still needs status split** (C09): publication of six wire
  schemas + DSSE envelope is done; external producer/consumer/conformance is
  not. DSSE payloadType is defined in `spec/public/profile.md:72-80` and the
  wrapper schema `dsse-envelope.schema.json`, though the schema only requires a
  non-empty string (uniqueness is profile-level).
- **Completeness:** the page lists five schemas + bundle but not the published
  `dsse-envelope.schema.json` (`spec/public/README.md:18`). Add it or point to
  the spec directory as the full index.
- **Cross-page:** `docs/design/verification/public-profile.md:62,275` still
  calls schema `$id`/publication pending and
  `docs/design/research/external-review-packet.md:42,88` still calls the
  profile draft target / publication a blocker; those need matching doc fixes.

### Proposed disposition (2026-12-17)

- `drift_type`: `sync-drift`/`doc-drift` (local draft vs published schema and
  fixtures; gate wording).
- `design_disposition`: `update-doc` for L12-16 (or sync the local draft);
  keep "design sources" status/owner-bootstrap wording.
- `repair_target`: doc (and the local schema copy under `docs/design/...`,
  which is documentation/design source).
- `owner_decision`: yes for D6 (neutral namespace/home) and root ceremony/live
  C0; no new decision needed for the owner-bootstrap publication label unless
  the root owner rejects it.
- Close verdict: **close as `update-doc`** — page is much closer than at the
  prior base; fix C08 and split the gate wording.
- Next action: sync or retire the local EvidenceCollection draft; state that
  `spec/public/schemas/evidence-collection.schema.json` validates the five R2
  fixtures; split publication gate into done vs open external adopter. No
  source or ledger edits from this report.
