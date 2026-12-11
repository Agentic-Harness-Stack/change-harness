# Page audit: docs/design/adoption/provisioning-and-onboarding.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target design proposal (current v0.1 is ADR 0040; final-state target ADR 0041-0044)
Audit state: design-judged
Doc reader: Kilo (batch4-target-2)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: good at the page level. L3-13 says "Design proposal. GitHub.com path
first. **Scope:** v0.1 current state is ADR 0040; the final-state target is ADR
0041-0044" and "does not change the admission trust model; it defines the
adopter-facing experience". The page explicitly says `ch onboard` state machine
is target-only (L59-63) and that the adoption-experience page carries the
detailed plan (L176-182). One labeling wrinkle: "The tool ships connectors for
mainstream agents" (L128) is present tense for a target-only capability; read in
context it is design intent, but it should be marked target.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Design proposal. GitHub.com path first. **Scope:** v0.1 current state is ADR 0040; the final-state target is ADR 0041-0044; ADR 0045 adds ... A same-user managed keychain is a local convenience, not a production boundary; final production roots use high-assurance offline/HSM custody (ADR 0006/0042/0044)." (L3-13) | status/scope | target/current | `docs/design/adoption/provisioning-and-onboarding.md:3-13`; `docs/adr/0040-v0-1-authority-decisions.md:1-7`; `docs/adr/status.json` 0041-0044 target; `docs/operations/release-channels.md:1-4`. | verified | Target labeling is correct; the page is not a live onboarding claim. |
| C02 | Current onboarding requires "an offline machine, run the root ceremony, generate three cosign key pairs, create two GitHub Apps, upload ten secrets, build and sign a seat registry, and configure a ruleset." (L18-22) | current burden | current | `docs/operations/start/consumer-root.md:28-50` (root ceremony, evidence/permit key pairs, root fingerprint); `docs/operations/start/bootstrap.md:82` (ten environment secrets); `scripts/consumer_init.py:2139` (create adjudicator and merger Apps manually); `docs/operations/start/pilot.md:3-4` (seat registry/standing grant). | verified | The burden is real: two Apps, ten secrets, a root ceremony, and a registry. "Three cosign key pairs" lumps the root pair (root ceremony) with the evidence/permit cosign pairs; the total is three. |
| C03 | North star: "**One command, up to two authorization consents, one recovery phrase.** Everything else is generated and maintained by the tool." (L31-33) | product | target | L31-36; no `ch onboard` implementation of this full flow; current command is a narrow scaffold/audit (see C05). | not-applicable | Target only. This is the product goal, not a command contract that exists. |
| C04 | "The two consents are the adjudicator App and the merger App. Keeping them separate is a trust invariant; a single App would be able to judge and merge its own change if compromised." (L34-36) | authority | target/current | `root/apps.yaml:2-40` (separate adjudicator and merger IDs and permissions); `docs/adr/0044-managed-app-key-custody-and-merge-authority.md:29-32`; `docs/design/adoption/provisioning-and-onboarding.md:46-47` (evidence producers independent). | verified | The separate-App invariant is current in config. The manifest-flow consent UX is target. |
| C05 | "`scripts/init_consumer_root.py` is the root-scaffold seed; its default lightweight path writes four `root/` files plus `profiles/change-harness.json`, while `scripts/consumer_init.py` owns consumer scaffolding. This grows into a single `ch onboard` state machine; that state machine is target-only." (L59-63) | implementation/scope | current/target | `scripts/init_consumer_root.py:49-61` (four lightweight templates + default profile); `scripts/consumer_init.py:1-20`; `src/change_harness/cli/onboard.py:1-33` (narrow interactive scaffold/audit; never creates Apps/keys, never network); `src/change_harness/cli/main.py:458-500`. | verified | Current narrow onboard exists; the full state machine is target. The page does not overclaim the current command. |
| C06 | End-to-end journey: adopter runs `ch onboard`, authorizes up to two Apps through the manifest flow, chooses root custody and saves the recovery phrase; the tool detects stack, generates root, provisions reviewer connector, creates Apps, seals ten secrets, configures ruleset/ledger, generates workflows, runs doctor/preflight/canaries. "The adopter writes no file and handles no key." (L65-87) | product/process | target | No GitHub App manifest flow exists (`scripts/consumer_init.py:2139` still tells the adopter to create Apps manually); `src/change_harness/cli/onboard.py:10-14` says it never creates Apps, reads/writes keys, or signs; current onboarding writes placeholders and asks the adopter to fill them. | not-applicable | Target only. The current command is the opposite of "writes no file and handles no key"; that is explicitly the future design. |
| C07 | Root custody modes: Managed (v0.1 convenience, not a boundary) using OS keychain/DPAPI/libsecret with a risk label; high-assurance offline/HSM/threshold; explicit risk-labeled encrypted file only with acceptance; never silently fall back. v0.1 starts 1-of-1; 2-of-3 is an upgrade. (L89-115) | custody/product | target/current context | `docs/adr/0006-local-agent-trust-boundary.md`; `docs/operations/root/root-ceremony.md:3` (solo 1-of-1 ceremony); `docs/design/authority/c0-and-root.md:89-90` (1-of-1 v0.1, 2-of-3 later); `docs/adr/0042`/`0044` target custody. | not-applicable | The custody modes and 1-of-1/2-of-3 split are target; the current root ceremony is 1-of-1 and the managed keychain UX is not implemented. |
| C08 | Reviewer connectors: B preferred (agent runtime holds its own content-signing key), C enterprise external KMS/HSM/signer, A explicit single-seat tool-held key; GitHub tokens/App auth are not content signatures; "No second key" is true only with an independent hosted/OIDC signer; an agent without one stays advisory; Kilo cannot use the no-second-key path. (L117-157) | reviewer trust | target | `docs/design/admission/reviewer-onboarding.md:3-6` (reviewer primitives, plan-based setup, fixture adapters; interactive/live canary target); `docs/operations/r1/r1-readiness.md:33` (Kilo public docs have no independent content signer; R1 blocked); no A/B/C connector classification in `src/change_harness/review/`. | not-applicable | Target only. The reviewer onboarding design supplies primitives, not the connector product described here. |
| C09 | "Connector code is loaded only from a root-signed allowlist with digest/owner/version. Any allowlist change, including a security patch, requires a fresh root signature; v0.1 batches it with trust-policy signing. Connectors outside the allowlist are rejected; a connector cannot merge, approve, or read another seat's key." (L144-148) | supply chain/authority | target | No connector allowlist or connector loader exists in `src/change_harness/review/`; `docs/design/admission/reviewer-onboarding.md:608-609` leaves a root-signed vendor adapter allowlist as an open question. | not-found | Target only and not decided. The design page says a signed allowlist is required only if the core loads adapter code; this page assumes it does. |
| C10 | Platform hard boundary: two adopter actions cannot be removed on GitHub: authenticated App authorization consent(s) (up to two) and explicit confirmation/backup of the root recovery phrase. GitHub exposes no API to create/install an App without that consent; driving a logged-in browser is not recommended. (L159-169) | platform constraint | target/design | L159-169; no manifest-flow code; `scripts/consumer_init.py:2139` confirms manual App creation; the platform claim is consistent with GitHub App behavior. | not-applicable | The constraint is a design assumption, not verified against a live App manifest flow. |
| C11 | Cross-forge provisioning: GitHub-specific files are generated by provisioning but executed by GitHub; cross-forge needs a per-platform adapter; generated configuration is not portable even though admission interfaces are provider-neutral. (L171-174) | product/architecture | target | `docs/operations/providers/gitlab-self-hosted.md:1-13` (private GitLab adapter target, no live path); `src/change_harness/hosts/gitlab.py`; `scripts/consumer_init.py` generates GitHub workflow callers. | not-applicable | Target only. GitHub provisioning exists in part; GitLab provisioning is a runbook, not an onboard adapter. |
| C12 | Milestones 1-7: stack detection; local custody/recovery phrase; App manifest flow incl. installation; environment/secret/ruleset/ledger assembly; workflow generation; reviewer connectors/seat registration; one-command `ch onboard` running doctor/preflight/canaries. (L191-201) | implementation plan | target | Current `ch onboard` covers scaffold, profile, placeholder audit, policy-bundle check, and doctor stages only (`src/change_harness/cli/onboard.py:529-846`); no stack detection/manifest/App/ruleset/connector implementation. | not-applicable | All seven milestones are target; only parts of milestone 1/2 scaffolding exist. |
| C13 | Acceptance: a fresh repository is onboarded using only `ch onboard`, up to two App consents, and recovery-phrase backup; doctor/preflight pass; two docs-only canaries auto-merge without a human; no factory App/trustee/fingerprint in the consumer tree; `root/self-hosted.json` absent; R1 remains closed until a registered content-signing reviewer, hidden oracle, and root custody are wired. (L203-214) | acceptance | target | No fresh-repository end-to-end run is recorded; current R1 is blocked (`docs/operations/r1/r1-readiness.md:19,32-33`); `ch onboard` does not create Apps or run canaries; `root/self-hosted.json` is the instance marker (`src/change_harness/cli/onboard.py:492-506`). | not-applicable | Target only. The acceptance case has not been run; R1 is correctly kept closed. |
| C14 | Relationship: adoption-experience turns the north star into the four-tier trial/deployment path, `ch onboard` state machine, App manifest flow, offline root kit, release engineering, and acceptance tests. "This document remains the product/trust rationale; it does not claim that the detailed command surface exists yet." (L176-182) | scope/document role | current | `docs/design/adoption/adoption-experience.md:19-40` (design proposal, partial implementation; Tier 0/1 not closed); `:98` (current `ch onboard` does not create Apps/network/keys). | verified | The relationship is accurate and correctly disclaims the command surface. |
| C15 | "R1 remains closed until a registered content-signing reviewer, hidden-test oracle, and root custody are wired; provisioning does not lower the admission ceiling on its own. R1 is 'one registered reviewer + hidden/verification', not a strong pairwise/independent claim." (L211-214) | authority/readiness | current/target | `docs/operations/r1/r1-readiness.md:19,32-33,38`; `policies/change-harness.policy.json` target ceiling vs `root/authority.yaml` current R0. | verified | Correct: R1 is blocked by the absent registry/keys; provisioning is explicitly not an authority path. |

