# Page audit: docs/design/hosts/host-adapters.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (v0.1 experimental skeleton, live ruleset observation, target final-state service/Remote UI)
Audit state: claims-extracted
Doc reader: batch3-doc-1 (Doc Reader)
Code verifier: pending

## Scope notes

- The status line says v0.1 experimental skeleton; the target service/Remote UI is a separate package/runtime in the same product repository (ADR 0041/0043) and is not live.
- The page separates current skeleton facts from target defaults; the security-defaults note explicitly says it is "final-state target defaults, not current reference-repo enforcement."
- Claim IDs are page-local (`H` prefix). No code agreement was assessed.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| H1 | "Status: v0.1 experimental skeleton; the target service/Remote UI is a separate package/runtime in the same product repository (ADR 0041/0043), not live." (L3) | status/architecture | current | candidate: `services/control-plane/`; ADR 0041/0043 | pending | Verify the service is optional and not a gate dependency. |
| H2 | "the FastAPI skeleton in `services/control-plane` is an experimental, optional service and not a gate dependency. The pure adapters now live in `src/change_harness/hosts/`; the service keeps webhook dispatch and settings and retains `control_plane.hosts.*` as a compatibility shim." (L7-10) | path/architecture | current | candidate: `services/control-plane/`; `src/change_harness/hosts/`; `control_plane.hosts.*` | pending | Four specific path/ownership claims. |
| H3 | "webhook dispatch / settings / status payloads / auth+tenant+credentials / single-tenant SQLite + Remote UI preview" (L21) | path/architecture | current | candidate: `services/control-plane/webhooks/__init__.py`, `settings.py`, `clients.py` | pending | Service contents listed in the boundary text block (L15-26). |
| H4 | "The core never imports a forge SDK. Host adapters normalize a webhook into `change_harness.host_contract.HostEvent` and turn a `Decision` into a host-specific status payload. The control plane does not merge code." (L28-30) | behavior/authority | current | candidate: `src/change_harness/hosts/`; `change_harness.host_contract.HostEvent` | pending | Check no forge-SDK import in core and no merge call in control plane. |
| H5 | "\| GitHub \| `pull_request`, `merge_group` \| check-run `change-harness/verdict` \| merger App direct squash merge; auto-merge/merge queue target \|" (L36) | behavior/permissions | mixed (merge execution target) | candidate: `hosts/github.py`; `gate/github/check_run.mjs`; merger App | pending | Check-run name and merge path. |
| H6 | "\| GitLab \| merge request webhook \| commit status only \| MR approval/merge train target \|" (L37) | behavior/permissions | target | candidate: `hosts/gitlab.py` | pending | GitLab execution is target only. |
| H7 | "\| Gerrit \| `patchset-created` hook \| `Verified` label/comment shape \| self-hosted submit target \|" (L38) | behavior/permissions | target | candidate: `hosts/gerrit.py` | pending | Gerrit submit is target only. |
| H8 | "GitHub/GitLab webhook secrets are verified with constant-time comparisons. Adapters build request bodies but do not perform network writes yet." (L40-41) | behavior/security | current | candidate: `hosts/github.py`; `hosts/gitlab.py`; webhook verification | pending | Verify constant-time comparison and no writes. |
| H9 | "1. A protected base workflow checks out the base SHA and the head SHA. 2. Base tests/configuration overlay the head workspace. 3. The trusted test command runs against head code without secrets. 4. The trusted workflow publishes evidence" (L48-52) | order/behavior | current | candidate: `templates/hosts/github/base-ref.yml`; base-ref workflow | pending | Four-step base-ref order; default path is host CI. |
| H10 | "The **target** control plane never creates a green verdict from an injected decision; the current experimental `ControlPlaneService` still trusts the injected gate and is not allowed to publish production verdicts (ADR 0042/0043/0044)." (L53-56) | authority/behavior | mixed (target + current caveat) | candidate: `services/control-plane/`; `ControlPlaneService` | pending | Verify current service cannot publish production verdicts. |
| H11 | "`templates/hosts/github/base-ref.yml` has an active harness copy; the PPTForge caller remains a template. Copyable templates are not the active workflow until copied and pinned to an audited SHA." (L58-60) | path/status | current | candidate: `templates/hosts/github/base-ref.yml`; PPTForge caller | pending | Check which copy is active and pinning. |
| H12 | "The final-state Remote UI (separate hosted service, ADR 0041/0043) handles OAuth, repository selection, evidence/audit, and **drafts** reviewer/grant requests. The root signs grants; the UI cannot approve or merge." (L64-66) | authority/permissions | target | candidate: Remote UI service; reviewer/grant request drafts | pending | UI must never receive App/root/reviewer private keys or GitLab tokens (L67-68). |
| H13 | "The local helper (`ch`/local UI) generates or uses an external/offline root signer, signs root documents, and uploads public documents. A same-user OS keychain is a convenience seal, not a boundary against a local agent (ADR 0006/0042)." (L70-73) | behavior/security | current | candidate: `ch` local UI; OS keychain integration; root signer | pending | Keychain must not be treated as an agent boundary. |
| H14 | "The live `main protection` ruleset requires only `test`, `test-311`, and `ledger-integrity`, with an `always` bypass and no `change-harness/verdict` check (#672 was closed without applying the control)." (L79-81) | live config | current (as stated 2026-12-10) | candidate: GitHub ruleset `main protection`; issue #672 | pending | Verify live ruleset still matches; the note says these are target defaults, not current enforcement. |
| H15 | "Required checks: `quality (3.11/3.12/3.13)`, `base-ref`, and `change-harness/verdict`; `render-preview` stays advisory." (L83-84) | config | target | candidate: ruleset plan; required-check names | pending | Target only per note L78-79. |
| H16 | "Merge: host-native auto-merge, never manual for R3." (L86) | behavior/policy | target | candidate: merger App; auto-merge configuration | pending | R3 behavior is target, not current. |
| H17 | "Hidden suites are optional and only enabled when the owner commits to maintaining them; base-ref tests are the default." (L87) | policy | target | candidate: verification profile; hidden test configuration | pending | Confirm default is base-ref, not hidden. |
| H18 | "App outage: verdict is blocking; root-signed waiver or admin bypass is an incident with an expiry and audit record." (L88-89) | policy | target | candidate: waiver path; incident/audit record | pending | Operational policy; verify no standing bypass. |

## Findings

- H5-H7 are host-mapping rows; only the GitHub verdict surface and merger path are described as current-ish, while GitLab/Gerrit merge execution is explicitly target.
- H10 records a current limitation of the experimental `ControlPlaneService` (trusts the injected gate); the page itself says it is not allowed to publish production verdicts.
- H14 is a live-state claim in a page titled with experimental status; a verifier should compare it to the actual ruleset rather than to the target defaults in H15-H18.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: H6, H7, H12, H15-H18.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to check `src/change_harness/hosts/`, `services/control-plane/`, base-ref templates, the live ruleset, and the Remote UI boundaries against H1-H18.
