# Verifier provenance

Status: **target design**, 2026-12-10. This page incorporates the Tekton Chains
teardown and ADR 0047. It is **enforce-mode only**: observe mode does not require
or consume verifier provenance. It is not a current implementation claim; the
current trusted main workflow does not emit verifier-run provenance.

Related: [trusted verifier](trusted-verifier.md),
[verification profile](verification-profile.md),
[keyless signing mode](keyless-signing-mode.md),
[evidence collection](evidence-collection.md),
[landing authority](../admission/landing-authority.md),
[root lifecycle](../authority/root-manifest-lifecycle.md),
[ADR 0040](../../adr/0040-v0-1-authority-decisions.md),
[ADR 0045](../../adr/0045-local-first-evidence-observation.md),
[ADR 0047](../../adr/0047-verifier-provenance.md).

## 1. The problem

The gate currently trusts the verifier because it runs on the main side. That is
an assumption, not evidence. A compromised runner, a stale base, a wrong policy,
a PR-controlled cache/artifact, or a replayed run can produce a valid-looking
evidence bundle that does not describe what actually happened. Tekton Chains
solves the analogous problem for builds: an **observer** watches the completed
run, formats provenance, signs it, and stores it; the workload never formats its
own provenance.

Change Harness must do the same for its verifier. If the verifier process both
executes untrusted inputs and holds the signing identity, a malicious test can
request the key and sign arbitrary provenance. The design therefore separates
the **verifier sandbox** from the **provenance observer/signer**.

## 2. Threat model

| Threat | Failure without verifier provenance | Required property |
|---|---|---|
| Compromised runner/test sandbox | Evidence looks valid but was produced by a modified verifier | Observer outside the sandbox; runner measurement or downgraded claim |
| Signing key reachable by candidate code | Malicious test signs arbitrary provenance | No signing credential in the verifier sandbox; observer holds it |
| Wrong base/head/candidate tree | Evidence describes a different tree | Immutable input snapshot; digests in resolvedDependencies |
| Wrong policy/gates.lock/trust root | Verifier applies a candidate-controlled rule set | Load from base/out-of-band; candidate C0 changes refused |
| PR-controlled workflow/cache/artifact | PR influences its own evidence | Main-controlled observer/runner; no PR inputs |
| Replay/stale run | Old evidence reused | Gate nonce + invocation id + epoch + expiry + ledger uniqueness |
| Tampered evidence | Bundle modified after signing | DSSE PAE signature; provenance digest bound into permit/receipt |
| Missing provenance | Evidence accepted without builder proof | Enforce requires verified provenance; missing => INCOMPLETE |
| Builder impersonation | Attacker claims the verifier builder id | Builder id derived from certificate/SAN/workflow; key in verifier role |
| Hosted-runner overclaim | Provider-managed image treated as pinned | Record as `observed`; digest required only for self-hosted/R2+ |
| TOCTOU | Inputs change between hash and execution | Snapshot inputs immutably; hash the snapshot used |

## 3. Provenance issuer

- The **verifier sandbox** runs the candidate inputs. It has no signing key and
  no permission to write the provenance subject; it emits evidence/results to a
  handoff location.
- The **provenance observer/signer** is a separate job/controller/workload
  identity outside the sandbox. It reads the completed run status/results,
  verifies the handoff digest, constructs the SLSA provenance, and signs it.
- The observer must obtain `workflow_ref`, builder identity, and run metadata
  from the platform/controller, not from the candidate code. Where the platform
  cannot provide this (for example a GitHub-hosted runner image), the field is
  `observed`/`claimed`, not `verified`.
- If a deployment cannot separate observer and sandbox, it must label the
  provenance **self-attestation** and not claim the stronger property.
- Provenance is not sufficient for a `verified` test result. Both the result
  channel and the test inputs/config must be outside candidate-controlled code
  (separate process/container, clean import path, pinned launcher/config,
  base-controlled/hidden or digest-pinned test corpus, result/exit code the
  candidate cannot rewrite). Candidate test/config changes are C0 or invalidate
  the required test. If the sandbox executes candidate code in the same
  interpreter that writes the result, or the candidate can change the tests,
  the test report is `claimed`, even when the provenance is valid.

## 4. Provenance shape

Use SLSA v1 `Provenance` inside an in-toto statement; publish the custom
`buildType` schema so external consumers can validate the parameters.

