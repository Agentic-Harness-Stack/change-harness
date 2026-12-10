# Provisioning and Onboarding: the zero-Git-knowledge user experience

## Status

Design proposal. GitHub.com path first. **Scope:** v0.1 current state is ADR 0040;
the final-state target is ADR 0041-0044; ADR 0045 adds a reviewed local-first evidence/landing target. A same-user managed keychain is a local
convenience, not a production boundary; final production roots use high-assurance
offline/HSM custody (ADR 0006/0042/0044). This document complements
[ADR 0005](../../adr/0005-human-minimal-operating-policy.md) (human-minimal
operating policy) and [ADR 0007](../../adr/0007-root-is-per-deployment.md) (root
per deployment). It does not change the admission trust model; it defines the
adopter-facing experience and the layer that produces the configuration the
trust model assumes.

## Problem

Current onboarding exposes internal mechanisms directly. Before a repository
can be admitted, the adopter is expected to supply an offline machine, run the
root ceremony, generate three cosign key pairs, create two GitHub Apps, upload
ten secrets, build and sign a seat registry, and configure a ruleset. That
requires understanding asymmetric keys, cosign, GitHub Apps, environments, and
the risk taxonomy before the system does anything useful.

This contradicts the goal: a project hosted on GitHub should be admitted
without its operator learning any GitHub-specific mechanics. The existing
runbooks describe how the system works internally; they do not describe how a
new adopter gets there without specialist knowledge.

## North star

**One command, up to two authorization consents, one recovery phrase.** Everything
else is generated and maintained by the tool.

The two consents are the adjudicator App and the merger App. Keeping them
separate is a trust invariant; a single App would be able to judge and merge its
own change if compromised.

## Design principles

1. Mechanism is internal; only trust decisions are exposed. The adopter never
   needs the words cosign, PEM, App, environment, or quorum.
2. Convention over configuration. Any question with a sound default is not a
   question; advanced users can override defaults later.
3. The adopter owns the root. The tool never inherits a factory root or factory
   App identity (ADR 0007).
4. Evidence producers stay independent from the admission authority. The layer
   that signs a permit never produces the evidence it adjudicates.
5. Platform-forced steps are stated honestly. The tool never promises a click
   the platform does not allow.

## Layered model

| Layer | Trigger | Responsibility |
|---|---|---|
| Provisioning | one-time onboarding | detect stack; generate and assemble the full GitHub configuration |
| Admission | every pull request | verify independent evidence, issue landing-object permit (exact candidate tree), enforce authority, write ledger |
| Orchestration | runtime, R1+ | route reviewer/fixer agents, retry and circuit-break; today carried by `workflow_run`, later standalone behind `ForgePort` and `MergeQueuePort` |

Provisioning is the missing layer. `scripts/init_consumer_root.py` is the
root-scaffold seed; its default lightweight path writes four `root/` files plus
`profiles/change-harness.json`, while `scripts/consumer_init.py` owns consumer
scaffolding. This grows into a single `ch onboard` state machine; that state
machine is target-only.

## End-to-end user journey

Actions the adopter actually performs:

1. Run `ch onboard` against the target repository.
2. Authorize the adjudicator and merger Apps through the manifest flow (up to
   two authenticated consents; one per App).
3. Choose a root custody mode and save the root recovery phrase.

Actions the tool performs without further input:

- detect language, package manager, and test command;
- generate the root in a separate OS principal/VM/TPM or external signer;
- ask the selected reviewer connector to expose or internally hold its own
  content-signing key; never copy another seat's private key;
- create the adjudicator and merger Apps through the manifest flow and record
  their identifiers;
- create the `admission` environment, seal the ten secrets, and confirm names;
- configure ruleset, branch protection, the ledger branch, and linear history;
- generate every workflow, including dependabot and CODEOWNERS;
- run `doctor` and `pilot_preflight`, then execute the docs-only canaries.

The adopter writes no file and handles no key.

## Root custody modes

The local agent and operator may share the same OS account. A path, DPAPI, or
an encrypted file readable by that account is **not** a security boundary
(ADR 0006). Custody therefore has an explicit choice; it never silently falls
back to a less safe mode.

- **Managed (v0.1 convenience, not a boundary):** the tool may offer the OS
  keychain — macOS Keychain, Windows DPAPI, or Linux libsecret — with a clear
  risk label. Final-state production roots use high-assurance offline/HSM or an
  external signer (ADR 0042/0044); ADR 0010 managed root custody is withdrawn.
- A same-user OS keychain is a convenience seal, not a boundary against a local
  agent. If a separate non-Administrator principal/VM/external signer is not
  available, the tool must show an explicit choice:
  - use the same-user keychain with a clear risk label; or
  - switch to high-assurance offline/HSM custody; or
  - defer onboarding.
  It must never silently treat the same-user keychain as safe.
- **High-assurance:** offline machine, HSM, or threshold custody (2-of-3).
  The manual ceremony remains.
- **Explicit risk-labeled encrypted file:** allowed only when the user
  explicitly accepts that a same-user local agent may reach the root material.
  It is not the default and must not be described as a boundary.

