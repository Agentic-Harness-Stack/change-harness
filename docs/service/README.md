# Service

Status: target service documentation; the current service is an experimental
skeleton.

The service-authority slice now has separate runtime identities:

| Package | Role | Key custody |
|---|---|---|
| `services/control-plane` | webhooks, publication intake, tenant-scoped Remote UI reads | no App/root/reviewer private key; calls the signer |
| `services/signer` | signs GitHub App JWTs, mints short-lived installation tokens | the only App private-key holder |
| `services/publisher` | verifies gate-signed artifacts, re-reads the host head, publishes one status | no private key; no merge |
| `services/merger` | verifies a consumed permit for the exact result tree and merges | no check creation; no App key |

The control-plane package boundaries are `api/`, `remote_ui/`, `auth/`, `tenancy/`, `audit/`, `webhooks/`, `persistence/`, `signer_client/`, and `publication_requests/`.
`control_plane.publication_requests.coordinator` binds stored intake rows to the
publisher and merger packages with injected hosts/verifiers. Publication
success is never merge authority, and the control-plane API exposes no merge
route.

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
