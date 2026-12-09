# Service

Status: target service documentation; the current service is an experimental
skeleton.

- Versioned API, tenancy/auth/audit, persistence/migrations, Remote UI, and
  HA/SLO.
- Design contract: [final control plane](../design/control-plane/final-control-plane-service.md).
- Host integration: [host adapters](../design/hosts/host-adapters.md).
- Operations: [control-plane Remote UI](../operations/control-plane-remote-ui.md)
  and [control-plane upgrade](../operations/control-plane-upgrade.md).
- Provider target: [private GitLab](../operations/providers/gitlab-self-hosted.md).
- Product and security context: [product domain](../product/README.md) and
  [security domain](../security/README.md).

See [ADR 0041](../adr/0041-final-state-managed-control-plane.md) and
[ADR 0043](../adr/0043-hosted-service-contract-and-security.md).
