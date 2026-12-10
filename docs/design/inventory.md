# Design Status Inventory

Status: governance inventory (2026-12-10). This page lists every design page and its lifecycle. It is navigation, not an enforcement claim.

### Status vocabulary

The `Status` column is a **lifecycle/document-kind** label, not an ADR decision
state. `target` means not live even when its ADR is accepted; `historical`
includes dated audit records; `research` is reference. ADR decision state lives
in the ADR index/status JSON.

| Page | Status | Evidence / disposition |
|---|---|---|
| [README.md](README.md) | index | Directory/index navigation. |
| [audit-2026-12-10.md](audit-2026-12-10.md) | historical | First design audit for the pages at 3472a07; evidence, not a contract. |
| [audit-2026-12-10-v2.md](audit-2026-12-10-v2.md) | historical | Design-level v2 audit: all 63 inventory pages, 44 registered ADRs, seat registry, core technical checks, advancedness scores. |
| [admission/README.md](admission/README.md) | index | Directory/index navigation. |
| [admission/author-principal-mapping.md](admission/author-principal-mapping.md) | current | Current implementation contract; code/tests win over prose. |
| [admission/c0-standing-grants.md](admission/c0-standing-grants.md) | target | Target design; not live in v0.1. |
| [admission/landing-authority.md](admission/landing-authority.md) | target | Target design; reviewed, not live in v0.1. |
| [admission/r1-live-admission.md](admission/r1-live-admission.md) | target | Target design; not live in v0.1. |
| [admission/reviewer-onboarding.md](admission/reviewer-onboarding.md) | target | Target design; not live in v0.1. |
| [admission/role-contract.md](admission/role-contract.md) | mixed | Current subset plus target expansion; check the page status. |
| [admission/seat-registry.md](admission/seat-registry.md) | target | Target design; root-signed seat/identity registry; not live in v0.1. |
| [adoption/README.md](adoption/README.md) | index | Directory/index navigation. |
| [adoption/adoption-experience.md](adoption/adoption-experience.md) | target | Target design; not live in v0.1. |
| [adoption/first-value.md](adoption/first-value.md) | target | Tier 0–2 first-value flow, metrics, and upgrade boundaries; not live. |
| [adoption/local-ui.md](adoption/local-ui.md) | current | Current implementation contract; code/tests win over prose. |
| [adoption/new-project-bootstrap.md](adoption/new-project-bootstrap.md) | current | Current implementation contract; code/tests win over prose. |
| [adoption/provisioning-and-onboarding.md](adoption/provisioning-and-onboarding.md) | target | Target design; not live in v0.1. |
| [architecture/README.md](architecture/README.md) | index | Directory/index navigation. |
| [architecture/directory-structure.md](architecture/directory-structure.md) | historical | Historical record; not current guidance. |
| [architecture/factory-product-consumer.md](architecture/factory-product-consumer.md) | mixed | Current subset plus target expansion; check the page status. |
| [architecture/repository-layout.md](architecture/repository-layout.md) | current | Current implementation contract; code/tests win over prose. |
| [architecture/runtime-contract.md](architecture/runtime-contract.md) | current | Current implementation contract; code/tests win over prose. |
| [architecture/source-layout.md](architecture/source-layout.md) | transitional | Slice 0 landed; domain moves are owner-authorized/experimental; ADR 0039 remains Proposed. |
| [authority/README.md](authority/README.md) | index | Directory/index navigation. |
| [authority/c0-and-root.md](authority/c0-and-root.md) | current | Current implementation contract; code/tests win over prose. |
| [authority/root-manifest-lifecycle.md](authority/root-manifest-lifecycle.md) | target | Target design; enforce-mode only, not live in v0.1. |
| [control-plane/README.md](control-plane/README.md) | index | Directory/index navigation. |
| [control-plane/final-control-plane-service.md](control-plane/final-control-plane-service.md) | target | Target design; not live in v0.1. |
| [coverage-matrix.md](coverage-matrix.md) | governance | Current coverage/gap map. |
| [history/README.md](history/README.md) | index | Directory/index navigation. |
| [history/a1-evidence.md](history/a1-evidence.md) | historical | Historical record; not current guidance. |
| [history/branch-hygiene.md](history/branch-hygiene.md) | historical | Historical record; not current guidance. |
| [history/console-ia.md](history/console-ia.md) | historical | Historical record; not current guidance. |
| [history/lightweight-enforce.md](history/lightweight-enforce.md) | historical | Historical record; not current guidance. |
| [history/production-secrets.md](history/production-secrets.md) | historical | Historical record; not current guidance. |
| [history/r0-smoke.md](history/r0-smoke.md) | historical | Historical record; not current guidance. |
| [history/retirement-without-key.md](history/retirement-without-key.md) | historical | Historical record; not current guidance. |
| [history/root-establishment.md](history/root-establishment.md) | historical | Historical record; not current guidance. |
| [history/root-lifecycle.md](history/root-lifecycle.md) | historical | Historical record; not current guidance. |
| [history/setup-experience.md](history/setup-experience.md) | historical | Historical record; not current guidance. |
| [history/signature-choice.md](history/signature-choice.md) | historical | Historical record; not current guidance. |
| [hosts/README.md](hosts/README.md) | index | Directory/index navigation. |
| [hosts/gh-aw-integration.md](hosts/gh-aw-integration.md) | target | Target design; not live in v0.1. |
| [hosts/host-adapters.md](hosts/host-adapters.md) | mixed | Current subset plus target expansion; check the page status. |
| [permits/README.md](permits/README.md) | index | Directory/index navigation. |
| [permits/ledger.md](permits/ledger.md) | current | Current implementation contract; code/tests win over prose. |
| [permits/mechanism-token.md](permits/mechanism-token.md) | current | Current implementation contract; code/tests win over prose. |
| [permits/merger-identity.md](permits/merger-identity.md) | current | Current implementation contract; code/tests win over prose. |
| [permits/permit-signing.md](permits/permit-signing.md) | current | Current implementation contract; code/tests win over prose. |
| [research/README.md](research/README.md) | index | Directory/index navigation. |
| [research/authority-philosophy.md](research/authority-philosophy.md) | target | Reviewed target philosophy; not current enforcement. |
| [research/competitor-design-adoption.md](research/competitor-design-adoption.md) | target | Reviewed competitor-adoption target design; not current. |
| [research/design-references.md](research/design-references.md) | research | Research/reference; not a live contract. |
| [research/external-design-register.md](research/external-design-register.md) | research | Research/reference; design-only, no runtime dependency. |
| [research/oss-integration-backlog.md](research/oss-integration-backlog.md) | research | Research/reference; not a live contract. |
| [research/prior-art.md](research/prior-art.md) | research | Research/reference; not a live contract. |
| [research/standards-claim-register.md](research/standards-claim-register.md) | research | Research/reference; single standards claim vocabulary; not a conformance certificate. |
| [research/design-decision-register.md](research/design-decision-register.md) | research | Research/governance; single open/recommended/deferred decision register; not a contract. |
| [research/upstream-adoption.md](research/upstream-adoption.md) | research | Research/reference; not a live contract. |
| [verification/README.md](verification/README.md) | index | Directory/index navigation. |
| [verification/evidence-collection.md](verification/evidence-collection.md) | target | Target design; enforce-mode only, not live in v0.1. |
| [verification/keyless-signing-mode.md](verification/keyless-signing-mode.md) | current | Current implementation contract; code/tests win over prose. |
| [verification/transparency-modes.md](verification/transparency-modes.md) | current | Current implementation contract; code/tests win over prose. |
| [verification/trusted-verifier.md](verification/trusted-verifier.md) | current | Current implementation contract; code/tests win over prose. |
| [verification/verification-profile.md](verification/verification-profile.md) | current | Current implementation contract; code/tests win over prose. |
| [verification/verifier-provenance.md](verification/verifier-provenance.md) | target | Target design; enforce-mode only, not emitted today. |
| [verification/conformance-vectors.md](verification/conformance-vectors.md) | target | Design fixtures and negative cases for verifier/evidence conformance; not executable tests. |
