# Prior Art and Standards Adoption

## Why this workstream exists

Change Harness must not rebuild proven primitives. This workstream decides what to adopt, adapt, or build, and adds license/security/maintenance checks before adoption.

## Adopt / Adapt / Build matrix

| Area | Community prior art | Decision | Acceptance |
|---|---|---|---|
| Merge queue / candidate tree | Bors-ng, Zuul, Prow Tide, GitHub merge queue | **Adapt** | provider-neutral queue port; candidate tree rebind; stale head rejection |
| Provenance / attestations | in-toto, SLSA, Sigstore cosign, Rekor, Tekton Chains | **Adopt formats, adapt semantics** | SLSA/in-toto predicate shape; cosign verification; agent quorum predicate |
| Policy | OPA, Conftest, Gatekeeper, Kyverno | **Adapt** | policy bundle digest; deterministic local fallback; path/risk parity tests |
| Service/agent identity | SPIFFE/SPIRE, OIDC | **Adopt** | workload identity; short-lived credentials; no static agent key in PR jobs |
| Root trust / updates | TUF | **Adapt** | signed root metadata; key rotation and revocation; offline root |
| Supply chain | Syft, Grype, OpenSSF Scorecard | **Adopt later** | SBOM, CVE gate, scorecard report in daily/weekly |
| Test evidence | JUnit, Bazel, Nix, TestGrid/Prow | **Adopt JUnit; adapt reproducibility** | JUnit freshness; expected IDs; reproducible build digest |
| Agent orchestration | LangGraph, AutoGen, CrewAI, MCP | **Do not use as authority** | orchestration may propose work; it cannot approve/merge |
| Secrets / KMS | Vault, cloud KMS, OIDC federation | **Adapt** | no repo-scoped secrets in PR workflows; short-lived signing |

## Non-goals

- Do not adopt a vendor SaaS merge queue as the trust root.
- Do not trust an agent framework's self-reported state as evidence.
- Do not add a dependency without license, version pin, CVE, and maintenance review.
- Do not replace in-toto/SLSA/JUnit with novel formats where a standard exists.

## Integration backlog

1. Map the existing evidence bundle to an SLSA/in-toto predicate and test cross-verification.
2. Add an OPA/Conftest policy parity test against the local classifier before replacing it.
3. Use cosign-attested agent attestations rather than ad-hoc signatures.
4. Add SPIFFE/SPIRE/ OIDC identity binding for agent/service principals.
5. Adopt TUF-style signed root metadata for gates, policies, revocations.
6. Add SBOM/CVE/Scorecard to daily/weekly cadence.
7. Compare candidate-tree behavior with Bors/Zuul/Prow before implementing merge queue.
8. Record each adopt/adapt/build decision in an ADR with license and security evidence.

## Current status

This is a backlog workstream, not implemented. It is required before claiming provider-neutral or production-grade supply-chain guarantees.
