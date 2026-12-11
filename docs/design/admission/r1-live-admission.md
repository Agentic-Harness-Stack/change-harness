# R1 Live Admission: managed root, reviewer connectors, and quorum wiring

> Target design, not current enforcement. v0.1 root path is high-assurance/offline; managed custody is not a boundary.


## Status

Design proposal. GitHub path first. This turns the adopter experience in
[provisioning-and-onboarding](../adoption/provisioning-and-onboarding.md) into concrete
contracts and flows. It does not lower the R1 bar: R1 remains blocked until a
reviewer connector exposes a verified content-signing capability and the root
custody mode is chosen.

The R1 target is **one registered reviewer + hidden/verification**, not a
strong pairwise/independent claim. Author identity and self-review prevention
are out of scope (ADR 0009).

## Conclusion

The R1 gate engine already exists and is exercised in tests. What is missing is
not policy logic but the supply of three real, wired inputs: a root that can sign
without an offline ceremony, a reviewer that can produce an attestation without
manual key handling, and a declared quorum schedule that drives CI. This document
defines those three supplies and the sequence that binds them.

## What already exists versus what is missing

| Capability | Status | Location |
|---|---|---|
| Path to risk classification | implemented | `change_harness.policy.classify` |
| Risk to reviewer count and role routing | implemented | `change_harness.roles.route_change` (`R1=1`) |
| Deterministic quorum verification | implemented | `change_harness.attestation.verify_quorum` |
| Admission composition | implemented | `change_harness.admission.admit`, `admit_with_policy` |
| Admission-input verdict, per-agent key mode | implemented | `scripts/check_admission_inputs.py` |
| Unsigned registry candidate | implemented | `scripts/root_registry.py` |
| Offline registry signing | implemented, manual | `scripts/root_sign_registry.py` |
| Consumer scaffold | implemented, placeholders only | `scripts/init_consumer_root.py` |
| Root signing without an offline ceremony | **missing** | managed root, below |
| Reviewer key and attestation without manual steps | **missing** | reviewer connector, below |
| Declared quorum schedule and CI orchestration | **missing** | quorum spec, below |

The manual `init_consumer_root` next steps (offline ceremony, two Apps, cosign
pairs, policy signing, ruleset) are the burden this design removes. They remain
valid as the high-assurance fallback.

## Design overview

Three new provider-neutral ports sit in front of the existing engine and are
wired during `ch onboard`:

```text
RootSigner          signs the seat registry and trust policy
ReviewerConnector   supplies a reviewer identity and produces attestations
QuorumSpec          declares seats and the risk to quorum schedule
```

The engine's verifiers, DSSE envelope format, exact-tree binding, and ledger are
unchanged. The ports only replace who produces the signatures the engine already
knows how to verify.

## R1-A: managed root

### Problem

Root authority today requires an offline machine, cosign, and a multi-step
ceremony. That is correct for high-value deployments and is unreasonable as the
default for a new project. ADR 0007 still requires a per-deployment root; managed
mode changes how that root is held, not that each deployment has its own.

### Model

A recovery phrase is the only human-held secret. The root signing key is derived
from it deterministically and held in a local secure area; the operator never
handles a PEM or a cosign key file.

```text
recovery phrase + deployment id
        |  (KDF: PBKDF2/HKDF over a fixed domain separator)
        v
root signing material
        |  sealed into the local secure area
        v
RootSigner (keychain / TPM / encrypted file)
```

### Contract

```python
class RootSigner:
    def key_id(self) -> str: ...
    def public_key(self) -> bytes: ...          # PEM, committed as the trust anchor
    def sign(self, canonical_bytes: bytes) -> Envelope: ...  # DSSE/cosign envelope
```

- `derive_root(phrase, deployment_id)` is deterministic: the same phrase and
  deployment id always produce the same root key, satisfying ADR 0007 without
  sharing a factory root.
- `seal(material)` stores the key encrypted at rest in the local secure area.
- `restore(phrase, deployment_id)` rebuilds the signer on a new machine; this is
  the only use of the phrase after onboarding.
- `sign` is invoked automatically by provisioning to sign the seat registry and
  trust policy. It produces the same envelope shape `root_sign_registry.py`
  already verifies, so the verifier is unchanged.

### Boundary that does not disappear

The recovery phrase is root control itself. Anyone who holds it can rebuild the
root and sign any artifact; there is no recovery mechanism that weakens this.
Managed mode replaces "manage a key file" with "manage a phrase"; it does not
remove the responsibility. The phrase is shown once and must be backed up before
provisioning continues.

