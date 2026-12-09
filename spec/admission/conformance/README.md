# Conformance Fixtures

## Purpose

Conformance is the recorded, replayable evidence that Change Harness
interoperates with the formats and providers it claims to support. It is not a
live integration suite and it is not an adapter smoke test against whatever
upstream happens to be deployed today.

A conformance result must be reproducible offline from committed inputs, with
the upstream version pinned. Live checks may exist as advisory jobs, but they
must never be the only evidence for a conformance claim.

## Required rules

1. **Recorded, not live-only.** Every fixture is committed with its input,
   expected output, and provenance. CI replays the recorded fixture; it does not
   require network access, a live upstream service, or a mutable `latest` image.
2. **Pinned.** A fixture names the upstream version, tag, commit, or bundle
   digest it was captured from. Upstreams used by v0.1 are pinned in
   `upstream/pins.yaml`; a fixture that depends on a `pending` pin is not
   conformance-ready.
3. **Provenanced.** Each fixture directory carries a `provenance.json` with the
   source URL or document, upstream version or digest, capture date, capture tool
   and version, license, and the `sha256` of every input file.
4. **Sanitized.** No real tokens, private keys, signatures, credentials, or PII.
   OIDC fixtures use synthetic claims; signature fixtures use test keys or
   literal algorithm test vectors.
5. **Positive and negative cases.** A family is incomplete without malformed,
   expired, wrong-issuer, wrong-audience, wrong-tree, stale-head, replay,
   duplicate, and missing-signature cases, as applicable.
6. **Immutable goldens.** Do not edit an expected output in place to make a test
   pass. Add a versioned fixture and review the behavior change.
7. **Fail closed.** A missing fixture, unreadable provenance, unavailable replay
   tool, or absent expected output fails the conformance run. A case is skipped
   only when it is explicitly marked `not-applicable` with an owner and reason.
8. **Offline replay.** The required conformance command runs from a clean
   checkout without credentials. Networked capture is a separate, reviewed step
   that produces new fixtures.
9. **Data, not code.** Fixtures are inert JSON or text data. The verifier code
   that consumes them stays in `tests/` and `scripts/` under normal review.

## Required fixture families

| Family | Required fixtures | Current coverage |
|---|---|---|
| DSSE | Canonical payload bytes; `payloadType` `application/vnd.in-toto+json`; valid and invalid base64; one and multiple signatures; every signature verified; digest binds payload and signatures; malformed, empty, and extra-field rejection. | Inline unittest fixtures plus `fixtures/dsse-envelope.json`; provider transcripts remain absent. |
| in-toto Statement v1 | `_type`; subject name and digest selection order (artifact digest, then patch digest, then bundle digest); predicate shape; deterministic canonical form; CI token, signatures, and attestations excluded; malformed schema and non-object rejection. | Inline unittest fixtures plus `fixtures/intoto-statement.json`; provider transcripts remain absent. |
| OPA | Signed policy bundle plus manifest revision and OPA version; input document per case; expected `ALLOW`, `DENY`, or `ESCALATE`; policy digest; local shadow-classifier parity for every case; fail-closed result when the bundle, binary, or expected decision is missing. | Local classifier corpus in `policies/parity/cases.json` with `scripts/policy_parity.py` and `tests/test_policy_parity.py`. No recorded OPA evaluation fixture yet. |
| GitHub | Pull request payload; `workflow_run` and `merge_group` refs; OIDC claims; merge and result-tree responses; expected normalized change reference, permit fields, and fail-closed cases. | Adapter-level inline fixtures in `tests/test_github_forge.py`; no recorded HTTP transcripts yet. |
| GitLab | Merge request payload with `diff_refs`; merge-train or branch refs; OIDC claims with an audience list; merge and commit responses; expected normalized change reference and fail-closed cases. | Adapter-level inline fixtures in `tests/test_gitlab_forge.py`; no recorded API transcripts yet. |
| OPA and identity normalization (GitHub and GitLab) | The same normalized policy input evaluated for a GitHub principal and a GitLab principal, showing that policy decisions depend on normalized identity (issuer, subject, principal kind, seat) and not on raw provider-specific claims. Wrong-issuer and wrong-audience cases must deny. | Identity normalization is tested in `tests/test_identity.py`; policy and identity are not yet combined in a recorded OPA fixture. |
| Identity | GitHub OIDC claims; GitLab OIDC claims; SPIFFE subject; missing or non-string required claims; empty or mixed-type audience; token not retained in principal claims; static port rejects unknown tokens. | Inline unittest fixtures plus `fixtures/identity-claims.json`; provider transcripts remain absent. |
| Merge queue | Exact queued entry and candidate tree; queue epoch; stale head; base advance invalidates pending entries; out-of-order merge; duplicate enqueue; replay; concurrent one-winner; queue decision is not a permit; unknown and tampered entry rejection. | Inline unittest fixtures plus `fixtures/merge-queue-candidate.json`; provider transcripts remain absent. |

## Planned fixture layout

The following layout is the target. A minimal corpus is committed at
`spec/admission/conformance/fixtures/README.md`; OPA and provider transcripts remain absent.

```text
spec/admission/conformance/
  README.md
  fixtures/
    dsse/<case>/input.json
    dsse/<case>/expected.json
    dsse/<case>/provenance.json
    intoto/<case>/...
    opa/<provider>/<case>/input.json
    opa/<provider>/<case>/expected.json
    opa/<provider>/<case>/provenance.json
    identity/<provider>/<case>/...
    merge-queue/<provider>/<case>/...
```

A fixture-set manifest should list every fixture path, its `sha256`, and the
upstream pin it depends on. The manifest digest belongs in conformance output so
a run identifies exactly which corpus it replayed.

## Provenance record

Each fixture directory contains a `provenance.json` shaped like this:

```json
{
  "fixture": "dsse/round-trip",
  "source": {
    "type": "upstream-spec",
    "url": "https://github.com/secure-systems-lab/dsse",
    "version": "<tag-or-commit>"
  },
  "captured_at": "<RFC 3339 UTC timestamp>",
  "capture_tool": "<tool and version>",
  "license": "<SPDX identifier>",
  "upstream_pin": "upstream/pins.yaml#<pin-id>",
  "inputs": {
    "input.json": "sha256:<64 lowercase hex>"
  },
  "expected": {
    "result": "accepted"
  }
}
```

`provenance.json` is not a place for secrets. Record only public source
identity, versions, hashes, and sanitized expectations.

## Acceptance for a new adapter or format

An adapter or format is conformance-ready only when:

- every required family above has recorded fixtures with provenance;
- the upstream pin is no longer `pending`;
- positive and negative replay pass offline from a clean checkout;
- the local classifier and OPA decisions agree where both are consulted; and
- the conformance command fails closed on a missing or mismatched fixture.

## Current status

The repository has inline unittest coverage for DSSE, in-toto, identity, GitHub
and GitLab forge adapters, local policy parity, and the merge-queue primitive.
It has a minimal recorded corpus for DSSE, in-toto, identity, and merge queue.
OPA evaluation fixtures and provider-specific OPA/identity transcripts remain
absent. Until those exist, do not claim provider-neutral or upstream-certified
conformance.