v0.1 starts 1-of-1; 2-of-3 is an upgrade. Root appears only for onboarding,
registry/trust-policy signing, revocation/freeze, and C0-critical work. It is
not used in the per-PR evidence, review, permit, or merge path.

## Reviewer agent connectors

The user-facing integration flow is specified in
[reviewer onboarding](../admission/reviewer-onboarding.md): seat plan, public-key
handoff, adapter contract, fixture test, root signature, and live canary. The
connector rules below remain the trust boundary; the onboarding design only
makes them usable.

A reviewer must have a verifiable identity (public key) and the ability to
produce attestations. The adopter should not assemble these by hand.

- The tool ships connectors for mainstream agents. A connector declares whether
  it can expose an independent content-signing capability:
  - **B (preferred default):** the agent runtime holds its own content-signing
    key and the connector asks it to sign the attestation;
  - **C (enterprise fallback):** an external KMS/HSM/signer produces the
    signature;
  - **A (explicit, single seat only):** the tool holds a sealed key for one
    seat. This makes the tool a reviewer signer, so it is not a default and
    requires explicit user awareness.
- GitHub tokens and GitHub App authentication keys are not content signatures.
  "No second key" is true only if the connector exposes an independent hosted
  or OIDC-fed content signer. This is a fact about the agent interface, not an
  inference; until verified, the connector cannot enter quorum.
- An agent that cannot hold or invoke a content signer stays advisory and is
  never admitted into quorum; the tool reports this as a capability, not a
  user preference.
- Connector code is loaded only from a root-signed allowlist with
  digest/owner/version. Any allowlist change, including a security patch,
  requires a fresh root signature; v0.1 batches it with trust-policy signing in
  the root ceremony. Connectors outside the allowlist are rejected; a connector
  cannot merge, approve, or read another seat's key.
- Public Kilo documentation (2026-01) exposes model auth/SSO, Cloud Agent
  webhooks, and code review, but no independently verifiable content signer or
  per-seat public key. Therefore Kilo cannot use the "no second key" path;
  onboarding must provision a separate B/C content-signing key. R1 stays blocked
  until that key exists and its public key is in the root-signed registry.
- Agents cannot self-register: the root signs the registry. A convenience signer
  (separate principal/TPM) or an external signer may hold the key for signing,
  but it is not a production security boundary; high-assurance retains the
  offline signature (ADR 0042/0044).

## Platform hard boundary

Two adopter actions cannot be removed on GitHub:

1. the authenticated App authorization consent(s) in the manifest flow — up to
   two, one for the adjudicator App and one for the merger App;
2. explicit confirmation and backup of the root recovery phrase.

GitHub exposes no API to create or install an App without that authenticated
consent. A truly zero-click path requires driving a logged-in browser session,
which hands the full account session to automation and is not recommended.

GitHub-specific files such as `dependabot.yml` are generated by provisioning
but executed by GitHub. Cross-forge provisioning needs a per-platform adapter;
the generated configuration is not portable even though the admission
interfaces are provider-neutral.

## Relationship to existing documents

- [Adoption experience](adoption-experience.md) turns this document's north star
  into the four-tier trial/deployment path, the `ch onboard` state machine, the
  GitHub App manifest flow, the offline root kit, the release engineering, and
  the acceptance tests. This document remains the product/trust rationale; it
  does not claim that the detailed command surface exists yet.
- ADR 0005 defines internal policy, quorum, and the risk table. This document
  defines the adopter-facing experience and the provisioning layer that
  produces the configuration ADR 0005 assumes.
- ADR 0007 requires a per-deployment root; provisioning automates its creation
  without sharing a factory root.
- The operational runbooks (`pilot.md`, `bootstrap.md`, `consumer-root.md`)
  remain valid as the manual path and become the fallback behind `ch onboard`.

## Implementation milestones

1. Stack detection: language, package manager, lockfile, test and lint commands.
2. Local key custody with recovery phrase; convenience/external-signer root signature (not a security boundary).
3. App manifest flow integrated end to end, including installation.
4. Environment, secret, ruleset, and ledger branch assembly through the existing
   `bootstrap.py` and GitHub API.
5. Workflow generation for the detected stack, including dependabot and
   CODEOWNERS, with digest pins written into `gates.lock`.
6. Reviewer agent connectors and automatic seat registration.
7. One-command `ch onboard` that runs doctor, preflight, and canaries.

## Acceptance

- A fresh repository is onboarded using only the three adopter action groups:
  `ch onboard`, up to two App consents, and recovery-phrase backup.
- `doctor` and `pilot_preflight` pass, and two docs-only canaries auto-merge
  without a human merge click.
- No factory App identifier, trustee, or fingerprint is present in the consumer
  tree, and `root/self-hosted.json` is absent.
- R1 remains closed until a registered content-signing reviewer, hidden-test
  oracle, and root custody are wired; provisioning does not lower the admission
  ceiling on its own. R1 is "one registered reviewer + hidden/verification", not
  a strong pairwise/independent claim.