### Custody modes

- **Managed (target convenience, not a boundary):** the tool may offer the OS
  keychain with a risk label. Final-state production roots use high-assurance
  offline/HSM or an external signer (ADR 0042/0044); managed custody is not
  accepted as a production boundary.
- A same-user OS keychain is a convenience seal, not a boundary against a local
  agent. Without a separate non-Administrator principal/VM/external signer, the
  tool must show an explicit choice: same-user keychain with a risk label,
  high-assurance offline/HSM, or defer. No silent downgrade.
- **High-assurance:** offline machine, HSM, or threshold custody (2-of-3);
  retains the manual ceremony.
- **Explicit risk-labeled encrypted file:** only when the user explicitly
  accepts that a same-user local agent may reach the root material; not a
  boundary and not the default.

v0.1 starts 1-of-1; 2-of-3 is a later upgrade. Root appears only for onboarding,
registry/trust-policy signing, revocation/freeze, and C0-critical work; it is
not used by daily evidence, reviewer, permit, or merge jobs.

## R1-B: reviewer connectors

### Problem

A reviewer needs a verifiable identity (a public key) and the ability to sign an
attestation over the exact tree under review. Today each agent generates a cosign
pair, ships the public key, and signs by hand. The adopter should never do this,
and should not be asked which agent to use when a sound default exists.

### Port

```python
class SeatIdentity:
    principal: str
    vendor: str
    model_family: str
    framework: str
    context: str

class ReviewRequest:
    change_id: str
    repo: str
    base_sha: str
    head_sha: str
    tree_sha: str
    policy_digest: str
    evidence_bundle_digest: str
    grant_id: str | None

class ReviewerConnector:
    def identity(self) -> SeatIdentity: ...
    def public_key(self) -> bytes: ...
    def can_sign(self) -> bool: ...
    def review(self, request: ReviewRequest) -> Attestation: ...
```

`review` returns the signed `change-harness/attestation/v0.1` document defined
in `spec/admission/schemas/attestation.schema.json`, including base/head, tree, policy digest,
evidence digest, grant, verdict, expiry, and key id. The signature is a DSSE
envelope over the canonical payload, exactly what `verify_quorum` expects.

### Default connector

No connector is a hardcoded default. A code-level audit of the open-source
Kilo client runtime (`Kilo-Org/kilocode`, MIT; VS Code, JetBrains, CLI, core,
and gateway) found no content-signing capability: no DSSE/in-toto/attestation
module, no asymmetric key generation or signing call (`generateKeyPair`,
`createSign`, `subtle.sign` are absent; every `crypto.subtle` use is a SHA-256
digest for OAuth PKCE or file hashing), no keychain/keytar/safeStorage/libsecret
integration, and no signing-library dependency. The only credentials present
are authenticators, not content keys: JWT/device-flow bearer tokens for the LLM
gateway, OAuth tokens, and AWS SigV4 request signing. This matches the public
documentation (2026-01) and is now established from the source rather than
inferred from docs. Therefore the Kilo connector cannot reuse its
GitHub/LLM identity as an attestation key; mode B (runtime-held signer) is not
available in the current runtime. Onboarding must provision a separate mode C
content-signing key (external KMS/HSM/signer) for the Kilo seat. R1 stays
blocked until that key exists, its public key is in the root-signed registry,
and the connector can produce a DSSE attestation. If no mode C signer is
available either, the connector stays advisory.

- Preferred connector modes are **B** (agent runtime holds/invokes its own
  content signer) and **C** (external KMS/HSM/signer). The tool never copies
  another seat's private key.
- **A** (tool-held sealed key for one seat) is not a default; it is an explicit,
  single-seat, user-informed mode because the tool would become a reviewer
  signer.
- A GitHub token or GitHub App authentication key is **not** a content signature
  and cannot be reused as an attestation key.
- "No second key" is valid only if the connector already exposes a hosted or
  OIDC-fed content signer. The code-level audit found no such signer in the
  open-source runtime, so "no second key" does not hold for Kilo today; a
  second, mode C key is required. The hosted Cloud backend is source-available
  with its security/abuse-protection code excluded, so an undisclosed hosted
  signer cannot be assumed: it counts only if Kilo exposes a per-seat public
  key and a signing endpoint under a real interface contract.
- If `can_sign()` is false, the connector stays advisory and never enters
  quorum. Agents cannot self-register; the root still signs the registry.

### Independence is enforced among reviewers

