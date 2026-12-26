# R3 Standing Grants and Reviewer Quorum

> Target design, not current enforcement. v0.1 is ADR 0040; standing grants are
> not live. **C0 standing grants are rejected.** A grant may cover R3 scope only; a
contract guard fails if a shipped policy enables `c0_delegation`;
> every C0 change requires per-change root approval plus two C0-scoped seats.

Goal: minimize human involvement for R3. Root signs the constitution and
R3-scoped grants; agents execute within those grants. Root does not delegate C0.

## Layers

- **R0-R3**: agent-native path; no human per PR. R3 may use a root-signed R3
  standing grant plus reviewer attestations in distinct seats; independence is
  verified only with registry/trust-domain evidence once those target fields
  exist. Without a grant, R3 uses per-change root approval or blocks.
- **C0 (all scopes)**: never covered by a standing grant. Per-change root
  approval plus two C0-scoped reviewer attestations (distinct principal/key, at least one verified independent/security) and deterministic evidence.
  C0-critical and C0-scoped both require the per-change root proof; the root
  proof and seat proof bind the same candidate/policy/epoch/C0-path/evidence.
- **C0 standing grant**: rejected. It is not a current or target admission
  route; any document that claims otherwise is superseded by this page and the
  Design Contract.

## Standing grant

```yaml
schema: change-harness/standing-grant/v0.1
grant_id: adapters-2026
issued_by: root-2026-01
valid_from: 2026-11-23
valid_until: 2027-02-28
epoch: 7
root_manifest_digest: sha256:<manifest>
scopes:
  - paths: ["templates/hosts/**", "services/control-plane/**"]
    risk: R3
    required_seats:
      - qianwen
      - workbuddy
    require_distinct_vendor: true
forbidden_paths:
  - root/**
  - gate/**
  - .github/workflows/**
  - .kilo/agent/**
  - signing keys
```

## Gate behavior

- **R3 target:** the R3 path may be matched against signed, unexpired R3 grants
  from `root/`. The grant must match the current root manifest digest and epoch;
  a rotation/revocation makes it stale. If no valid grant: per-change root
  approval or fail closed.
- If an R3 grant matches: require two reviewer attestations in distinct
  principal/seat, and the independent/security seat must have **verified**
  operator/trust-domain independence. A `claimed` independence result is
  INCOMPLETE, not a pass. Also require no test-file changes (target; not
  structurally enforced yet), signed evidence, and a valid report.
- **C0 target:** never matches a grant. `single-owner` requires per-change
  owner-signed root approval verified by the verdict; `multi-custodian` requires
  per-change root approval + two C0-scoped seats (one verified
  independent/security); missing required evidence is denied. C0-critical and
  C0-scoped use the same profile-selected per-change path.

## Why

- Root is not a reviewer; root is the authority source.
- Agents can do the work and review inside delegated scope.
- The human only re-signs policy/grants or handles C0-critical exceptions.

## Author agnosticism

Grants and quorum cover reviewer seats only. Author and fixer identity, vendor,
model, framework, and context are not grant fields or quorum inputs in the
current base path. Design Contract target: R2+ excludes the author and
same-operator seats; R3 requires verified operator/trust-domain independence.
Until that is enforced, R2+ is blocked. See `role-contract.md`.

## Implementation

**Engine exists; live path absent.** `src/change_harness/root/grants.py` implements
grant signing/verification and `verification/verify.py` delegates a C0 check, but:

- the admission verifier reads `base_policy["c0_delegation"]`; no live
  admission loader reads `root/standing-grants.json` (`review/r3.py` reads it
  only for R3 readiness), and no such file or policy key is live;
- `trusted_evidence.py` passes `grant_verifier=None`, so the live path does not
  verify a grant;
- the verifier trusts policy-provided `quorum_ok`/`seats` and does not verify
  attestation signatures or recompute quorum in this C0 path;
- credential/trust-domain distinctness is not enforceable because `Attestation`
  has no such fields; `tests/` is not in the protected-prefix set, so "no
  test-file changes" is not structurally enforced.

To make this real: choose one root-grant delivery path (artifact vs policy
embedding), verify its signature/scope/expiry and recompute quorum, remove or
extend the credential/trust-domain requirement, and enforce the no-test-change
boundary. The current verifier's policy-supplied `signature_valid`/`quorum_ok`
and `seats` are not sufficient evidence; do not enable `c0_delegation` until a
live verifier recomputes them. Do not enable C0 delegation: C0 requires the
per-change root threshold plus two C0-scoped seats. Target decision:
`docs/adr/0002-agent-native-authority.md`.

This is the minimal-human path; it does not remove root.
