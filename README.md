<div align="center">
  <img src="docs/assets/change-harness.png" alt="Change Harness — a locked enclosure around code brackets" width="112" height="112" />

# Change Harness

### The merge gate for agent-written code.

**Pre-release · target state.** This README describes the launch state.

**Let agent-authored changes land. Don't hand agents the keys.**

Change Harness is a change control plane for platform, DevEx, and security
teams who let agents write code. Its enforcement point is the merge gate:
evidence is verified outside the change, a single-use permit is bound to the
exact tree that will land, and a replayable receipt records why. Policy decides.
A separate identity merges. The root stays human.

At launch, it ships as native GitHub, GitLab, and Gerrit integrations plus a
CLI, for self-hosted and managed deployments.

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: pre-release" src="https://img.shields.io/badge/status-pre--release-orange.svg"/></a>
</p>

**English** · [**简体中文**](README.zh-CN.md)

[**Why**](#the-bottleneck-moved) · [**How it works**](#how-it-works) · [**Quickstart**](#quickstart) · [**What you get**](#what-you-get) · [**Compare**](#compare) · [**Trust model**](#trust-model) · [**Launch gates**](docs/operations/gate/launch-gates.md) · [**Status**](#status) · [**Docs**](#documentation)

</div>

<div align="center">
  <img src="docs/assets/agentic-harness-stack-hero.jpg" alt="An agent at work inside a locked, policy-controlled enclosure" width="720" />
</div>

## The bottleneck moved

**The bottleneck is no longer code generation. It is trust.**

Agents can already write more code than any team can review. The usual controls
were built for human throughput:

- **Approval is prose.** "LGTM" and a green check are treated as authority — and
  a workflow inside the PR can often produce that green check itself.
- **The approved commit is not the landed tree.** A rebase, a squash, or a merge
  queue turns the approved head into something else.
- **The decision evaporates.** Months later, who allowed the merge, on what
  evidence, under which policy? The answer is buried in expired CI logs.

The question that matters is not "does this PR look right?" It is:

> **Was this exact change allowed to land — by which authority, on which tree,
> on what evidence — and can you verify that later?**

## How it works

**Every change carries its own case file.**

```mermaid
flowchart LR
  accTitle: Change admission flow
  accDescr: A change is proposed, evidence is produced outside the PR, policy and reviewer quorum decide, a single-use permit is issued, an independent merger lands it, and the ledger records it.
  A["Agent or human proposes"] --> B["Evidence outside the PR"]
  B --> C{"Policy + reviewer quorum"}
  C -->|block| A
  C -->|pass| D["Single-use permit<br/>bound to the exact tree"]
  D --> E["Independent merger"]
  E --> F[("Signed, hash-chained ledger")]
```

1. **Propose.** Any agent, framework, or human opens a change. Author, vendor,
   model, framework, and provenance are not trust inputs.
2. **Prove.** Trusted compute re-checks the exact base, head, and tree; runs base
   tests against head code, plus hidden tests and policy checks; and produces
   signed evidence that PR code cannot sign.
3. **Permit.** The gate issues a single-use, short-lived permit bound to the
   base, head, result tree, evidence digest, policy digest, and expiry. A
   mismatch invalidates it before merge.
4. **Preserve.** An independent merger verifies the permit, the App-owned
   verdict, and the tree before merging. The signed ledger records the decision
   and the landed tree so it can be replayed later.

A quorum is a count of independent reviewer attestations, not meeting
attendance.

## Quickstart

**Target state.** End users install the Windows portable ZIP or the Linux
deb/rpm from a release; neither needs Python, pip, or Docker. Developers and CI
can still use `pipx install change-harness` (Python 3.12+). Install details and
the artifact matrix are in [install.md](docs/operations/start/install.md).
GitHub.com is the reference deployment; GitLab and Gerrit are supported from
day one. Current implementation status is tracked in
[program status](docs/program-status.md).

**See it work in 60 seconds — no credentials, no GitHub App:**

```bash
pipx install change-harness   # developers only; native users run `ch` directly
ch demo
```

`ch demo` creates a temporary repository and shows the whole case file:

```text
ALLOW   docs/quickstart.md        R0   evidence verified   permit 01J...   merged
BLOCK   root/trust-policy.json    C0   root approval required
REPLAY  permit 01J...             refused: already consumed
```

**Inspect a repository, read-only:**

```bash
ch doctor                 # readiness check; PASS/WARN/FAIL, never merges
ch observe --repo .       # recompute risk for a real diff; read-only
ch ui                     # local repository console on 127.0.0.1
```

On a clean tree with no diff, `ch observe` has nothing to authorize and refuses
to issue a permit. That is expected; use `ch demo` for the first-run path.

`ch ui` is a local, single-column console for one repository at a time:
overview, setup, and evidence. It never reads a GitHub token and never creates
apps, secrets, or root keys. Repository views are read-only; the only writes are
the local workspace registry (Add repo) and an explicitly previewed local
scaffold. On a headless machine, use `--no-open`; the API is versioned at
`/api/v1/*`.

**Protect a repository:**

```bash
ch onboard --repo owner/name         # plan the setup
ch onboard --repo owner/name --apply
```

Run onboarding from the consumer checkout. The gate's own repository is a
deployment instance and refuses onboarding. Onboarding scaffolds `root/`, audits
placeholders, and runs readiness; creating the two GitHub Apps (adjudicator and
merger) and the offline root ceremony remain explicit operator steps. See
[the pilot guide](docs/operations/start/pilot.md) and
[GitHub App setup](docs/operations/start/github-app-setup.md).

GitLab and Gerrit use the same flow through their native adapters; the permit,
ledger, and root model are identical.

**Explain a policy decision:**

```bash
ch why <change> --policy policies/change-harness.policy.json
```

`ch why` is read-only and never authorizes a merge.

## What you get

| Outcome | How Change Harness delivers it |
| --- | --- |
| **Ship at agent speed** | Policy, evidence, and reviewer quorum decide — not a queue of per-change approvals. |
| **Keep the keys** | The agent holds no root, evidence, permit, or merge key. The adjudicator cannot merge; the merger cannot issue a verdict. |
| **Approve the tree, not the commit** | The permit binds base, head, result tree, evidence, policy, and expiry. |
| **Reconstruct a recorded decision** | Signed evidence plus a signed, hash-chained ledger; re-verify months later while the referenced artifacts are retained. |
| **Human control where it matters** | Offline root, C0 paths, revocation, freeze, and budget remain under deployment-owner control. |
| **No lock-in** | Composes your agents, CI, and signing tools; one admission model across forges. |

### Not another CI

Change Harness is not an agent framework, a test runner, or a replacement for
your forge. It is the **authorization and evidence layer** between them.

## Compare

| Capability | GitHub rulesets + merge queue | SLSA / Sigstore | OPA / Conftest | AI review / merge bots | Change Harness |
| --- | --- | --- | --- | --- | --- |
| Authorizes the exact landing tree | Partial | No | No | No | **Yes** |
| Evidence produced outside the PR | No | Partial | No | No | **Yes** |
| Separate adjudicator and merger identities | No | No | No | No | **Yes** |
| Replayable decision record | No | Partial | Partial | No | **Yes** |
| Author-agnostic admission | Yes | Yes | Yes | Partial | **Yes** |
| Human-held root / C0 | No | No | No | No | **Yes** |

Comparison reflects native/default capability as of 2026-12; configuration and
add-ons can change the result.

These are substrate, not competitors. Use your rulesets, merge queue, merge
trains, submit requirements, provenance, and policy engine. Change Harness binds
them into one admission decision across GitHub, GitLab, and Gerrit:

> Rulesets check whether a check passed. Change Harness proves what was tested
> on the exact tree that lands, who authorized it, and why. Use both.

### When not to use Change Harness

- You do not use agents to author changes and have no audit requirement.
- You cannot control the forge's admin/ruleset layer or hold a root key.
- You only need candidate-tree testing; a native merge queue is enough.

## Trust model

### Roles

| Role | Authority | Cannot |
| --- | --- | --- |
| **Author** | propose a change | approve or merge |
| **Reviewer** | sign an attestation for a risk class | merge |
| **Verifier** | run trusted tests and produce evidence | issue a verdict |
| **Adjudicator** | issue the App-owned verdict check | merge |
| **Merger** | merge a consumed permit | create a verdict |
| **Root** | set policy, keys, revocation, freeze, budget | review every change |

### Risk classes and C0

| Class | Typical scope | Admission |
| --- | --- | --- |
| **R0** | docs, tests, dependency updates with provenance | deterministic auto-merge |
| **R1** | small non-protected code | 1 registered reviewer + verification evidence |
| **R2** | ordinary code, contracts, schemas, deploy config | 2 independent reviewers |
| **R3** | security, auth, release, infrastructure | 2 independent reviewers + root-signed standing grant |
| **C0** | `root/**`, `spec/**`, `.github/workflows/**`, pinned inputs | root approval; never auto-merge |

The gate computes the class from the real diff and policy. The change cannot
choose its own risk level. C0 is the constitutional set, not a risk level; it is
listed here because it follows the same admission path.

### The root and C0

The root is the deployment's offline authority: policy, keys, revocation,
freeze, and budget. It is not a per-change reviewer. The root, `spec/**`,
`.github/workflows/**`, and the pinned gate inputs are C0 — only the root can
authorize them. Gate code, policy material, and build inputs are pinned:
changing one moves `root/gates.lock`, which is C0, so the change is C0 by
composition.

In a conforming deployment, the root, adjudicator, merger, evidence, and permit
keys live outside the agent environment. Key loss is a deployment emergency;
recovery, rotation, and revocation are part of the root ceremony.

### Threat boundary

Change Harness is designed to stop agent self-approval, PR-authored evidence,
check-name spoofing, approve-head/land-tree drift, and permit replay. It does not
protect against a malicious forge administrator, a compromised root key, or a
compromised privileged runner. Those are explicit trust boundaries, not silent
assumptions. See the [RFC](docs/rfc/0001-change-harness.md),
[C0 and root](docs/design/authority/c0-and-root.md), and
[permit and ledger semantics](docs/operations/gate/permit-and-ledger.md).

## Status

**Pre-release · target state.** Change Harness is developed in private and
opened when the target state in this README is verified end to end. That is
deliberate: we do not ask you to run a gate we have not run ourselves.

Current implementation status and open findings are tracked in
[program status](docs/program-status.md); launch gates are tracked in
[launch gates](docs/operations/gate/launch-gates.md). Every material claim in
this README maps to a gate there, with an explicit `verified`, `partial`,
`open`, or `blocked` status.

| Dimension | Target state |
| --- | --- |
| **Forge** | GitHub, GitLab, Gerrit — day one |
| **Autonomy** | R0–R3 with reviewer quorum; C0 root approval |
| **Deployment** | Self-hosted and managed — day one |
| **Interfaces** | CLI, API, remote console |
| **Control** | Root per deployment; C0 constitution; signed evidence and ledger |

`Day one` means launch scope, not current availability. Current gate status is
tracked in [launch gates](docs/operations/gate/launch-gates.md).

### Forge support

| Forge | Native surface |
| --- | --- |
| GitHub | App-owned required check + merger App |
| GitLab | project integration + external status check (where available) |
| Gerrit | Checks API / submit requirement (capability-probed) |

> **The destination is simple:** agents move fast, the gate stays deterministic,
> the root stays human, and every change can explain itself.

## Documentation

- [Documentation index](docs/README.md)
- [Project status](docs/program-status.md)
- [Launch gates](docs/operations/gate/launch-gates.md)
- [RFC 0001: Change Harness](docs/rfc/0001-change-harness.md)
- [C0, embedded root, and trusted gate](docs/design/authority/c0-and-root.md)
- [Roles and separation of duties](docs/design/admission/role-contract.md)
- [Permit and ledger semantics](docs/operations/gate/permit-and-ledger.md)
- [Prior art and standards adoption](docs/design/research/prior-art.md)
- [Review findings](docs/reviews/README.md)
- [Known gaps](docs/operations/known-gaps.md)
- [Glossary](docs/glossary.md)
- [Roadmap](docs/roadmap.md)

## The stack

Change Harness is part of [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack):
one trust model for the three surfaces where agents need control. The agent
proposes; a deterministic gate decides; the human keeps the root; a receipt
proves what happened.

| Project | It governs |
| --- | --- |
| [Zeren](https://github.com/Agentic-Harness-Stack/Zeren) | **Actions** — authorize every agent action, enforce it at one exit |
| [doc-harness](https://github.com/Agentic-Harness-Stack/doc-harness) | **Documents** — audit an AI-drafted document before it ships |
| **change-harness** | **Changes** — decide whether an agent's change may land |

## Community

The public repository opens with GitHub Discussions, labeled good first issues,
a public demo repository, and a design-partner program. Until then, security
review and design-partner requests go through the maintainers.

- [Contributing](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Governance](GOVERNANCE.md)
- [Changelog](CHANGELOG.md)
- [Security policy](SECURITY.md)

The useful evaluation path is to read the RFC and the review findings, then
challenge the threat model. Good issues: a concrete gate bypass or replay path,
a misclassified C0 path, a cross-forge semantic gap, a reviewer prompt-injection
scenario, a cost blowup in merge queues.

Security issues: do not open a public issue — see [SECURITY.md](SECURITY.md).

**If you want agents to move fast without holding the keys, star the repo and
watch the first release.**

## License

Apache-2.0. Contributions use DCO sign-off.