The connector supplies identity, but trust is decided by `verify_quorum` among
reviewers only. Author and fixer are outside the trust model (ADR 0009); there
is no author/fixer rejection.

R1 is one **registered** reviewer plus hidden/verification. A single seat cannot
prove pairwise/strong independence; R2 requires two reviewers with distinct
principal and seat, plus the vendor/model/family/framework/context claims that
`_distinct_conflict` actually compares. Credential and trust-domain fields do
not exist on `Attestation` and are **not checked**; adding them requires new
attestation fields and verifier checks. Model/framework claims are
provenance-aware and unknown claims do not count. R1 remains blocked live until
a root-signed registry and the admission variables exist.

### Audit result

The port is stable against the three modes; the concrete adapter must not be
implemented against an assumed mechanism. The code-level audit of the
open-source runtime answers the checklist below: mode B is not present, so the
adapter must target mode C. A hosted mode-B signer could change this only if
Kilo later exposes it under a real interface contract (per-seat public key plus
a signing endpoint).

Verification checklist before a Kilo connector can enter quorum, with the
audit findings (open-source runtime):

1. Does it expose a public key for content signing, separate from GitHub auth?
   **No.**
2. Is the key per reviewer seat/principal, or shared? **No such key exists.**
3. Can it sign an arbitrary canonical payload (DSSE envelope) over the exact
   tree, with no hidden rewriting? **No; no signing call exists.**
4. Can the tool verify the signature offline against the registered public key?
   **No signature to verify.**
5. Does it report key_id/version/rotation/revocation? **No.**
6. Can it attest vendor/model_family/framework/context, or are those unknown?
   **No attestation capability; such claims would be unknown.**
7. Can the same identity sign consistently across runs, without per-run key
   churn? **No signing identity.**
8. Does the agent runtime or an external KMS/HSM hold the key (B/C), rather
   than handing it to the tool (A)? **Neither B nor C is built in; a mode C
   key must be provisioned externally.**

Net: `can_sign()` is false for the current runtime. The connector stays
advisory until an external mode C key is provisioned and registered; R1 stays
blocked until then.

### External CLI reviewer profile (Open Code Review)

A reviewer that ships as an independent CLI binary rather than an importable
library is integrated through the existing `CommandReviewerAdapter`, not a
bespoke class. The reference candidate is Alibaba Open Code Review (OCR): a Go,
Apache-2.0 hybrid review CLI (deterministic file selection, bundling and rule
matching plus an LLM agent) that emits line-level findings as JSON or SARIF.

**Wiring is configuration only.** `ReviewerSpec.command` invokes the binary
through the documented placeholders and `CH_REVIEW_*` environment variables;
the adapter already handles timeout, non-zero exit, and output discovery. OCR's
JSON/SARIF is consumed by `parse_reviewer_output`, which already maps both
formats to `ReviewerOutput`, so no OCR-specific parsing code is added.

**Advisory by default.** OCR exits zero on a completed review even when it
reports findings, holds no change-harness content-signing key, and cannot
produce the DSSE attestation `verify_quorum` requires; its LLM remains
prompt-injectable. Therefore `can_sign()` is false and OCR supplies findings as
additional evidence. It never carries the verdict, which stays with the
deterministic machine checks.

**Path into quorum needs an explicit decision.** OCR findings count toward a
registered reviewer only when a valid content signature is supplied: mode A,
where the harness wraps and signs the output as a single-seat reviewer
(explicit, user-informed), or mode C, where an external KMS/HSM signs. Until
that signing path is chosen, the connector stays advisory and is not counted in
quorum.

## R1-C: quorum spec and orchestration

### Quorum spec

The quorum schedule is target data, not a current loader. The example below is
**illustrative**; no `QuorumSpec` producer/loader exists and the schema id is
not a tracked `spec/` schema. The existing `QuorumPolicy` still consumes the
profile/policy inputs directly.

```json
{
  "schema": "change-harness/quorum-spec/admission/schemas",
  "seats": [
    {
      "name": "primary_reviewer",
      "connector": "kilo-code",
      "identity": {
        "principal": "agent:kilo",
        "vendor": "kilo-code",
        "model_family": "REQUIRED_FROM_CONNECTOR",
        "framework": "REQUIRED_FROM_CONNECTOR",
        "context": "REQUIRED_FROM_CONNECTOR"
      }
    }
  ],
  "rules": {
    "R1": {
      "required_seats": 1,
      "required_seat_names": ["primary_reviewer"],
      "independence": {
        "distinct_vendor": true,
        "distinct_model_family": true,
        "distinct_framework": true,
        "distinct_context": true
      }
    }
  }
}
```

