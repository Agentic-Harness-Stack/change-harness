# Security

Status: current security reference plus final-state target.

- Threat model, tenant isolation, key custody, and incident/break-glass procedures.
- App private keys stay in an external HSM/KMS signer; the control plane and Remote UI never hold them.
- See ADR 0006/0037/0040/0044 and [trusted verifier](../design/trusted-verifier.md).
