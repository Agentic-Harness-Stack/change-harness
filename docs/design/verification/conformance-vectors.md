# Verifier and evidence conformance vectors

Status: **target design fixtures**, 2026-12-10. This page provides illustrative
JSON vectors and negative cases for ADR 0047 (verifier provenance) and ADR 0048
(evidence collection). They are design fixtures; the R2 public-profile corpus now has executable design
fixtures, while P1 still turns the full schema vectors into conformance tests. No real keys, digests, or secrets.

Related: [public profile](public-profile.md),
[verifier provenance](verifier-provenance.md),
[evidence collection](evidence-collection.md),
[landing authority](../admission/landing-authority.md),
[root lifecycle](../authority/root-manifest-lifecycle.md),
[seat registry](../admission/seat-registry.md),
[design decision register](../research/design-decision-register.md).

## 1. Verifier provenance vector

```json
{
  "_type": "https://in-toto.io/Statement/v1",
  "subject": [
    {"name": "change-harness.evidence", "digest": {"sha256": "<evidence-digest>"}},
    {"name": "git.result_tree", "digest": {"sha256": "<candidate-tree>"}}
  ],
  "predicateType": "https://slsa.dev/provenance/v1",
  "predicate": {
    "buildDefinition": {
      "buildType": "https://change-harness.dev/verifier/v1",
      "externalParameters": {
        "repo": "owner/repo",
        "base_sha": "<git-base-commit>",
        "head_sha": "<git-head-commit>",
        "candidate_tree_sha256": "<candidate-tree>",
        "policy_digest": "sha256:<policy>",
        "gates_lock_digest": "sha256:<gates-lock>",
        "trust_root_digest": "sha256:<trust-root>",
        "root_manifest_digest": "sha256:<root-manifest>",
        "epoch": 7,
        "root_checkpoint_seq": 42,
        "root_checkpoint_digest": "sha256:<root-checkpoint>",
        "root_checkpoint_state": "active",
        "ledger_checkpoint_seq": 17,
  "ledger_checkpoint_digest": "sha256:<ledger-checkpoint>",
        "seat_registry_digest": "sha256:<seat-registry>",
        "gate_nonce": "<gate-nonce>",
        "command": ["ch", "verify", "--repo", "owner/repo"]
      },
      "internalParameters": {
        "runner_image_digest": "sha256:<runner-image>",
        "tool_versions": {"ch": "<version>", "git": "<version>", "opa": "<version>"},
        "workflow_ref": "owner/repo/.github/workflows/verdict.yml@<sha>"
      },
      "resolvedDependencies": [
        {"name": "git.base", "uri": "git+https://github.com/owner/repo", "digest": {"sha1": "<base>"}},
        {"name": "git.head", "uri": "git+https://github.com/owner/repo", "digest": {"sha1": "<head>"}},
        {"name": "candidate_tree", "digest": {"sha256": "<candidate-tree>"}},
        {"name": "policy", "digest": {"sha256": "<policy>"}},
        {"name": "gates.lock", "digest": {"sha256": "<gates-lock>"}},
        {"name": "trust_root", "digest": {"sha256": "<trust-root>"}},
        {"name": "seat_registry", "digest": {"sha256": "<seat-registry>"}},
        {"name": "evidence-input", "digest": {"sha256": "<evidence-digest>"}}
      ]
    },
    "runDetails": {
      "builder": {"id": "https://change-harness.dev/verifier/<deployment>"},
      "metadata": {
        "invocationId": "<gate-issued-invocation>",
        "startedOn": "2026-12-10T15:00:00Z",
        "finishedOn": "2026-12-10T15:00:42Z"
      },
      "byproducts": [
        {"name": "log", "digest": {"sha256": "<log>"},
         "annotations": {"redaction": "ruleset/v1", "retention": "audit"}},
        {"name": "trace", "digest": {"sha256": "<trace>"},
         "annotations": {"redaction": "ruleset/v1", "retention": "audit"}}
      ]
    }
  }
}
```

Acceptance: subject evidence/tree match; builder id is pinned; all resolved
dependencies and root/ledger/checkpoint/registry digests match; invocation is
unique; signature covers the DSSE PAE; provenance is not expired.

## 2. Raw EvidenceCollection vector

