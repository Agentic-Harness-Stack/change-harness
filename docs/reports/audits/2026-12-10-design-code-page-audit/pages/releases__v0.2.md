# Page audit: docs/releases/v0.2.md

Base: `74b3f6244283726798a613248e4259de9bccce66` (current main)
Lifecycle: planned/target release scope (code-complete under release freeze; not released)
Audit state: code-verified + live release-state recheck
Doc reader: page-first audit (this pass)
Code verifier: page-first audit (same pass; read-only)

Labeling: **correct for the release itself**. The page says "Status: planned,
not released" (L3) and "code-complete under the existing release freeze, not as
a public v0.2 release" (L9-10). No `v0.2.0` tag exists; `pyproject.toml` is
`0.2.0` but the release freeze remains (`docs/operations/release-channels.md:7-15`).
The capability bullets are release requirements (target), not current live
claims; the page labels the freeze and non-claims.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: planned, not released. This page defines the first usable release scope. It is not an R3 claim and not production multi-tenant guidance." (L3-4) | status | target | Page L3-4; no `v0.2.0` tag (`git tag` has only v0.1.*); release channels freeze (`docs/operations/release-channels.md:7-15`). | verified | Correct target/planned label. |
| C02 | Code-complete under release freeze (2026-12-11): G5-G10 are local work; G1-G4 (ruleset/root/HSM/custody) remain external blockers; G11 needs security sign-off; G12 and a real PPTForge R3 change remain the freeze condition; single-tenant/SQLite is current scope; no tag/Release/PyPI/traffic/freeze lift. (L7-15) | status/scope | current | Page L7-15; release channels freeze and non-claims; program status (single-tenant SQLite, target preview); no v0.2 tag. | verified | The "code-complete" label is the page's own scope statement; it does not claim release readiness. |
| C03 | Goal: one repository install; real admission at R0/R1/R2 with reviewer attestations, root-signed policy/registry/grant, required checks, evidence, publisher/merger separation, local console; single-tenant control-plane/Remote UI experimental and not a gate. (L17-23) | goal | target | Page L17-23; release channels scope/non-claims; no live R0/R1/R2 canary evidence. | not-applicable | Target release goal; not current live. |
| C04 | Version target: R0/R1/R2 live for one repository; C0 blocked by root approval; R3 out of scope; no multi-tenant/HA/HSM claim. (L25-30) | scope | target | Page L25-30; `root/authority.yaml` is R0-only preview (current), target R3; release channels says v0.2 is R0/R1/R2 and no R3 claim. | not-applicable | Target release scope, not current live. |
| C06 | Root/policy: one consumer-owned root and offline key; root-signed seat registry/review policy/standing grant; revocation/freeze executable; root key never in control plane/UI/repository. (L41-46) | capability | target | Requirements; root lifecycle is target/Proposed (ADR 0046); no active root. | not-applicable | Target requirement. |
| C08 | Evidence/permit/ledger: base-ref verification and verification profile required; signed evidence/permit, exact binding, expiry/revocation; signed ledger events or documented unsigned fields blocked from claims; no merge before a valid permit is consumed. (L55-61) | capability | target | Requirements; current implementation has evidence/permit/ledger paths, but release gates remain external. | not-applicable | Target requirement. |
| C09 | Publisher/merger: adjudicator `checks:write` no contents write; merger contents write no check creation; publisher verifies signed gate artifact; merger verifies consumed permit; control-plane/UI success never merge authority. (L63-69) | capability | target | Page requirement; publication-wire page and tests implement the separation/fail-closed shape, but no live host drill exists. | not-applicable | Target requirement; local wire is experimental, not live. |
| C10 | Experimental Remote UI/control plane: local console is the v0.2 interface; single-tenant image/Helm/Remote UI is experimental and not a gate; no live OAuth/domain/TLS required; service holds no root/reviewer/model/App private key and cannot authorize merge. (L71-79) | scope | current | Page L71-79; release channels non-claims; control-plane docs label the service experimental. | verified | Scope/current boundary matches the release channels. |
| C11 | Install/upgrade/rollback: native and Python paths documented/smoke-tested; single-tenant install/upgrade/rollback rehearsed; checksums/SBOM/provenance recorded; artifacts signed before publication. (L81-86) | capability | target | Requirements; artifact freeze exists (non-publishing); no release tag. | not-applicable | Target requirement. |
| C12 | Onboarding/demo: fresh repository from install to first protected PR with documented commands; `ch demo` or equivalent without secrets; user can see why a decision failed without design docs. (L88-93) | capability | target | `ch demo` exists (`src/change_harness/demo.py`), but the end-to-end target is not release-verified. | not-applicable | Target requirement; demo alone is not the full gate. |
| C13 | Artifact freeze description: manual, non-publishing freeze builds/collects Python/native/image/Helm/SBOM from one commit, writes SHA-256 manifests, reports missing/blocked; does not tag/publish; green freeze is prerequisite evidence, not authorization. (L95-101) | behavior | current | `docs/operations/release-artifact-freeze.md:3-11`; `tools/artifact_freeze.py`; `artifact-freeze.yml`. | verified | — |
| C14 | Required release gates 1-11: frozen commit/artifact freeze; non-verdict CI green + C0 counterexample; R0/R1/R2 positive canaries; C0 negative; quorum negatives; publisher/merger failure/outage; local console live state; experimental control-plane label; install/upgrade/rollback; signed artifacts/checksums/SBOM/release notes; no unsupported R3/multi-tenant/HA/HSM/GitLab UI/Gerrit/hosted Remote UI claims. (L103-117) | gate list | target | Requirements; the local acceptance page covers only the offline subset and marks live checks blocked (`v0.2-release-acceptance.md:59`). | not-applicable | Target release gates; not yet evidenced. |
| C15 | "Local preflight ... `tests/run_release_matrix.py` and the local acceptance runbook. The previous `tools/v02_release_acceptance.py` reference is not present at this HEAD; the runbook records the replacement commands and external blockers." (L119-124) | path/status | current | **Contradicted.** `tools/v02_release_acceptance.py` is tracked at HEAD, documented and used by `docs/operations/v0.2-release-acceptance.md:11,21-35`, tested by `tests/integration/release/test_v02_release_acceptance.py`, and runs successfully. `tests/run_release_matrix.py` also exists. | contradicted | The tool is present; the sentence is false and self-refuting (it references the tool while saying the reference is absent). |
| C16 | Out of scope: R3 live/PPTForge R3, multi-tenant/HA, managed App HSM/KMS, GitLab UI/Gerrit live, hosted Remote UI/OAuth, public SaaS/billing/quotas/dashboards, WorkBuddy as supported adapter. (L126-134) | scope | target | Page L126-134; release channels non-claims match. | verified | Correct non-claim boundary. |
| C17 | `v0.1.0.dev0` remains an experimental historical exception and is not evidence for this scope. (L136-137) | history | current | `docs/operations/release-channels.md:17-19,31`; release exists as a prerelease; PyPI 404. | verified | — |

