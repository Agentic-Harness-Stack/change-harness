# Page audit: docs/adr/0044-managed-app-key-custody-and-merge-authority.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Accepted owner direction, final-state target; v0.1 ADR 0040 remains current)
Audit state: design-judged
Doc reader: Kilo (batch4-target-2)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit. L3 says "Accepted (owner direction), **Target**,
2026-12-09"; the status index records 0044 as Accepted, implementation `none`,
scope `target` (`docs/adr/status.json:452-458`). The page does not claim the
Managed App, HSM/KMS custody, or publisher/merger path is live. One context
sentence is stale (C02 below), but the decision statements are correctly
target-labelled.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Accepted (owner direction), **Target**, 2026-12-09"; amends ADR 0007/0041/0004; related 0036/0042/0043/#672. (L3-6) | status | target | `docs/adr/0044-managed-app-key-custody-and-merge-authority.md:3-6`; `docs/adr/status.json:452-458`; `docs/operations/release-channels.md:1-4` (target 0041-0044 not live). | verified | Correctly target. No production custody or merge claim. |
| C02 | "The current `root/apps.yaml` already has adjudicator App 5871655 and merger App 5875157 installed on change-harness, LegacyPilot, and doc-harness." (L13-15) | current state | current | `root/apps.yaml:2-40` lists only `Agentic-Harness-Stack/change-harness` for both Apps. Commit `41689cb` (#751, 2026-12-10) removed LegacyPilot/doc-harness from both installation lists. | contradicted | Stale current-state context in an otherwise target ADR. The ADR's decisions do not depend on those installations, but the sentence should be corrected. |
| C03 | "The App private key is **app-global** and held in an HSM/KMS by a separate signer/publisher, never in the control plane, Remote UI, or the product repository. Installation access tokens are per installation and short-lived; there is no per-installation private key." (L22-28) | custody | target | `services/signer/README.md:1-20` (the only package allowed to hold an App private key; currently a mounted RSA PEM file); `deploy/signer/README.md:15-19` (mounted PEM is not the Managed HSM/KMS path); `docs/operations/release-channels.md:34-37,56` (HSM/KMS not implemented). | not-applicable | Target only. The HSM/KMS custody path does not exist; the current signer consumes a mounted PEM for self-hosted/private deployments. |
| C04 | "The adjudicator App has `checks:write` and no `contents:write`; the merger App has `contents:write` and no `checks:write`. They use separate App IDs and separate keys." (L29-32) | authority | target/current | `root/apps.yaml:2-19` (adjudicator 5871655: checks:write, contents:read); `:21-40` (merger 5875157: contents:write, checks:read, no check creation); `docs/adr/0041-final-state-managed-control-plane.md:23`. | verified | The split is real in config. Separate keys are asserted by policy/config, not proven by a custody system; the vendor trust review is not complete. |
| C05 | "The project-held Managed App is a deliberate vendor trust domain ... Its security review must cover HSM/KMS custody, key rotation/revocation, incident response, break-glass, audit, and per-installation isolation." (L33-36) | security | target | `docs/operations/release-channels.md:34-37` (HSM/KMS non-claim); no rotation/revocation/break-glass runbook was found; `docs/adr/0044...:81-84` says those runbooks still need the service security review. | not-applicable | Correct target and correct non-claim. The review/runbooks are not done, so public Managed App qualification is blocked. |
| C06 | "For public GitHub, the project owns a Managed App installed per consumer ... Self-hosted/private GitHub creates its own Apps; private GitLab uses a user-owned bot/token in a secret manager. No project key is installed on private deployments." (L22-39) | product/custody | target | `root/apps.yaml:14-16` (only the self-hosted repository is listed today); `docs/operations/providers/gitlab-self-hosted.md:9-13` (self-hosted bot + user-owned token, no App JWT); `docs/operations/release-channels.md:60-61` (Managed vs self-hosted signer split). | not-applicable | Target product model. No per-consumer installation or private-GitLab secret-manager integration exists. |
| C07 | "A check-run conclusion is never merge authority. The publisher may publish success only from a gate-signed permit/evidence bound to exact repo/base/head/tree; the merger verifies the permit and ledger consumption. No admin bypass without an incident record; #672 remains required." (L40-44) | authority/verification | target | `services/publisher/README.md:1-20` (verify exact bindings; no merge/approval methods); `services/merger/README.md:1-20` (consumed permit, exact bindings, no check creation); `src/change_harness/verification/publisher.py:1-36`; `docs/operations/release-channels.md:25-28` (packages exist, interfaces not live-wired). | verified | Package-level split matches the decision. Live publication/merge, ledger consumption, and #672 are absent. |
| C08 | "The control plane and Remote UI never hold App private keys, webhook secrets, root keys, reviewer keys, or private GitLab tokens. They request publication/signing from the separate signer; the browser sees none of these." (L45-48) | security boundary | target/current guard | App/root/reviewer keys: `services/control-plane/src/control_plane/signer_client/__init__.py:1-3`; `credentials.py:1-29`; `settings.py:299-316` (private-key names rejected). Webhook/API secrets: `settings.py:23-31,263-264,372-373,565-583` (GitHub HMAC secret and GitLab webhook/API tokens); `webhooks/__init__.py:35-41`; `docs/design/control-plane/final-control-plane-service.md:216-220` (App-scoped HMAC secret; GitLab token resolved by reference). | contradicted | The no-private-key/root/reviewer-key boundary is real. The "never hold webhook secrets ... or private GitLab tokens" half is false: the control plane must verify inbound webhooks and publish status, so it holds the GitHub HMAC secret and GitLab webhook/API tokens (or resolves them at runtime). The ADR must distinguish inbound verification secrets and outbound status tokens from App/root/reviewer keys. |
| C09 | "The service-authority slice moved App JWT signing and installation-token minting into `services/signer`; the control plane now receives only a short-lived installation token through `control_plane.signer_client`. The production path must not keep a private key in the control-plane package or this repository." (L60-65) | packaging/authority | target | `services/signer/src/signer/__init__.py:150-200` (loads PEM, mints App JWT/token); `services/control-plane/src/control_plane/signer_client/client.py:136-195` (requests installation token); `services/signer/pyproject.toml`; `deploy/signer/README.md`. | verified | Package boundary is real. "Production path must not keep a private key in this repository" is not true for the current self-hosted signer asset, which is explicitly a non-production path. |
| C10 | Alternatives rejected: consumer-owned App registration, one App for checks+contents, per-installation private keys (impossible), and App keys in the control plane. (L67-77) | alternatives | design | L67-77; `docs/adr/0041` and release channels keep Managed App as a reviewed vendor trust domain. | verified | Alternatives are coherent; the consumer-owned path remains a deployment option outside the Managed product target. |
| C11 | "The App-key technical contradiction and the publisher authority were the top security findings. This ADR resolves them at the design level; the HSM/KMS custody, rotation, and break-glass runbooks still need the service security review before production credentials." (L81-84) | review/process | target | `docs/adr/0043-hosted-service-contract-and-security.md` §6.3 gates; `docs/operations/release-channels.md:40-50`; no HSM/KMS/rotation/break-glass runbook found. | verified | The non-claim is accurate. Production credentials are blocked on the security review. |
| C12 | "No admin bypass without an incident record; #672 remains required." (L43-44) | live control | target precondition | `docs/operations/r1/r1-readiness.md:42`: live ruleset requires only `test`, `test-311`, `ledger-integrity`; no verdict/root check; an `always` bypass actor exists; #672 closed without applying the control. | not-applicable | Target precondition correctly not implemented. This is the hard blocker for merge authority. |

## Findings

- The target is coherent and materially implemented at the package boundary:
  the adjudicator and merger App split is in `root/apps.yaml`, the control plane has
  no App-key signer, the signer service owns token minting, and the publisher/
  merger packages enforce "verify, do not decide/merge." This is not a paper
  design.
- The HSM/KMS custody claim is explicitly target and explicitly a non-claim in
  the release channel. The current signer reads a mounted PEM, and
  `deploy/signer/README.md:15-19` says that is not the Managed App path. Public
  Managed App qualification is blocked until HSM/KMS, rotation/revocation,
  break-glass, audit, and per-installation isolation are reviewed.
- C02 is a documentation contradiction, not a decision error. The ADR says the
  current Apps are installed on change-harness, LegacyPilot, and doc-harness, but
  #751 narrowed both Apps to the self-hosted repository. The decisions do not
  rely on the removed installations, but the current-state context is stale.
- C07 is only package-level. The publisher/merger packages exist and verify the
  right object shape, but `release-channels.md:25-28` says interfaces are not
  live-wired. The merger cannot be called production behavior until a host
  publication/merge drill exists.
- C12 is the hard blocker. #672 remains required, but the live ruleset still
  requires only `test`, `test-311`, and `ledger-integrity`, with an `always`
  bypass. The final-state merge authority cannot be claimed until that control
  is applied and a C0-without-approval PR is proven blocked.
- The "no service-held keys" boundary is respected in the control plane for
  App private keys: the old in-process credential shim raises, private-key
  configuration is rejected, and the signer client only returns tokens. The
  signer service holds a PEM for self-hosted/private deployments; that is a
  stated target gap, not a hidden service-key violation.
- C08 contains a real wording conflict. The ADR says the control plane and
  Remote UI never hold "webhook secrets ... or private GitLab tokens", but the
  control-plane settings and webhook routes require the GitHub HMAC secret and
  the GitLab webhook/API tokens to verify inbound events and publish status
  (`settings.py:23-31,263-264,372-373,565-583`; `webhooks/__init__.py:35-41`).
  The final-service design also says GitHub uses one App-scoped HMAC secret and
  GitLab tokens are resolved from the secret manager by reference
  (`final-control-plane-service.md:216-220`). The correct target boundary is:
  no App private key, root key, reviewer key, or long-lived outbound token in
  the service; inbound webhook verification secrets and short-lived status
  credentials are held in a constrained secret path and never exposed to the
  Remote UI or signer. This is a doc/design amendment, not an implementation
  defect in the App-key split.
- Target claims correctly not implemented: HSM/KMS custody, per-consumer
  Managed App installation, live publisher/merger wiring, rotation/revocation/
  break-glass runbooks, private GitLab token integration, and #672.
- No design/implementation contradiction in the split itself. The only direct
  contradiction is the stale C02 installation context.

## Dependencies and blockers

- ADR 0041 final-state service, ADR 0042 rollout, and ADR 0043 G1-G11 security
  review; production credentials/traffic require those gates.
- #672 and the live ruleset: verdict/root-approval required check and bypass
  removal.
- HSM/KMS-backed signer; key rotation, revocation, incident response,
  break-glass, audit, and per-installation isolation.
- Managed App registration/qualification; current Apps are repository-scoped,
  not per-consumer Managed Apps.
- Live publisher/merger wiring and a host publication/merge drill; package
  presence is not production behavior.
- Private GitLab bot/token and secret-manager integration; no project key may be
  installed there.
- One-product image/release: a single image may contain the CLI and server, but
  neither process may hold the App key. The release freeze remains.
- Doc repair for the C02 installation list and the "moved" wording around the
  self-hosted signer.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | A project-held `contents:write` key is a real vendor trust domain; the app-global/per-installation-token correction and the adjudicator and merger split are necessary. |
| Authority/security fit | adequate | The split, publisher verification, and no-service-key boundary fit. HSM/KMS custody, rotation/revocation, break-glass, and #672 are unresolved. |
| Advancedness | strong | Separate identities, permit-bound publication, and a signer boundary that rejects in-process App keys are advanced and testable. |
| Dependency readiness | weak | HSM/KMS, live wiring, Managed App qualification, security review, and #672 are all missing. |
| Operability | weak | Only self-hosted package/service previews exist; no production custody or merge drill. |
| Alternatives | adequate | Consumer-owned Apps, one App, per-installation keys, and control-plane keys are rejected with sound reasons; consumer-owned App registration remains a private-deployment option. |
| Cost/benefit | high but large | This is the commercial trust boundary; the remaining security review and HSM/KMS work is multi-phase and owner-funded. |

## Proposed disposition

- `recommendation`: **implement-later** (the accepted target is valid; custody
  and live wiring are gated, not redesigned).
- `drift_type`: `valid-unimplemented` for HSM/KMS, per-consumer installation,
  live publisher/merger, runbooks, and #672; a target wording conflict for C08
  (webhook/API secrets) and a doc contradiction for C02.
- `repair_target`: implementation, process, and doc corrections (C02 and C08).
- `owner_decision`: yes for HSM/KMS custody, vendor trust review, #672/ruleset,
  and production credentials.
- Prerequisites: (a) complete the ADR 0043 security review G1-G11; (b) apply
  #672 and remove/scope the `always` bypass; (c) implement HSM/KMS custody and
  rotation/revocation/break-glass; (d) qualify a per-consumer Managed App;
  (e) run a live publisher/merger publication and merge drill; (f) correct the
  App installation context and the C08 webhook/token boundary; (g) keep private
  deployments on their own identities.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T2-03.
- **Pages/claims**: `adr/0044` C02-C08, C11-C12; related `adr/0041`, `0043`,
  `operations/release-channels`, `operations/r1/r1-readiness`.
- **Decision requested**: Approve the Managed App vendor trust domain and its
  staged custody path, or keep the project-held Managed App advisory until
  HSM/KMS and #672 are live?
- **Options**:
  - A. Keep the target; sequence security review -> HSM/KMS -> #672 -> Managed
    App qualification -> live publisher/merger drill.
  - B. Narrow the first implementation to self-hosted/private identities and
    defer the project-held Managed App until after PPTForge R3.
  - C. Reject the vendor trust domain and require consumer-owned Apps for all
    public GitHub deployments.
- **Evidence**: verified App split, signer boundary, publisher/merger packages;
  HSM/KMS non-claim; mounted-PEM signer; no live wiring; #672 missing; stale
  installation context; C08 webhook/API-secret wording conflict.
- **Recommendation (proposed)**: A, with an explicit "no public Managed App
  production claim" until HSM/KMS, rotation/revocation/break-glass, the security
  review, and #672 are evidenced. Correct C02 at the same time.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  vendor trust and key custody.