## Findings

- The product thesis is strong and the page is honest about the current gap:
  the adopter must know GitHub Apps, cosign, environments, the root ceremony,
  the seat registry, and the ruleset before seeing value. The current runbooks
  substantiate the burden (two Apps, ten secrets, root ceremony, registry).
- The current `ch onboard` is real but narrow. Its docstring says it never
  creates/reads/writes keys, never signs, and never invents an App id; it copies
  templates, writes a placeholder profile, audits placeholders, checks the
  policy bundle, and runs doctor. It is not the `discover → scaffold →
  environment → apps → signing-keys → root → rules → canary → report` state
  machine described in the companion design. That state machine is target-only,
  and the page says so.
- The GitHub App manifest flow is absent. `scripts/consumer_init.py` still tells
  the adopter to create adjudicator and merger Apps manually. This is the main
  platform dependency for "one command, up to two consents".
- C06's "adopter writes no file and handles no key" is the target end state and
  is the opposite of the current command, which writes placeholder files and
  asks the adopter to fill them. Read as target, it is not a contradiction; read
  as present tense, it would be false. The page's status section saves it, but
  the journey section should stay clearly target-labelled.
- C08/C09 are product-level target claims. Reviewer onboarding currently provides
  primitives, plan-based setup, fixture adapters, and status; it does not provide
  the A/B/C connector classes, a root-signed connector allowlist, or a live
  canary. The Kilo "no second key" statement is an external-documentation claim
  (public Kilo docs expose no independent content signer), and the R1 readiness
  page treats it as a blocker.
