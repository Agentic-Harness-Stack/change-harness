# Security

Status: current security reference plus final-state target.

- Threat model, tenant isolation, key custody, and incident/break-glass
  procedures.
- App private keys stay in an external HSM/KMS signer; the control plane and
  Remote UI never hold them.
- Authority boundary: [C0, embedded root, and trusted gate](../design/authority/c0-and-root.md).
- Verification: [trusted verifier](../design/verification/trusted-verifier.md)
  and [keyless signing mode](../design/verification/keyless-signing-mode.md).
- Historical R0 secret checklist: [production secrets](../design/history/production-secrets.md).
- Hosted-service security contract: [control-plane design](../design/control-plane/final-control-plane-service.md).

See [ADR 0006](../adr/0006-local-agent-trust-boundary.md),
[ADR 0037](../adr/0037-no-root-reference-bootstrap.md),
[ADR 0040](../adr/0040-v0-1-authority-decisions.md), and
[ADR 0044](../adr/0044-managed-app-key-custody-and-merge-authority.md).
