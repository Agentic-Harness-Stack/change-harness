# C0 Standing Grants and Agent Quorum

Goal: minimize human involvement. Root signs the constitution and scoped grants; agents execute within those grants.

## Layers

- **R0-R3**: agent-native path; no human per PR. R3 uses a root-signed standing grant plus independent agent attestations.
- **C0-scoped**: allowed only inside a root-signed standing grant, with two independent agent seats and deterministic evidence.
- **C0-critical**: gate/verifier/root/signing keys/agent permissions/required checks. Per-change root signature or explicit root bypass. Never self-authorized by an agent.

## Standing grant

```yaml
schema: change-harness/standing-grant/v0.1
grant_id: adapters-2026
issued_by: root-2026-01
valid_from: 2026-11-23
valid_until: 2027-02-28
scopes:
  - paths: ["adapters/**", "docs/design/**"]
    risk: C0-scoped
    required_seats:
      - qianwen
      - workbuddy
    require_distinct_vendor: true
forbidden_paths:
  - root/**
  - core/gate/**
  - .github/workflows/**
  - .kilo/agent/**
  - signing keys
```

## Gate behavior

- C0 path is matched against signed, unexpired grants from `root/`.
- If no grant: fail closed (current behavior).
- If grant: require two independent agent attestations (distinct App IDs/vendors), no test-file changes, signed evidence, and a valid report.
- C0-critical always fails without a per-change root approval.

## Why

- Root is not a reviewer; root is the authority source.
- Agents can do the work and review inside delegated scope.
- The human only re-signs policy/grants or handles C0-critical exceptions.

## Implementation

1. Add signed `root/standing-grants.json` + bundle.
2. `trusted_evidence.py` verifies grant signature, scope, expiry, and seat quorum.
3. Add agent review checks for qianwen/workbuddy; store attestations in evidence.
4. Extend false-result drills: no grant, expired grant, wrong path, same-vendor seats, self-approval.
5. Keep C0-critical root-only.
6. Target decision: `docs/adr/0002-agent-native-authority.md`.

This is the minimal-human path; it does not remove root.