The R1 default is one **registered** seat (`primary_reviewer`) plus
hidden/verification for a tests-only change. It does not claim pairwise/strong
independence. R2 requires two reviewer attestations in distinct claimed seats;
independence is verified only with supporting registry evidence (or
credential/trust-domain evidence once those target fields exist). Higher quorum
(N-of-M) is a later declaration; the schedule can raise the count but the engine
never lowers the risk minimum.

### Orchestration sequence

```text
1. pull request opened or updated
2. quality gate runs and produces evidence (independent producer)
3. orchestrator invokes the seat's ReviewerConnector
4. connector returns one signed attestation over the exact tree
5. check_admission_inputs verifies registry and attestation (per-agent keys),
   runs quorum, and emits the admission-input verdict
6. trusted_evidence validates the verdict and binds authority-set hash,
   registry digest, and attestation-set digest into evidence
7. permit is issued for the exact tree, merger lands it, receipt is recorded
```

Today step 3 is carried by the `workflow_run` event chain; the provider-neutral
`ForgePort` and `MergeQueuePort` seams already exist for a standalone
orchestrator. Moving the orchestrator does not change steps 5 to 7.

## End-to-end R1 tests-only flow

A tests-only pull request is the first live target.

```text
author agent opens PR under tests/**
        |
quality evidence + hidden tests
        |
KiloCodeConnector.review -> signed attestation
        |
check_admission_inputs -> ok verdict (1 seat, per-agent key)
        |
trusted_evidence -> evidence bound to authority and tree
        |
exact-tree permit -> merger -> receipt and ledger
```

No human reviews or merges at any step. The human actions remain the three
defined in provisioning: run `ch onboard`, complete up to two App authorization
consents (adjudicator and merger), and save the recovery phrase.

## Fail-closed matrix

Where a rejection is marked not implemented, the design describes intent rather than the current verifier; the design adds no
warning-only path.

| Condition | Rejection code |
|---|---|
| Missing or unsigned registry | `UNTRUSTED_SEAT` / registry verification failure |
| Attestation signature does not verify | `INVALID_SIGNATURE` |
| Wrong base, head, tree, policy, or evidence binding | `SUBJECT_MISMATCH` / `BINDING_MISMATCH` |
| Attestation outside validity window | `NOT_YET_VALID` / `EXPIRED` |
| GitHub token/App auth key used as attestation | `INVALID_SIGNATURE` / connector capability failure |
| Connector not in root-signed allowlist | not implemented; the allowlist exists but no rejection code is emitted yet |
| Reviewer lacks independent content signer | not implemented; no such code exists in the verifier |
| Same-user root storage without explicit risk choice | root custody failure |
| Duplicated seat, principal, or independence dimension | `DUPLICATE_*` |
| Reviewer verdict is not approve | `NOT_APPROVE` |
| Quorum shortfall | quorum shortfall with accepted and missing counts |
| R3 without a verified grant | grant authority failure |

## Implementation milestones

1. `RootSigner` port and a managed implementation backed by a separate
   principal/VM/TPM user-presence or external signer; no same-user fallback.
2. `ReviewerConnector` port and the candidate Kilo adapter only after the
   content-signing interface is verified; otherwise use another B/C connector.
3. `QuorumSpec` schema and loader that produces the existing reviewer-only
   `QuorumPolicy`; R1 is one registered seat plus hidden/verification.
4. Provisioning wiring: registry build, root signing, digest pin in one onboarding
   run.
5. CI orchestration that collects attestations and calls `check_admission_inputs`.
6. Live R1 tests-only canary, followed by negative, replay, and stale runs.

## Acceptance

- A fresh repository reaches a live R1 tests-only merge using only the three
  adopter actions.
- The positive canary merges with one registered seat and no human click, under
  an explicit conditional risk acceptance: R1 is tests-only, R2 requires two
  reviewers before expansion, and hidden/verification compensate test bypass
  but cannot prove a same operator did not control both author and reviewer.
  Missing registry, bad signature, wrong tree, missing content signer,
  GitHub-token attestation, expiry, and quorum shortfall all fail closed.
  Self-review prevention is not claimed.
- A stale permit and a replayed attestation are refused.
- No factory App id, trustee, or fingerprint appears in the consumer tree and
  `root/self-hosted.json` is absent.
- R2 and R3 stay closed until their prerequisites pass a live canary.
