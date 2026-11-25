# Provisioning and Onboarding: the zero-Git-knowledge user experience

## Status

Design proposal. GitHub.com path first. This document complements
[ADR 0005](../adr/0005-human-minimal-operating-policy.md) (human-minimal
operating policy) and [ADR 0007](../adr/0007-root-is-per-deployment.md) (root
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

**One command, one authorization, one recovery phrase.** Everything else is
generated and maintained by the tool.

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
| Admission | every pull request | verify independent evidence, issue exact-tree permit, enforce authority, write ledger |
| Orchestration | runtime, R1+ | route reviewer/fixer agents, retry and circuit-break; today carried by `workflow_run`, later standalone behind `ForgePort` and `MergeQueuePort` |

Provisioning is the missing layer. `scripts/init_consumer_root.py` is its seed
and today writes six placeholder files; it grows into a single `ch onboard`
entry point.

## End-to-end user journey

Actions the adopter actually performs:

1. Run `ch onboard` against the target repository.
2. Authorize the GitHub App once through the manifest flow.
3. Save the root recovery phrase.

Actions the tool performs without further input:

- detect language, package manager, and test command;
- generate root, evidence, permit, and per-agent keys in a local secure area;
- create the adjudicator and merger Apps through the manifest flow and record
  their identifiers;
- create the `admission` environment, seal the ten secrets, and confirm names;
- configure ruleset, branch protection, the ledger branch, and linear history;
- generate every workflow, including dependabot and CODEOWNERS;
- run `doctor` and `pilot_preflight`, then execute the docs-only canaries.

The adopter writes no file and handles no key.

## Root custody modes

The offline machine is currently treated as the default. It should be an
upgrade path instead.

- **Managed mode (default):** the root key is generated and held in a local
  secure enclave — OS keychain, TPM, or an encrypted file — and the adopter is
  responsible only for the recovery phrase. This covers the majority of
  repositories without introducing an offline workflow.
- **High-assurance mode (optional):** offline machine, HSM, or threshold
  custody (2-of-3). Selected for high-value or regulated repositories.

The mode changes custody and ceremony, not the admission semantics.

## Reviewer agent connectors

A reviewer must have a verifiable identity (public key) and the ability to
produce attestations. The adopter should not assemble these by hand.

- The tool ships connectors for mainstream agents. Enabling a review seat
  registers the key, maps the agent identity into the seat registry, and wires
  attestation and quorum automatically.
- An agent that cannot hold a key or sign an attestation stays advisory and is
  never admitted into quorum; the tool makes this determination, not the adopter.
- Agents still cannot self-register: the root signs the registry. In managed
  mode the signature is produced inside the local enclave and the ceremony is
  automated; high-assurance mode retains the offline signature.

For an agent already integrated with GitHub, the connector only maps its
existing identity onto a seat; no second key is required.

## Platform hard boundary

Two adopter actions cannot be removed on GitHub:

1. the authenticated App authorization click in the manifest flow;
2. explicit confirmation and backup of the root recovery phrase.

GitHub exposes no API to create or install an App without that authenticated
consent. A truly zero-click path requires driving a logged-in browser session,
which hands the full account session to automation and is not recommended.

GitHub-specific files such as `dependabot.yml` are generated by provisioning
but executed by GitHub. Cross-forge provisioning needs a per-platform adapter;
the generated configuration is not portable even though the admission
interfaces are provider-neutral.

## Relationship to existing documents

- ADR 0005 defines internal policy, quorum, and the risk table. This document
  defines the adopter-facing experience and the provisioning layer that
  produces the configuration ADR 0005 assumes.
- ADR 0007 requires a per-deployment root; provisioning automates its creation
  without sharing a factory root.
- The operational runbooks (`pilot.md`, `bootstrap.md`, `consumer-root.md`)
  remain valid as the manual path and become the fallback behind `ch onboard`.

## Implementation milestones

1. Stack detection: language, package manager, lockfile, test and lint commands.
2. Local key custody with recovery phrase; managed-mode root signature.
3. App manifest flow integrated end to end, including installation.
4. Environment, secret, ruleset, and ledger branch assembly through the existing
   `bootstrap.py` and GitHub API.
5. Workflow generation for the detected stack, including dependabot and
   CODEOWNERS, with digest pins written into `gates.lock`.
6. Reviewer agent connectors and automatic seat registration.
7. One-command `ch onboard` that runs doctor, preflight, and canaries.

## Acceptance

- A fresh repository is onboarded using only the three adopter actions.
- `doctor` and `pilot_preflight` pass, and two docs-only canaries auto-merge
  without a human merge click.
- No factory App identifier, trustee, or fingerprint is present in the consumer
  tree, and `root/self-hosted.json` is absent.
- R1 remains closed until the independent reviewer and hidden-test oracle are
  wired; provisioning does not lower the admission ceiling on its own.
