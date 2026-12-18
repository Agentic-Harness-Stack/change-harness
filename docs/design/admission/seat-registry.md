# Seat registry and reviewer identity

Status: **target design**, 2026-12-10. This is a design contract for the
root-signed seat/identity registry that the role contract, evidence functionaries,
and reviewer independence depend on. It is not a current implementation claim.

Related: [role contract](role-contract.md), [reviewer onboarding](reviewer-onboarding.md),
[evidence collection](../verification/evidence-collection.md),
[root lifecycle](../authority/root-manifest-lifecycle.md),
[ADR 0005](../../adr/0005-human-minimal-operating-policy.md),
[ADR 0009](../../adr/0009-author-agnostic-admission.md),
[ADR 0045](../../adr/0045-local-first-evidence-observation.md),
[ADR 0046](../../adr/0046-root-lifecycle.md),
[ADR 0048](../../adr/0048-evidence-collection.md).

## 1. The problem

“Two distinct claimed seats” is not a registry. Without a root-signed seat/identity
contract:

- a reviewer can self-register or change its own provider/model/framework claims;
- “independent” is a string comparison, not an identity/trust-domain fact;
- functionary maps cannot tell a verified seat from a claimed one;
- revocation/rotation has no identity object to revoke;
- R1/R2 quorum cannot be computed deterministically from pinned inputs.

The registry is the missing join between the root manifest (authority), the
reviewer attestation (claim), and the evidence policy (functionary).

## 2. Scope and non-goals

In scope:

- root-signed `SeatRegistry` listing seat identities, keys, provider/model/framework/
  context claims, trust-domain/credential references (target), and revocation.
- registry digest/version/epoch bound into policy, attestation, evidence, permit.
- verification rules for `claimed` vs `verified` identity/independence.
- rotation/revocation of seats and keys.

Out of scope:

- a new identity provider or VC/DID stack; the registry references existing keys,
  OIDC/certificate identities, and (when available) trust domains.
- self-registration by an agent; only the root/registry role signs.
- per-PR human approval; seats may be human or agent principals.

## 3. SeatRegistry object

```
schema: change-harness/seat-registry/v1
registry_id, version, epoch
issued_at, expires
root_manifest_digest
signer: {role: policy|root, key_ids, threshold}
seats: [
  {
    seat_id,
    principal: {kind: human|agent|service, identity},
    keys: [{key_id, keytype, scheme, public_key}],
    provider, model_family, framework, context,
    trust_domain: <target ref> | null,
    credential: <target ref> | null,
    status: active|suspended|revoked,
    valid_from, valid_until
  }
]
revocations: [{seat_id, key_id, reason, effective_epoch}]
digest: <JCS(registry payload excluding digest/signatures)>
```

Rules:

- The registry is a DSSE object with a unique `payloadType`; signatures are over
  the PAE and excluded from the payload digest.
- It is signed by the policy role threshold (or root for genesis/rotation) and
  pinned in the root manifest/trust root.
- A seat has one or more content-signing keys; a GitHub token/App key is not a
  content-signing key.
- `provider`/`model_family`/`framework`/`context` are self-reported unless
  provider/gateway-signed; the registry records the provenance level.
- `trust_domain`/`credential` are target fields. If absent, independence is
  `claimed`, not `verified`; the design must not claim otherwise.
- Every registry change bumps `version`/`epoch`; a seat/key revocation is
  permanent for the effective epoch. Registry digest/version are bound into the
  policy, attestation, evidence collection, and permit.

## 4. Verification and independence

Identity verification:

1. verify the attestation signature with a key in an active seat;
2. verify the registry signature/threshold and root/policy pin;
3. check registry `version`/`epoch`/`digest` matches the policy/permit;
4. check seat/key validity/revocation.

Independence:

- **claimed**: distinct seat ids and distinct public keys; provider/model/
  framework/context are self-reported.
- **verified**: additionally require a verified `trust_domain`/credential or
  provider/gateway-signed provenance that the registry records as verified.
- Quorum counts distinct **seat ids/public keys**, not duplicate attestations; a
  seat cannot be counted twice.
- Author-agnostic base contract: the author overlay (ADR 0009) may exclude a
  matching attestation, but the registry does not make author identity a quorum
  input.
- A seat that cannot hold/invoke a content signer stays advisory; it is never in
  quorum.

## 5. Lifecycle

- **GENESIS**: root signs the initial registry with the initial seats.
- **ADD**: root/policy adds a seat/key; version/epoch bump; policy digest
  updated; no self-registration.
- **SUSPEND/REVOKE**: mark the seat/key revoked, bump epoch; existing
  attestations become invalid; re-verify/re-attest.
- **ROTATE**: add the new key, overlap window, then revoke the old key; the
  registry records both; permits/evidence under the old key are invalid after
  the effective epoch.
- **RECOVER**: a compromised seat is suspended; root/policy re-issues; evidence
  from the compromised key is quarantined.

## 6. Integration

- **Role contract**: reviewer attestations bind seat id/key; quorum is computed
  from the registry.
- **C0**: C0-C and C0-S are per-change root + two distinct C0-scoped seats (at least one verified independent/security); they
  are not standing-grant scopes. R3 may use a root-signed standing grant; a C0
  grant route is rejected. `roles.py` routes C0 with two reviewers + root and the shipped policy\n  enables `c0_approval` 2/2, but no live root/seat registry exists, so C0\n  remains target-only.
- **EvidencePolicy**: functionaries reference registry seat ids/keys; an
  unlisted signer is `claimed`/`raw`, never a required type.
- **Verifier provenance**: builder id/key may be a verifier seat in the registry.
- **Permit/DecisionReceipt**: carry `registry_digest`, `registry_version`,
  `registry_epoch`, and `independence_class`.
- **Root lifecycle**: registry is root/policy-pinned; rotation/revocation uses
  the same epoch discipline.

## 7. Failure modes

| Condition | Result |
|---|---|
| Registry missing/expired/unsigned | INCOMPLETE; no verified seats |
| Registry digest/version/epoch mismatch | Refused; re-resolve |
| Seat/key revoked/suspended | Attestation invalid |
| Duplicate key/seat counted twice | Quorum error; refused |
| Unlisted signer | `claimed`/`raw`; never satisfies a required type |
| Missing trust-domain/credential | `claimed` independence, not `verified` |
| Self-registered seat | Refused |
| Revoked key in a new attestation | Refused; incident |

## 8. Current / target boundary

- **Current**: author-agnostic admission, reviewer attestations, and a
  root-signed registry concept exist in code/ops; there is no live root-signed
  registry as the design source of truth. R1 remains blocked by the absent live
  registry and per-seat content signers.
- **Target**: signed SeatRegistry, root/policy pin, registry digest/version/epoch
  in policy/evidence/permit, claimed/verified independence.
- Do not claim “verified independence” until the registry and functionary
  mapping are live.

## 9. Open questions

Canonical status, owner, dependency, and next action are tracked in the
[design decision register](../research/design-decision-register.md). This page records context only; it does not
duplicate the open-decision list.

## 10. References

- [Role contract](role-contract.md), [reviewer onboarding](reviewer-onboarding.md)
- [Evidence collection](../verification/evidence-collection.md)
- [Root lifecycle](../authority/root-manifest-lifecycle.md)
- ADR 0005/0009/0045/0046/0048
