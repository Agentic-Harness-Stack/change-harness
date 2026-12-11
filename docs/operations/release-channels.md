# Release channels and support claims

Status: current governance note (2026-12-10). ADR 0040 remains the current v0.1
authority; ADR 0041-0044 are the target and are **not live**. Code and signed
artifacts win over this page.

An R2 Phase B deployment is allowed as consumer policy; it does not lift this freeze. **Release freeze:** no new tag, GitHub Release, PyPI publish, or production claim
is authorized until the v0.2 release gates pass. v0.2 is a single-repository
GitHub R0/R1/R2 usable release with a single-tenant Remote UI/control-plane; it
does not claim R3, multi-tenant, HA, or HSM/KMS. The product supports R3, but no
document may describe the R3 capability as live before a real R3 change.
An R2 Phase B deployment is allowed as consumer policy; it does not lift this freeze
or make the product R3 capability live. See [the v0.2 release scope](../releases/v0.2.md).
The experimental target-service code may remain in the tree, but the release setup
runbook is deferred.

**Recorded exception:** the `v0.1.0.dev0` prerelease/tag was published on
2026-12-10T10:05:51Z before this freeze was recorded. It remains an
**experimental preview** with no R3 or production claim; PyPI was not published.
Keeping the immutable tag is not permission to publish another release.

This page separates what is shipped in the v0.1 preview from what is being built
for the target service. The owner direction for `v0.1.0.dev0` is to publish the
target service artifacts too, but **experimentally**: a tag or artifact does not
by itself promote a target component to a supported production claim.

## Channels

| Channel | Artifacts | Claim | Required evidence |
|---|---|---|---|
| **v0.1.0.dev0 release bundle** | Five Python packages, Windows ZIP, Linux deb/rpm, control-plane image, Helm chart, compose/systemd, signer assets | One **experimental** v0.1 preview bundle; target service/signer components are included but not promoted to production | GitHub Release assets, image digest/SBOM/OSV/secret scan/cosign, native checksums/signature, `uvx` and five-package install checks. PyPI was not published for this tag. |
| **v0.1 core preview** | `change-harness` wheel/sdist, `ch` CLI, local console, reusable GitHub workflows | Offline/R0 gate preview; not a hosted product | Core CI, package install, release dry run, tag checksums |
| **v0.1 native CLI** | Windows portable ZIP, Linux deb/rpm | CLI packaging preview; the bundled `ch server` portion is target/experimental until the service scope is cut over | `native-build`, clean-host smokes, release artifacts |
| **Target service preview** | `change-harness-control-plane` wheel/image, Helm chart, compose/systemd, Remote UI | Target/experimental; single-tenant/single-node; no production claim | Dry run, image digest/SBOM/scan, a tagged pre-release, deployment drills |
| **Target signer preview** | `change-harness-signer` wheel, container/compose, systemd | Target/experimental; file-mounted key is self-hosted/private only | Package checks, signer `--check`, `/healthz`, key-custody review |
| **Publisher/merger** | `change-harness-publisher`, `change-harness-merger` wheels | Packages exist and the control-plane intake has a testable coordinator/adapter with injected hosts/verifiers; no HTTP trigger, durable intake, or live drill | Not claimable until a host publication/merge drill exists |

## Non-claims

The following are **not** v0.1 support claims and must not be described as live:

- hosted multi-tenant control plane, multi-tenant Remote UI, or GitLab UI;
- HA, PostgreSQL/object-store/queue runtime, or cross-replica session revocation;
- Managed App private keys in HSM/KMS (the current signer asset uses a mounted
  PEM for self-hosted/private deployments; the Managed HSM/KMS path is not
  implemented);
- publisher or merger production behavior, or a control-plane-only merge path;
- an R2 Phase B deployment as R3 evidence, or the product R3 capability as
  live before PPTForge has a real R3 change live;
- production credentials, consumer traffic, or Remote UI traffic before
  ADR 0043 §6.3 gates G1-G11 have evidence.

## Release gates

- A manual `release.yml` dispatch is a non-publishing dry run for wheels and
  native artifacts; it skips the image/registry, Helm packaging, signing,
  GitHub Release, and PyPI jobs.
- The manual [release artifact freeze](release-artifact-freeze.md) builds or
  collects the v0.2 artifacts from one commit, writes SHA-256 manifests and
  SBOMs where supported, and lists missing or blocked artifacts instead of
  claiming a complete release. It creates no tag and publishes nothing.
- A tag is the only publishing path. It does not satisfy the ADR 0043 acceptance
  gates and does not promote a target service to production.
- Target service production claims additionally need the security review,
  staging/canary, migration rehearsal, backup/restore, and rollback evidence
  listed in ADR 0043 §9 and the control-plane service specification §6.3.

## Unsupported or not-designed paths

- Multi-forge Remote UI, multi-tenant authorization, and managed reviewer pools
  remain out of scope.
- A self-hosted signer with a mounted PEM is not the Managed App HSM/KMS path.
- SQLite remains single-writer; one instance per tenant is the only supported
  topology.

## Related

- [ADR 0040](../adr/0040-v0-1-authority-decisions.md) — current v0.1 authority.
- [ADR 0041](../adr/0041-final-state-managed-control-plane.md) /
  [0042](../adr/0042-final-state-authority-and-rollout.md) /
  [0043](../adr/0043-hosted-service-contract-and-security.md) /
  [0044](../adr/0044-managed-app-key-custody-and-merge-authority.md) — target.
- [Control-plane service specification](../design/control-plane/final-control-plane-service.md).
- [Install and native packaging](start/install.md).
- [Release setup and next-tag runbook](release-setup.md) (Phase B; does not
  authorize a tag).
- [v0.1.0-preview.6 failed-tag incident](../reports/audits/2026-12-10-v0.1.0-preview.6-tag-incident.md).