```json
{
  "_type": "https://in-toto.io/Statement/v1",
  "subject": [
    {"name": "change-harness.evidence", "digest": {"sha256": "..."}},
    {"name": "git.result_tree", "digest": {"sha256": "..."}}
  ],
  "predicateType": "https://slsa.dev/provenance/v1",
  "predicate": {
    "buildDefinition": {
      "buildType": "https://change-harness.dev/verifier/v1",
      "externalParameters": {
        "repo": "owner/name",
        "base_sha": "<git commit>",
        "head_sha": "<git commit>",
        "candidate_tree_sha256": "<sha256>",
        "policy_digest": "sha256:...",
        "gates_lock_digest": "sha256:...",
        "trust_root_digest": "sha256:...",
        "root_manifest_digest": "sha256:...",
        "epoch": 7,
        "root_checkpoint_seq": 42,
        "root_checkpoint_digest": "sha256:...",
        "root_checkpoint_state": "active",
        "ledger_checkpoint_seq": 17, "ledger_checkpoint_digest": "sha256:<ledger-checkpoint>",
        "seat_registry_digest": "sha256:...",
        "gate_nonce": "<unique>",
        "command": ["ch", "verify", "..."]
      },
      "internalParameters": {
        "runner_image_digest": "sha256:... | observed:<provider-id>",
        "tool_versions": {"ch": "...", "git": "...", "opa": "..."},
        "workflow_ref": "owner/repo/.github/workflows/verdict.yml@<sha>"
      },
      "resolvedDependencies": [
        {"name": "git.base", "uri": "git+https://...", "digest": {"sha1": "<git commit>"}},
        {"name": "git.head", "uri": "git+https://...", "digest": {"sha1": "<git commit>"}},
        {"name": "candidate_tree", "digest": {"sha256": "..."}},
        {"name": "policy", "digest": {"sha256": "..."}},
        {"name": "gates.lock", "digest": {"sha256": "..."}},
        {"name": "trust_root", "digest": {"sha256": "..."}},
        {"name": "seat_registry", "digest": {"sha256": "..."}},
        {"name": "evidence-input", "digest": {"sha256": "..."}}
      ]
    },
    "runDetails": {
      "builder": {"id": "https://change-harness.dev/verifier/<deployment>"},
      "metadata": {
        "invocationId": "<gate-issued unique>",
        "startedOn": "...",
        "finishedOn": "..."
      },
      "byproducts": [
        {"name": "log", "digest": {"sha256": "..."}, "annotations": {"redaction": "ruleset/v1", "retention": "..."}},
        {"name": "trace", "digest": {"sha256": "..."}, "annotations": {"redaction": "ruleset/v1", "retention": "..."}}
      ]
    }
  }
}
```

Rules:

- `git.base`/`git.head` use Git commit ids (sha1 for SHA-1 repos; record the
  algorithm); `candidate_tree` is a sha256 **tree** digest and is also in
  `resolvedDependencies`, not only in externalParameters.
- All inputs are immutable digests/commit SHAs, not branches/tags. The verifier
  snapshots inputs and hashes the snapshot it executes to close TOCTOU.
- `policy`/`gates.lock`/`trust_root` are read from the base tree or an
  out-of-band pin, never from the candidate tree. A candidate that changes C0
  inputs must go through the C0 path. The verifier also binds the root
  checkpoint seq/digest/state, ledger checkpoint seq, and seat-registry
  digest/version/epoch it used, so a stale/frozen authority cannot be reused.
- `subject` contains evidence + result tree; it does **not** contain the
  DecisionReceipt that embeds the provenance digest. The decision is signed
  after the provenance; this avoids a circular digest.
- `invocationId` is gate-issued and unique per landing attempt; `gate_nonce` is
  in externalParameters. Uniqueness scope is `(deployment, repo, change,
  invocation)` and is enforced by the ledger, not just recorded. Provenance
  carries `expires_at`; an expired run is INCOMPLETE.
- `byproducts` logs/traces carry redaction ruleset/version and a retention
  class; raw secrets/PII are forbidden.
- **Concurrent runs are deterministic.** One invocation is authoritative per
  landing attempt. If multiple runs exist, they must have identical provenance
  inputs/digests; disagreement is INCOMPLETE, not “latest valid wins”. The gate
  records the selected digest and the selection rule in the DecisionReceipt; the
  others are byproducts, not authority.
- Sandbox-origin bytes are `raw` until an observer/collector outside the sandbox
  wraps and signs them. A sandbox-held key is not a trust signer.

## 5. Builder identity and isolation

- The builder id is derived from certificate issuer/SAN/workflow claims and the
  verifier key id; it is not a free-text label. The key must be in the verifier
  role of the root manifest.
- Root/policy pin `builder.id` plus certificate constraints (issuer, identity,
  workflow ref). A signature by a valid key with an unpinned builder is
  `claimed`, not `verified`.
- No PR-controlled cache, artifact, environment file, or tool installation is
  allowed in the verifier/observer jobs. Secrets are stripped.
- Hosted runners: the provider-managed image is recorded as
  `observed:<provider-id>`, not a sha256 digest. Digest pinning is required for
  self-hosted runners and R2+. The receipt states the coverage.
