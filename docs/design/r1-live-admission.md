# R1 Live Admission: managed root, reviewer connectors, and quorum wiring

## Status

Design proposal. GitHub path first. This is the detailed design that turns the
adopter experience in [provisioning-and-onboarding](provisioning-and-onboarding.md)
into concrete contracts and flows. It does not change the admission trust model
in [ADR 0005](../adr/0005-human-minimal-operating-policy.md); it automates the
manual steps that currently keep the R1 live gate blocked.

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

- **Managed (default):** keychain, TPM, or encrypted file; automated signing.
- **High-assurance (optional):** offline machine, HSM, or threshold custody
  (2-of-3); retains the manual ceremony. Custody changes, admission semantics do
  not.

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
in `spec/v0.1/attestation.schema.json`, including base/head, tree, policy digest,
evidence digest, grant, verdict, expiry, and key id. The signature is a DSSE
envelope over the canonical payload, exactly what `verify_quorum` expects.

### Default connector

A `KiloCodeConnector` is the default because the kilo-code cloud agent is already
integrated with GitHub. Onboarding then runs without a question:

1. `identity()` and `public_key()` resolve the reviewer's existing GitHub-backed
   identity; no second key is introduced when one already exists.
2. `root_registry` builds the unsigned candidate from that public key.
3. `RootSigner.sign` signs the registry and the digest is pinned.
4. At review time `review()` runs the agent over the exact tree and returns the
   attestation.

An agent that cannot hold a key or sign an attestation reports
`can_sign() == False`, stays advisory, and is never admitted into quorum. This is
a capability check performed by the tool, not a decision the adopter makes.
Agents cannot self-register: the root still signs the registry.

### Independence is enforced by the engine, not assumed

The connector supplies identity, but trust is decided by `verify_quorum`, which
already rejects the author and any fixer and enforces distinct vendor, model
family, framework, and context. A connector cannot override these constraints.

### Open integration item

The exact mechanism by which kilo-code exposes its GitHub-backed identity and
signing capability (App identity, OIDC federation, or hosted key) is not defined
in this repository and must be taken from kilo-code's own interface contract.
The port above is stable against all three; the concrete `KiloCodeConnector`
adapter must not be implemented against an assumed mechanism.

## R1-C: quorum spec and orchestration

### Quorum spec

The quorum schedule is declared as data instead of being implied by workflow
glue. It maps each risk to the seats and independence constraints the existing
`QuorumPolicy` already consumes.

```json
{
  "schema": "change-harness/quorum-spec/v0.1",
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

The R1 default is one independent seat (`primary_reviewer`) for a tests-only
change. This matches `roles._RISK_PROFILES` and ADR 0005. Higher quorum (N-of-M)
is a later declaration; the schedule can raise the count but the engine never
lowers the risk minimum.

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
defined in provisioning: run `ch onboard`, authorize the App once, and save the
recovery phrase.

## Fail-closed matrix

Every condition below already has a deterministic rejection; the design adds no
warning-only path.

| Condition | Rejection code |
|---|---|
| Missing or unsigned registry | `UNTRUSTED_SEAT` / registry verification failure |
| Attestation signature does not verify | `INVALID_SIGNATURE` |
| Wrong base, head, tree, policy, or evidence binding | `SUBJECT_MISMATCH` / `BINDING_MISMATCH` |
| Attestation outside validity window | `NOT_YET_VALID` / `EXPIRED` |
| Author or fixer reviews own change | `AUTHOR_SELF_ATTESTATION` / `FIXER_SELF_ATTESTATION` |
| Duplicated seat, principal, or independence dimension | `DUPLICATE_*` |
| Reviewer verdict is not APPROVE | `NOT_APPROVE` |
| Quorum shortfall | quorum shortfall with accepted and missing counts |
| R3 without a verified grant | grant authority failure |

## Implementation milestones

1. `RootSigner` port and a managed secure-area implementation with deterministic
   phrase-derived keys and restore.
2. `ReviewerConnector` port and the `KiloCodeConnector` adapter against the
   confirmed kilo-code interface contract.
3. `QuorumSpec` schema and loader that produces the existing `QuorumPolicy`.
4. Provisioning wiring: registry build, root signing, digest pin in one onboarding
   run.
5. CI orchestration that collects attestations and calls `check_admission_inputs`.
6. Live R1 tests-only canary, followed by negative, replay, and stale runs.

## Acceptance

- A fresh repository reaches a live R1 tests-only merge using only the three
  adopter actions.
- The positive canary merges with one registered seat and no human click; missing
  registry, bad signature, wrong tree, self-review, expiry, and quorum shortfall
  all fail closed.
- A stale permit and a replayed attestation are refused.
- No factory App id, trustee, or fingerprint appears in the consumer tree and
  `root/self-hosted.json` is absent.
- R2 and R3 stay closed until their prerequisites pass a live canary.
