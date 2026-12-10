# Control Plane Design

Status: target specification; no production service is live.

- [Hosted control-plane service contract and security](final-control-plane-service.md)

This refines ADR 0041-0044; ADR 0045 adds the reviewed evidence/landing
target. The repository's `services/control-plane` is an experimental
single-tenant preview, not a production control plane. Target deployment assets
(image/compose/systemd/Helm, signer, Remote UI) exist, but multi-tenant/HA/
Managed HSM and the acceptance gates are not live. See
[release channels](../../operations/release-channels.md).
