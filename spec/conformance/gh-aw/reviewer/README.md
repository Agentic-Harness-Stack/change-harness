# gh-aw reviewer claim conformance

Offline, recorded fixtures for the Phase-0 gh-aw reviewer claim and static
workflow guard, replayed by `tests/test_gh_aw_conformance.py`. No network,
signer, or live gh-aw run. A claim is not evidence, an attestation, a permit,
or merge authority; the signer derives the subject and signs separately.

Cases:
- `positive/`: input claim, expected accepted claim, pinned findings digest.
- `negative/`: prose-only, extra-field, wrong-enum, authorizes-merge-true,
  oversized-findings, subject-mismatch, forbidden-workflow.

Every case has `expected.json`, `provenance.json`, and a declared input; missing
files fail closed. Provenance pins the schema version/SHA-256 and input hashes;
the positive case also pins the example workflow and expected claim. The gh-aw
upstream pin is pending ADR-0008, so this is local claim-schema conformance, not
upstream conformance. Fixtures are synthetic and sanitized; the
forbidden-workflow input contains forbidden constructs on purpose and is not a
usable workflow.