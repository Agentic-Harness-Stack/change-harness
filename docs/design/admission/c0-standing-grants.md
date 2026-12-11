# C0 Standing Grants and Reviewer Quorum

> Target design, not current enforcement. v0.1 is ADR 0040; standing C0 grants
> are not live. C0-scoped is a target grant scope, not a current admission risk
> class: `roles.py` has no C0-scoped profile and admission does not route it.


Goal: minimize human involvement. Root signs the constitution and scoped grants; agents execute within those grants.

## Layers

- **R0-R3**: agent-native path; no human per PR. R3 uses a root-signed standing grant plus reviewer attestations in distinct claimed seats; independence is verified only with registry evidence, or credential/trust-domain evidence once those target fields exist.
- **C0-scoped**: allowed only inside a root-signed standing grant, with two reviewer attestations in distinct claimed seats and deterministic evidence. The base contract does not prove pairwise independence.
- **C0-critical**: gate/verifier/root/signing keys/agent permissions/required checks. Per-change root signature or explicit root bypass; no standing grant can delegate it.

## Standing grant

```yaml
schema: change-harness/standing-grant/v0.1
grant_id: adapters-2026
issued_by: root-2026-01
valid_from: 2026-11-23
valid_until: 2027-02-28
scopes:
  - paths: ["templates/hosts/**", "docs/design/**"]
    risk: C0-scoped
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

- **Target:** the C0 path is matched against signed, unexpired grants from `root/`.
- If no grant: fail closed (current behavior).
- If grant: require two reviewer attestations (distinct principal/seat plus the claim fields actually present; credential/trust-domain fields are not enforceable today), no test-file changes (target; not structurally enforced yet), signed evidence, and a valid report.
- C0-critical always fails without a per-change root approval.

## Why

- Root is not a reviewer; root is the authority source.
- Agents can do the work and review inside delegated scope.
- The human only re-signs policy/grants or handles C0-critical exceptions.

## Author agnosticism

The grant and quorum cover reviewer seats only. Author and fixer identity, vendor, model, framework, and context are not grant fields or quorum inputs. Self-review prevention is out of scope; a deployment that needs it must add a separate org policy with author identity (ADR 0009). See `docs/design/admission/role-contract.md`.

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
live verifier recomputes them. Keep C0-critical root-only. Target decision:
`docs/adr/0002-agent-native-authority.md`.

This is the minimal-human path; it does not remove root.
