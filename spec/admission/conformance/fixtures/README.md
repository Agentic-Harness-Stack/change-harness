# Recorded Conformance Fixtures

This directory holds recorded, test-only JSON fixtures for the provider-neutral
primitives exercised by `tests/test_conformance_fixtures.py`. The parent rules
live in `spec/admission/conformance/README.md`.

## What these files are

- **Recorded, not live.** Each file is recorded input data. Tests replay it
  offline; they do not call GitHub, GitLab, an OIDC issuer, a signature service,
  or any network endpoint.
- **Test-only.** They are not live attestations, production evidence, merge
  permits, or authorization to perform an external action. A `QueueDecision.ok`
  produced by replaying the merge-queue fixture is a queue-local transition, never a merge permit.
- **Synthetic and sanitized.** Key IDs, signatures, claims, and SHAs are fake.
  No bearer tokens, private keys, production signatures, credentials, or real
  PII are present. The DSSE signature is a base64-encoded test marker, not a
  valid signature over the payload.
- **Pinned.** The test pins the canonical DSSE envelope digest, the canonical
  in-toto statement digest, and the expected normalized fields. A fixture edit
  that changes those values must update the pin deliberately after review; do
  not edit a golden in place to make a test pass.
- **Module-valid.** Fixtures use the exact shapes the existing
  `change_harness` modules validate. Unknown fields are not added to a DSSE
  envelope because `change_harness.evidence.dsse` rejects extra fields.

## Inventory

| File | Primitive | Pins |
|---|---|---|
| `dsse-envelope.json` | `change_harness.evidence.dsse` | `payloadType` `application/vnd.in-toto+json`, canonical payload, fake `keyid`/`sig`, envelope digest. |
| `intoto-statement.json` | `change_harness.evidence.intoto` | Statement v1 `_type`, subject name and sha256 digest, custom `predicateType`, test-only predicate, statement digest. |
| `identity-claims.json` | `change_harness.identity` | GitHub-like and GitLab-like synthetic claims, expected normalized principal fields, no token. |
| `merge-queue-candidate.json` | `change_harness.review.merge_queue` | One candidate entry with base/head/tree SHAs and queue epoch, plus expected queue transitions. |

The DSSE fixture wraps the recorded in-toto statement: decoding its payload and
parsing it yields the same object as `intoto-statement.json`. The identity and
merge-queue fixtures keep metadata outside the module payload so the tests can
pass the exact sub-objects to the modules.

## Extending the corpus

1. Add one inert `.json` file per case under this directory. Prefer a clear,
   versioned name; do not put executable content or a live capture tool here.
2. Sanitize it before committing. Use synthetic identities, fake key IDs and
   signatures, synthetic SHAs, and fake timestamps. Never add a token, private
   key, production signature, credential, or PII.
3. Match the module's strict shape. For example, a DSSE envelope must contain
   exactly `payloadType`, `payload`, and `signatures`, and each signature must
   contain exactly `keyid` and `sig`. A merge-queue entry must carry 40-hex
   base/head/tree SHAs and a non-negative integer `queue_epoch`.
4. Add a positive test in `tests/test_conformance_fixtures.py` that loads the
   file, parses it with the existing module, and asserts the expected fields. If
   the fixture is digest-pinned, compute the canonical digest and pin it in the
   test.
5. Add negative cases as separate files and assert that the module rejects them.
   Keep positive and negative cases separate so a failure names the case.
6. Run the focused test, then the full suite:

   ```powershell
   $env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_conformance_fixtures.py" -v
   $env:PYTHONPATH='src'; python -m unittest discover -s tests -v
   ```

   On POSIX shells use `PYTHONPATH=src python -m unittest ...`.

These are starting single-file fixtures. The planned nested
`<family>/<case>/{input,expected,provenance}.json` layout in the parent README
can wrap them later once a provenance manifest and upstream pins are recorded;
until then, do not treat this directory as a complete conformance claim.