- The root custody design fits ADR 0006/0042/0044 and correctly refuses to call
  a same-user keychain a boundary. The current root ceremony is 1-of-1; 2-of-3
  is an upgrade, not a current feature.
- The acceptance case is not run. It requires auto-merge of two docs-only
  canaries and no factory identifiers in the consumer tree; current onboarding
  stops at scaffold/doctor and R1 is closed. This is target scope, not stale
  documentation.
- Target claims correctly not implemented: full `ch onboard` state machine, App
  manifest flow, stack detection, secret/ruleset assembly, workflow generation,
  reviewer connectors/allowlist, canary automation, and the "no file/no key"
  experience.
- C01's reference to ADR 0045 is correct in spirit (local-first evidence/landing
  target), but ADR 0045 is Proposed; onboarding must not imply enforce-mode
  evidence or landing authority exists.

## Dependencies and blockers

- GitHub App manifest flow and installation consent; no implementation exists.
- Full `ch onboard` state machine (`discover → scaffold → environment → apps →
  signing-keys → root → rules → canary → report`); current command covers only
  scaffold/profile/audit/doctor.
- Root kit/custody and recovery phrase; current root ceremony is offline 1-of-1
  and the managed keychain UX is target.
- Reviewer onboarding with per-seat content-signing keys; Kilo has no independent
  content signer and R1 is blocked (`docs/operations/r1/r1-readiness.md:33`).