## Findings

- `C15` is the material contradiction. The page says the previous
  `tools/v02_release_acceptance.py` reference is not present at HEAD. The tool
  **is** present, tracked, documented in the acceptance runbook, exercised by
  its 14-test contract suite, and runs successfully (`--json` exit 0). The
  sentence likely means the tool was missing at an earlier commit (fa3d34b's
  message claimed "absent at HEAD"), but it is false at `74b3f62`; the tool was
  restored/present in the v0.2.0 preparation. `tests/run_release_matrix.py`
  is additionally present and is the release-suite runner; both can be correct
  entry points for different checks.
- The status labels are correct: v0.2 is planned/not released, code-complete
  under freeze, no tag/PyPI/Release. The capability and gate bullets are target
  requirements, not current live claims.
- The artifact-freeze and experimental control-plane statements match their
  pages and the release channels.
- No other contradiction was found. The out-of-scope/non-claim boundary matches
  the release channels.

## Proposed disposition

- `drift_type`: `sync-drift` for C15 only.
- `design_disposition`: `update-doc` — replace L121-123 with the current truth:
  `tests/run_release_matrix.py` runs the four release suites, and
  `tools/v02_release_acceptance.py` (present) runs the local acceptance matrix;
  the runbook is the operating guide. Do not claim the tool is absent.
- `repair_target`: doc.
- `owner_decision`: no.
- Next action: correct the cross-reference; keep the v0.2 status and release
  gates unchanged until the external evidence exists.