```json
{
  "schema": "change-harness/evidence-collection/v1",
  "repo": "owner/repo",
  "change_ref": "change-123",
  "base": {"commit": "<base>", "tree": "<base-tree>"},
  "head": {"commit": "<head>", "tree": "<head-tree>"},
  "candidate_tree": {"tree": "<candidate-tree>", "strategy": "merge"},
  "diff_digest": "sha256:<diff>",
  "policy": {"id": "default", "version": 1, "digest": "sha256:<policy>", "engine": "opa", "epoch": 7},
  "root_manifest_digest": "sha256:<root-manifest>",
  "epoch": 7,
  "root_checkpoint_seq": 42,
  "root_checkpoint_digest": "sha256:<root-checkpoint>",
  "root_checkpoint_state": "active",
  "freeze_seq": 1,
  "freeze_record_digest": "sha256:<freeze-record>",
  "ledger_checkpoint_seq": 17,
  "ledger_checkpoint_digest": "sha256:<ledger-checkpoint>",
  "seat_registry_digest": "sha256:<seat-registry>",
  "seat_registry_version": 3,
  "seat_registry_epoch": 7,
  "coverage": {
    "executed": ["verifier", "test", "policy", "scan", "review"],
    "observed": [],
    "unobserved": [],
    "reasons": []
  },
  "items": [
    {
      "kind": "verifier",
      "type": "https://slsa.dev/provenance/v1",
      "digest": "<provenance-envelope-digest>",
      "payload_digest": "sha256:<payload>",
      "signer": {"kind": "workload", "identity": "https://change-harness.dev/verifier/<deployment>", "key_id": "<verifier-key>"},
      "subject": {"repo": "owner/repo", "base": "<base>", "head": "<head>", "head_tree": "<head-tree>", "candidate_tree": "<candidate-tree>", "diff_digest": "sha256:<diff>", "policy_digest": "sha256:<policy>"},
      "coverage": {"executed": ["provenance"], "observed": [], "unobserved": [], "reasons": []},
      "issued_at": "2026-12-10T15:50:00Z",
      "expires_at": "2026-12-10T16:00:00Z",
      "nonce": "<nonce>",
      "epoch": 7
    },
    {
      "kind": "test",
      "type": "change-harness/test-report/v1",
      "digest": "<test-envelope-digest>",
      "payload_digest": "sha256:<payload>",
      "signer": {"kind": "workload", "identity": "https://change-harness.dev/verifier/<deployment>", "key_id": "<verifier-key>"},
      "subject": {"repo": "owner/repo", "base": "<base>", "head": "<head>", "head_tree": "<head-tree>", "candidate_tree": "<candidate-tree>", "diff_digest": "sha256:<diff>", "policy_digest": "sha256:<policy>"},
      "coverage": {"executed": ["unit", "integration"], "observed": [], "unobserved": [], "reasons": []},
      "issued_at": "2026-12-10T15:50:00Z",
      "expires_at": "2026-12-10T16:00:00Z",
      "nonce": "<nonce-test>",
      "epoch": 7
    },
    {
      "kind": "scan",
      "type": "change-harness/dependency-scan/v1",
      "digest": "<dependency-scan-envelope-digest>",
      "payload_digest": "sha256:<payload>",
      "signer": {"kind": "workload", "identity": "https://security.example/workflow", "key_id": "<security-key>"},
      "subject": {"repo": "owner/repo", "base": "<base>", "head": "<head>", "head_tree": "<head-tree>", "candidate_tree": "<candidate-tree>", "diff_digest": "sha256:<diff>", "policy_digest": "sha256:<policy>"},
      "coverage": {"executed": ["dependency-scan"], "observed": [], "unobserved": [], "reasons": []},
      "issued_at": "2026-12-10T15:50:00Z",
      "expires_at": "2026-12-10T16:00:00Z",
      "nonce": "<nonce-scan>",
      "epoch": 7
    },
    {
      "kind": "policy",
      "type": "change-harness/policy-decision/v1",
      "digest": "<policy-decision-envelope-digest>",
      "payload_digest": "sha256:<payload>",
      "signer": {"kind": "workload", "identity": "https://change-harness.dev/verifier/<deployment>", "key_id": "<verifier-key>"},
      "subject": {"repo": "owner/repo", "base": "<base>", "head": "<head>", "head_tree": "<head-tree>", "candidate_tree": "<candidate-tree>", "diff_digest": "sha256:<diff>", "policy_digest": "sha256:<policy>"},
      "coverage": {"executed": ["policy"], "observed": [], "unobserved": [], "reasons": []},
      "issued_at": "2026-12-10T15:50:00Z",
      "expires_at": "2026-12-10T16:00:00Z",
      "nonce": "<nonce-policy>",
      "epoch": 7
    },
    {
      "kind": "review",
      "type": "change-harness/review-attestation/v1",
      "digest": "<review-envelope-digest-a>",
      "payload_digest": "sha256:<payload>",
      "signer": {"kind": "key", "identity": "seat-a", "key_id": "<seat-a-key>"},
      "subject": {"repo": "owner/repo", "base": "<base>", "head": "<head>", "head_tree": "<head-tree>", "candidate_tree": "<candidate-tree>", "diff_digest": "sha256:<diff>", "policy_digest": "sha256:<policy>"},
      "coverage": {"executed": ["review"], "observed": [], "unobserved": [], "reasons": []},
      "issued_at": "2026-12-10T15:50:00Z",
      "expires_at": "2026-12-10T16:00:00Z",
      "nonce": "<nonce-a>",
      "epoch": 7
    },
    {
      "kind": "review",
      "type": "change-harness/review-attestation/v1",
      "digest": "<review-envelope-digest-b>",
      "payload_digest": "sha256:<payload>",
      "signer": {"kind": "key", "identity": "seat-b", "key_id": "<seat-b-key>"},
      "subject": {"repo": "owner/repo", "base": "<base>", "head": "<head>", "head_tree": "<head-tree>", "candidate_tree": "<candidate-tree>", "diff_digest": "sha256:<diff>", "policy_digest": "sha256:<policy>"},
      "coverage": {"executed": ["review"], "observed": [], "unobserved": [], "reasons": []},
      "issued_at": "2026-12-10T15:50:00Z",
      "expires_at": "2026-12-10T16:00:00Z",
      "nonce": "<nonce-b>",
      "epoch": 7
    }
  ],
  "conflicts": [],
  "collection_digest": "sha256:<collection>"
}
```