- Root-signed connector allowlist and adapter loading decision; currently an
  open question (`docs/design/admission/reviewer-onboarding.md:608-609`).
- Bootstrap/consumer_init, ten environment secrets, ruleset/environment setup,
  doctor/preflight, and two docs-only canaries.
- R1 authority: a registered reviewer, hidden oracle, and root custody; onboarding
  must not lower the ceiling.
- ADR 0045 local-first evidence/landing target and ADR 0041-0044 final-state
  product; neither is live.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The adoption gap is real and quantified by the current runbooks; the north star addresses the actual barrier. |
| Authority/security fit | adequate | The design keeps mechanism internal, preserves the two-App trust invariant, separates evidence producers from authority, and refuses to call a same-user keychain a boundary. The connector/allowlist authority is unsettled. |
| Advancedness | strong | A resumable, idempotent, plan/apply onboarding state machine with root-kit, manifest flow, and canary acceptance is advanced. |
| Dependency readiness | weak | Manifest flow, full state machine, root kit, connectors, canary automation, and R1 authority are all missing. |
| Operability | weak | Current onboarding is manual and stops at scaffold/doctor; the three-action experience does not exist. |
| Alternatives | adequate | The manual runbooks remain the fallback; the page rejects a browser-session zero-click path and preserves provider-neutral admission interfaces. |
| Cost/benefit | high but large | This is the product adoption surface; the work is a multi-milestone UX/platform program, not a local refactor. |

## Proposed disposition

- `recommendation`: **implement-later** (the design is the right adoption layer;
  implement it in stages, not as a claim that `ch onboard` already does this).
- `drift_type`: `valid-unimplemented` for the state machine, manifest flow,
  root kit, connectors, allowlist, and acceptance canaries.
- `repair_target`: implementation and docs; add explicit target labels to the
  connector and journey statements.
- `owner_decision`: yes for the App manifest/vendor consent boundary, root
  custody, connector allowlist, and any R1 authority change.
- Prerequisites: (a) implement the App manifest flow and installation consent;
  (b) extend `ch onboard` into the staged plan/apply state machine; (c) build
  the root kit and recovery-phrase flow with explicit custody labels; (d)
  decide the connector allowlist/loading model and provision per-seat content
  keys; (e) wire environment/secrets/ruleset/ledger and workflow generation;
  (f) run the fresh-repository acceptance with two docs-only canaries; (g) keep
  R1 closed until the registry/oracle/root custody are live.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T2-05.
- **Pages/claims**: `design/adoption/provisioning-and-onboarding` C03-C13;
  related `design/adoption/adoption-experience`,
  `design/admission/reviewer-onboarding`, `adr/0044`, `operations/r1/r1-readiness`.
- **Decision requested**: Fund the staged `ch onboard` product path (Tier 2
  shadow/Tier 3 R0) now, or keep onboarding as manual runbooks until the
  final-state service and root custody exist?
- **Options**:
  - A. Implement Tier 2 shadow first (no App/root), then Tier 3 R0 with the App
    manifest flow and root kit; keep R1+ closed.
  - B. Keep the manual runbooks as the only supported path until ADR 0043 gates
    and Managed App HSM custody are live.
  - C. Build the full three-action state machine in one pass, including
    connectors and canaries.
- **Evidence**: current `ch onboard` is scaffold/audit only; no manifest flow;
  ten secrets/2 Apps/root ceremony; reviewer connectors/allowlist target; R1
  blocked; acceptance not run.
- **Recommendation (proposed)**: A, with Tier 3 R0 as the first public onboarding
  claim and R1 explicitly blocked; defer the connector marketplace and full
  canary automation until the reviewer registry and root custody are live.
- **Decision owner**: product/ops + architecture/security; owner sign-off for
  App consent, root custody, and any R1 ceiling change.
