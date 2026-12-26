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
| [design-contract.md](design-contract.md) | governance | Canonical product/architecture/module synthesis; cross-layer decisions and invariants; not a live enforcement claim. |
| [admission/README.md](admission/README.md) | index | Directory/index navigation. |
| [admission/author-principal-mapping.md](admission/author-principal-mapping.md) | current | Current implementation contract; code/tests win over prose. |
| [admission/c0-standing-grants.md](admission/c0-standing-grants.md) | target | Target design; not live in v0.1. |
| [admission/landing-authority.md](admission/landing-authority.md) | target | Target design; reviewed, not live in v0.1. |
| [admission/r1-live-admission.md](admission/r1-live-admission.md) | target | Target design; not live in v0.1. |
| [admission/protected-branch-scope.md](admission/protected-branch-scope.md) | current | One editable protected branch in the primary Prepare flow; scaffold/config/caller/ruleset share it; multi-branch is a documented future extension. |
| [admission/reviewer-onboarding.md](admission/reviewer-onboarding.md) | target | Target design; not live in v0.1. |
| [admission/role-contract.md](admission/role-contract.md) | mixed | Current subset plus target expansion; check the page status. |
| [admission/seat-registry.md](admission/seat-registry.md) | target | Target design; root-signed seat/identity registry; not live in v0.1. |
| [adoption/README.md](adoption/README.md) | index | Directory/index navigation. |
| [adoption/adoption-experience.md](adoption/adoption-experience.md) | target | Target design; not live in v0.1. |
| [adoption/first-value.md](adoption/first-value.md) | target | Tier 0–2 first-value flow, metrics, and upgrade boundaries; not live. |
| [adoption/local-ui.md](adoption/local-ui.md) | current | Current implementation contract; code/tests win over prose. |
| [adoption/new-project-bootstrap.md](adoption/new-project-bootstrap.md) | current | Current implementation contract; code/tests win over prose. |
| [adoption/provisioning-and-onboarding.md](adoption/provisioning-and-onboarding.md) | target | Target design; not live in v0.1. |
| [adoption/live-enablement-decision.md](adoption/live-enablement-decision.md) | research | Decision brief for live scope/root/external proof; not an authorization. |
| [architecture/README.md](architecture/README.md) | index | Directory/index navigation. |
| [architecture/directory-structure.md](architecture/directory-structure.md) | historical | Historical record; not current guidance. |
| [architecture/factory-product-consumer.md](architecture/factory-product-consumer.md) | mixed | Current subset plus target expansion; check the page status. |
| [architecture/repository-layout.md](architecture/repository-layout.md) | current | Current implementation contract; code/tests win over prose. |
| [architecture/runtime-contract.md](architecture/runtime-contract.md) | current | Current implementation contract; code/tests win over prose. |
| [architecture/source-layout.md](architecture/source-layout.md) | transitional | Slice 0 landed; domain moves are owner-authorized/experimental; ADR 0039 remains Proposed. |
| [authority/README.md](authority/README.md) | index | Directory/index navigation. |
| [authority/c0-and-root.md](authority/c0-and-root.md) | current | Current implementation contract; code/tests win over prose. |
| [authority/c0-definition.md](authority/c0-definition.md) | target | Canonical C0 authority model; normative target, with current implementation mapping and migration order. |
| [authority/c0-critical-manifest.md](authority/c0-critical-manifest.md) | target | P2 target: root-signed C0-C manifest, lock split, verification order and acceptance. |
| [authority/root-manifest-lifecycle.md](authority/root-manifest-lifecycle.md) | target | Target design; enforce-mode only, not live in v0.1. |
| [authority/root-continuity.md](authority/root-continuity.md) | target | Accepted design for root loss/rotation/re-adoption; no silent re-root, external establishment, consumer fail-closed re-adoption. |
| [operations/root/new-deployment-root.md](../operations/root/new-deployment-root.md) | target | Selected path B: old 1-of-1 root retired; new 2-of-3 deployment root runbook; not executed. |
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
| [hosts/identity-provisioner.md](hosts/identity-provisioner.md) | current | GitHub App Manifest adapter implemented offline; GitLab contract-only; Gerrit unsupported; backend/domain only. |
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
| [research/design-assurance-plan.md](research/design-assurance-plan.md) | research | Research/governance; external review/formal/conformance/benchmark plan; not a certification. |
| [research/external-review-packet.md](research/external-review-packet.md) | research | Reviewer brief, evidence index, conformance/benchmark protocol; not a review result. |
| [research/upstream-adoption.md](research/upstream-adoption.md) | research | Research/reference; not a live contract. |
| [verification/README.md](verification/README.md) | index | Directory/index navigation. |
| [verification/evidence-collection.md](verification/evidence-collection.md) | target | Target design; enforce-mode only, not live in v0.1. |
| [verification/public-profile.md](verification/public-profile.md) | target | Draft public wire profile; no published schema/vector yet. |
| [verification/phase0-implementation-spec.md](verification/phase0-implementation-spec.md) | target | R1 Phase 0 code-gate spec; not an implementation or live claim. |
| [verification/formal/README.md](verification/formal/README.md) | target | Formal-model index; not a proof certificate. |
| [verification/schemas/README.md](verification/schemas/README.md) | target | Draft schema index; not published C0 schema. |
| [verification/fixtures/public-profile-bundles/README.md](verification/fixtures/public-profile-bundles/README.md) | target | Decision/Landing receipt and bundle examples for public schemas. |
| [verification/fixtures/public-profile-negative/README.md](verification/fixtures/public-profile-negative/README.md) | target | Invalid public-schema fixtures; tests require rejection. |
| [verification/formal/landing-model.md](verification/formal/landing-model.md) | target | Executable bounded landing/permit/ledger model; invariants and limits. |
| [verification/fixtures/README.md](verification/fixtures/README.md) | target | Design-level fixture index; not production code. |
| [verification/fixtures/public-profile/README.md](verification/fixtures/public-profile/README.md) | target | Executable R2 design corpus; not a published schema. |
| [verification/keyless-signing-mode.md](verification/keyless-signing-mode.md) | current | Current implementation contract; code/tests win over prose. |
| [verification/transparency-modes.md](verification/transparency-modes.md) | current | Current implementation contract; code/tests win over prose. |
| [verification/trusted-verifier.md](verification/trusted-verifier.md) | current | Current implementation contract; code/tests win over prose. |
| [verification/verification-profile.md](verification/verification-profile.md) | current | Current implementation contract; code/tests win over prose. |
| [verification/verifier-provenance.md](verification/verifier-provenance.md) | target | Target design; enforce-mode only, not emitted today. |
| [ui/README.md](ui/README.md) | index | UI design index and charter; local current, Remote experimental. |
| [ui/page-inventory.md](ui/page-inventory.md) | mixed | Page inventory for current local console and experimental Remote UI. |
| [ui/local-console.md](ui/local-console.md) | current | Local console design spec; code/tests win over prose. |
| [ui/content-local.md](ui/content-local.md) | current | Local console copy/state matrix. |
| [ui/remote-ui.md](ui/remote-ui.md) | target | Experimental Remote UI UX spec; visual unverified. |
| [ui/content-remote.md](ui/content-remote.md) | target | Remote UI copy/state matrix; visual unverified. |
| [ui/design-system.md](ui/design-system.md) | target | Shared token/component target; not yet implemented. |
| [ui/accessibility.md](ui/accessibility.md) | target | WCAG 2.2 AA target and current gaps. |
| [ui/testing.md](ui/testing.md) | target | Playwright/axe/visual/usability plan; not yet in CI. |
| [ui/content.md](ui/content.md) | target | Shared content/vocabulary contract. |
| [verification/conformance-vectors.md](verification/conformance-vectors.md) | target | Design fixtures and negative cases for verifier/evidence conformance; not executable tests. |
| [ui/README.md](ui/README.md) | index | UI design index; links current baseline, Remote UI status, and target UI v2. |
| [ui/product-system-v2/README.md](ui/product-system-v2/README.md) | target | UI v2 product thesis and design index; not live. |
| [ui/product-system-v2/product-brief.md](ui/product-system-v2/product-brief.md) | target | Personas, jobs, top tasks, glossary, copy rules. |
| [ui/product-system-v2/information-architecture.md](ui/product-system-v2/information-architecture.md) | target | Dual-mode shell, capabilities, page inventory, state model. |
| [ui/product-system-v2/page-specs.md](ui/product-system-v2/page-specs.md) | target | Detailed desktop page layout/content/state specs. |
| [ui/product-system-v2/product-design-system.md](ui/product-system-v2/product-design-system.md) | target | Tokens, typography, components, state semantics. |
| [ui/product-system-v2/flows.md](ui/product-system-v2/flows.md) | target | Local/remote prototype flows and error branches. |
| [ui/product-system-v2/validation.md](ui/product-system-v2/validation.md) | target | Task walkthrough, heuristics, acceptance. |
| [ui/product-system-v2/prototype/README.md](ui/product-system-v2/prototype/README.md) | target | Static clickable desktop prototype; data mock, not production. |
| [ui/product-system-v2/prototype/screenshots/README.md](ui/product-system-v2/prototype/screenshots/README.md) | target | Desktop 1440×1024 captures of the UI v2 prototype. |
| [ui/product-system-v2/penpot.md](ui/product-system-v2/penpot.md) | target | Penpot file/frame/component/handoff plan; Cloud access blocked. |
| [ui/product-system-v2/productization-audit.md](ui/product-system-v2/productization-audit.md) | target | 2026-12-25 productization audit, UI freeze policy, slices and remaining validation gaps. |
| [ui/product-system-v2/component-state-spec.md](ui/product-system-v2/component-state-spec.md) | target | Verifiable shipped component/state contract and automation mapping. |