Acceptance: this is an illustrative target vector, not yet an executable
fixture. JCS digest covers header + items + conflicts, excluding
`collection_digest`/`trust`/summary; every item binds its own subject; no raw
item satisfies a required type. The R2 policy below requires two review seats;
the collection now carries two distinct review items. Items are shown in
logical order; the canonical JCS order is `(kind, type, signer.key_id, digest)`
before hashing. Repeated header/item fields must match; item `epoch` is outside the subject
object but is required on the item.

## 3. EvidenceSummary payload vector

The JSON below is the DSSE payload; `payloadType`/`signatures` live in the
DSSE envelope, not inside this payload.

```json
{
  "schema": "change-harness/evidence-summary/v1",
  "collection_digest": "sha256:<collection>",
  "verifier_key_id": "<verifier-key>",
  "coverage": {
    "activity": {"executed": ["verifier", "test", "policy", "scan", "review"], "observed": [], "unobserved": []},
    "authority": {"verified": ["review_key"], "claimed": ["review_independence"], "raw": []},
    "incomplete_reasons": []
  },
  "items": [
    {"digest": "<provenance-envelope-digest>", "trust": "verified", "reason": "functionary+freshness+subject"},
    {"digest": "<test-envelope-digest>", "trust": "verified", "reason": "isolated result channel + base-controlled test inputs/config + subject"},
    {"digest": "<policy-decision-envelope-digest>", "trust": "verified", "reason": "policy functionary + subject"},
    {"digest": "<dependency-scan-envelope-digest>", "trust": "verified", "reason": "security functionary + subject"},
    {"digest": "<review-envelope-digest-a>", "trust": "verified", "reason": "seat-a key registered"},
    {"digest": "<review-envelope-digest-b>", "trust": "verified", "reason": "seat-b key registered"}
  ],
  "summary_result": "PASS"
}
```

Acceptance: illustrative target only; summary is verifier-signed; `verified` is
required for every required type; `claimed`/`raw` never satisfy a required type;
`INCOMPLETE` never passes. `summary_result: PASS|BLOCKED|INCOMPLETE` maps to
gate `ALLOW|DENY|INCOMPLETE`. Executable fixtures are required before a
conformance claim.

## 4. Executable design fixtures

The draft public profile has an executable design corpus under
`docs/design/verification/fixtures/public-profile/`:

| Fixture | Expected | Covers |
|---|---|---|
| `r2-positive.json` | PASS | required types, two seats, functionaries, subject binding |
| `r2-missing-dependency-scan.json` | INCOMPLETE | missing required type |
| `r2-wrong-candidate.json` | INCOMPLETE | subject/tree mismatch |
| `r2-forged-review.json` | INCOMPLETE | signer not in policy functionaries |
| `r2-one-seat.json` | INCOMPLETE | review quorum below `min_seats` |

They are validated by
`tests/contract/docs/test_public_profile_fixtures.py`. These are design
fixtures, not a production verifier; they prove that the written R2 policy and
vectors are internally consistent. The illustrative vectors below remain the
source for the future $id-backed schema.