- Builder identity preference: workload identity (OIDC) + KMS for the observer;
  dedicated verifier key in HSM/KMS; cosign keyless with pinned certificate
  identity/issuer. A long-lived shared secret is not a builder identity.

## 6. Signing, storage, and verification

- The **observer** signs the DSSE PAE with the verifier key/certificate. Use a
  Sigstore bundle v0.3 or a detached DSSE envelope; no custom envelope.
- Store the bundle in CAS/OCI and record its digest in the DecisionReceipt,
  Permit, and ledger.
- Verification order:
  1. verify the provenance signature and certificate/key chain;
  2. match `builder.id`/certificate constraints to the pinned root/policy;
  3. check gate nonce/invocation id uniqueness, epoch, checkpoint seq, expiry;
  4. check base/head/candidate tree/policy/gates.lock/trust-root digests;
  5. check runner image/tool versions against policy (or mark observed);
  6. verify the subject evidence/result tree digests;
  7. derive `verified` or `INCOMPLETE`.
- Provenance itself is verified evidence; a signed but unpinned provenance is
  `raw`/`claimed`, not authority.

## 7. Integration

- **DecisionReceipt**: includes `verifier_provenance_digest`, `invocation_id`,
  `builder_id`, `root_manifest_digest`, `epoch`, `root_checkpoint_seq`,
  `root_checkpoint_digest`, `root_checkpoint_state`, `ledger_checkpoint_seq`, `ledger_checkpoint_digest`,
  `provenance_expires_at`, and authority coverage
  `raw|claimed|verified` for evidence, `claimed|verified` for independence; the hosted-runner image is recorded as activity
  `observed`, not authority.
- **Permit**: references the evidence/collection digest and the verifier
  provenance digest; a permit without verified provenance is not issued in
  enforce mode.
- **Root lifecycle**: verifier key/builder id are root-pinned; rotation/
  revocation invalidates old provenance.
- **Evidence collection**: provenance is a required item for the verifier stage;
  missing/expired/unpinned => INCOMPLETE.
- **Landing authority**: the verifier observes the candidate tree; the permit
  binds the landing object. Provenance does not authorize.

## 8. Failure modes

| Condition | Result |
|---|---|
| Missing provenance | INCOMPLETE; no permit |
| Signature invalid / unknown key | Refused |
| Builder id not pinned/cert mismatch | CLAIMED; no enforce permit |
| Base/head/candidate/policy/gates.lock mismatch | Refused; re-verify |
| Candidate controls policy/trust inputs | Refused; C0 path |
| Invocation id/nonce reused | Replay; refused |
| Epoch/checkpoint mismatch | Refused; re-verify |
| Runner image/tool unpinned | INCOMPLETE; observed only where allowed |
| Provenance subject != evidence/result tree | Refused |
| Expired provenance/checkpoint | INCOMPLETE |
| Signing key in sandbox | Design violation; refuse self-attestation claim |

## 9. Minimum credible v0 and deferrals

**v0 (enforce, R1+ first):**

- signed SLSA v1 statement from a main-controlled observer;
- workflow ref/commit, base/head/candidate tree, policy/gates.lock/trust-root
  digests, gate nonce/invocation id, epoch;
- one builder identity (existing OIDC or cosign);
- hosted runner image recorded as `observed`; digest required for self-hosted/
  R2+;
- storage/pointer + DecisionReceipt/Permit binding.

**Defer:** HSM/SPIFFE variants, byproducts/trace attestation, Rekor
transparency, multi-observer quorum, and hardware measurement. Add them only
after the v0 loop works.

## 10. Current / target boundary

- **Current**: trusted main workflow + App-owned check. The merge path now
  requires the configured adjudicator App id/installation, a same-head
  `change-harness/verdict` whose `external_id` matches the signed report, the
  signed report/permit bundles, and the candidate head/tree binding. Shadow mode
  publishes only `change-harness/shadow`/`neutral`. There is still no
  verifier-run provenance, builder pin, runner digest, or invocation binding, so
  do not call the current workflow "proven verifier".
- **Target**: observer-signed provenance required for enforce; pinned builder/
  runner; signature/storage; coverage; binding into DecisionReceipt/Permit/
  ledger.
- Tekton Chains is the design reference, not a dependency.

## 11. Open questions

Canonical status, owner, dependency, and next action are tracked in the
[design decision register](../research/design-decision-register.md). This page records context only; it does not
duplicate the open-decision list.

## 12. References

- [Tekton Chains teardown](../../reports/audits/2026-12-10-tuf-tekton-witness-teardown.md)
- [ADR 0047](../../adr/0047-verifier-provenance.md)
- [Landing authority](../admission/landing-authority.md)
- Tekton Chains v0.30.0 `docs/slsa-provenance.md`,
  `pkg/chains/formats/slsa/v2alpha4/**`, `docs/signing.md`, `docs/config.md`.
- SLSA v1 provenance specification.