## 4. EvidencePolicy vector

```json
{
  "schema": "change-harness/evidence-policy/v1",
  "id": "default",
  "version": 1,
  "issued_at": "2026-12-10T00:00:00Z",
  "expires": "2027-01-10T00:00:00Z",
  "audience": {"repo": "owner/repo", "risk_class": "R2"},
  "root_manifest_digest": "sha256:<root-manifest>",
  "epoch": 7,
  "requirements": {
    "verifier_provenance": {"max_age_seconds": 600, "required_coverage": ["executed"], "min_trust": "verified"},
    "test": {"max_age_seconds": 600, "required_coverage": ["executed"], "min_trust": "verified"},
    "policy_decision": {"max_age_seconds": 600, "required_coverage": ["executed"], "min_trust": "verified"},
    "dependency_scan": {"max_age_seconds": 3600, "required_coverage": ["executed"], "min_trust": "verified"},
    "review_attestation": {"max_age_seconds": 1800, "required_coverage": ["executed"], "min_trust": "verified"}
  },
  "stages": {
    "verifier": {
      "required": ["verifier_provenance", "test", "policy_decision"],
      "functionaries": [{"type": "key", "id": "<verifier-key>"}],
      "rego": [{"name": "tests", "module_digest": "sha256:<rego>"}]
    },
    "security": {
      "required": ["dependency_scan"],
      "functionaries": [{"type": "key", "id": "<security-key>"}],
      "rego": []
    },
    "review": {
      "required": ["review_attestation"],
      "min_seats": 2,
      "functionaries": [{"type": "key", "id": "<seat-a-key>"}, {"type": "key", "id": "<seat-b-key>"}]
    }
  },
  "artifacts": {"bind": ["base", "head", "candidate_tree", "diff_digest"]}
}
```

Acceptance: signed by the policy role; audience/epoch/root match; Rego modules
digest-bound; expiry enforced.

## 5. Negative cases

| ID | Scenario | Expected |
|---|---|---|
| V-N1 | Missing verifier provenance | INCOMPLETE; no enforce permit |
| V-N2 | Builder id unpinned/cert mismatch | CLAIMED; no enforce permit |
| V-N3 | Candidate tree differs from provenance | REFUSED; re-verify |
| V-N4 | Invocation/nonce reused | REFUSED/INCOMPLETE; replay |
| V-N5 | Root checkpoint `state=frozen` | FROZEN; no consumption |
| V-N6 | Root checkpoint digest/seq mismatch | REFUSED |
| V-N7 | Seat registry digest/version/epoch mismatch | REFUSED |
| V-N8 | Provenance expired | INCOMPLETE |
| V-N9 | Sandbox-origin bytes unsigned | RAW; no required type |
| E-N1 | Required type missing | INCOMPLETE |
| E-N2 | Raw/claimed item offered for required type | REFUSED |
| E-N3 | Signer not a functionary | CLAIMED; not counted |
| E-N4 | Duplicate/conflicting evidence | INCOMPLETE unless multiplicity allows |
| E-N5 | Expired evidence/checkpoint | INCOMPLETE |
| E-N6 | Rego error/undefined | BLOCKED |
| E-N7 | Collection digest mismatch | REFUSED |
| E-N8 | Item subject is another tree | REFUSED |
| E-N9 | Redaction failure | INCOMPLETE |
| E-N10 | Required item uses ephemeral retention | INCOMPLETE |
| L-N1 | Landed tree != candidate tree | INCIDENT/REVERT_PENDING |
| L-N2 | Second live permit for one landing object | REFUSED |
| L-N3 | Stale lease/fencing token | REPLAY; refused |
| L-N4 | Batch partial landing | PARTIAL_LANDING incident |

## 6. P1 mapping

These vectors become:

1. schema validation fixtures for `VerifierProvenance`, `EvidenceCollection`,
   `EvidenceSummary`, `EvidencePolicy`;
2. positive fixtures for the happy path;
3. negative tests V-N1–V-N9, E-N1–E-N10, L-N1–L-N4;
4. a conformance document for an external producer/consumer of ACA/evidence;
5. no runtime dependency and no new signature format.

## 7. References

- [Verifier provenance](verifier-provenance.md) (ADR 0047)
- [Evidence collection](evidence-collection.md) (ADR 0048)
- [Landing authority](../admission/landing-authority.md)
- [Root lifecycle](../authority/root-manifest-lifecycle.md)
- [Standards claim register](../research/standards-claim-register.md)
- [Design decision register](../research/design-decision-register.md)
