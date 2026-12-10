<div align="center">
  <img src="docs/assets/change-harness.png" alt="Change Harness — a locked enclosure around code brackets" width="112" height="112" />

# Change Harness

### The merge gate for agent-written code.

**Let agents ship changes. Don't hand them the keys.**

Change Harness is a change control plane for platform, DevEx, and security teams
that let agents write code. Its enforcement point is the merge gate: evidence is
verified outside the PR, a single-use permit is bound to the exact tree that
will land, and a replayable receipt records why. Policy decides. A separate
identity merges. The root stays human.

It ships as native GitHub, GitLab, and Gerrit integrations plus a CLI, for
self-hosted and managed deployments.

**Pre-release · target state** · [Launch gates](docs/operations/gate/launch-gates.md) · [Program status](docs/program-status.md)

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: pre-release" src="https://img.shields.io/badge/status-pre--release-orange.svg"/></a>
</p>

**English** · [**简体中文**](README.zh-CN.md)

[**Why**](#why) · [**How it works**](#how-it-works) · [**Quickstart**](#quickstart) · [**What you get**](#what-you-get) · [**Compare**](#compare) · [**Trust model**](#trust-model) · [**Status**](#status) · [**Docs**](#documentation)

</div>

## Why

Agents now write more code than teams can review. The usual controls were built
for human throughput:

- **Approval is prose.** "LGTM" and a green check are treated as authority — and
  a workflow inside the PR can often produce that green check itself.
- **The approved commit is not the landed tree.** A rebase, a squash, or a merge
  queue turns the approved head into something else.
- **The decision evaporates.** Months later, who allowed the merge, on what
  evidence, under which policy? The answer is buried in expired CI logs.

The question is not "does this PR look right?" It is:

> **Was this exact change allowed to land — by which authority, on which tree,
> on what evidence — and can you verify that later?**

Change Harness makes that question answerable.

## How it works

**Every change carries its own case file.**

```mermaid
flowchart LR
  accTitle: Change admission flow
  accDescr: A change is proposed, evidence is produced outside the PR, policy and reviewer quorum decide, a single-use permit is issued, an independent merger lands it, and the ledger records it.
  A["Propose"] --> B["Prove<br/>outside the PR"]
  B --> C{"Policy +<br/>reviewer quorum"}
  C -->|block| A
  C -->|pass| D["Permit<br/>exact tree"]
  D --> E["Merge<br/>separate identity"]
  E --> F[("Ledger")]
```

Trusted compute re-runs base tests on head code, hidden tests, and policy
checks, then signs evidence the PR cannot forge. The permit binds the base,
head, result tree, evidence, policy, and expiry. A separate identity merges;
the ledger records the decision and the landed tree.

The gate runs from trusted main, not from the change. The PR cannot grade its
own homework.

## Quickstart

**Target state.** Requires Python 3.12+. The CLI has no runtime dependencies.
See the whole case file in 60 seconds — no credentials, no apps:

```bash
pipx install change-harness
ch demo
```

```text
ALLOW   docs/quickstart.md        R0   evidence verified   permit 01J...   merged
BLOCK   root/trust-policy.json    C0   root approval required
REPLAY  permit 01J...             refused: already consumed
```

Read-only in any repository:

```bash
ch doctor                 # readiness check
ch observe --repo .       # recompute risk for a real diff
ch ui                     # local console on 127.0.0.1
```

Protect a repository:

```bash
ch onboard --repo owner/name
ch onboard --repo owner/name --apply
```

Run onboarding from the consumer checkout. Creating the two GitHub Apps
(adjudicator and merger) and the offline root ceremony are explicit operator
steps. See [onboarding](docs/operations/start/pilot.md) and
[GitHub App setup](docs/operations/start/github-app-setup.md).

## What you get

| Outcome | How Change Harness delivers it |
| --- | --- |
| **Ship at agent speed** | Policy, evidence, and reviewer quorum decide — not a queue of per-change approvals. |
| **Exact-tree authorization** | The permit names the tree that will land; a changed base, head, tree, policy, or evidence kills it. |
| **Keys stay out of the agent** | The agent holds no root, evidence, permit, or merge key. The adjudicator cannot merge; the merger cannot issue a verdict. |
| **Replayable decisions** | Signed evidence plus a hash-chained ledger; re-verify while the referenced artifacts are retained. |
| **Human-held root** | Offline root, C0 paths, revocation, freeze, and budget stay under deployment-owner control. |

### Not another CI

Change Harness is not an agent framework, a test runner, or a replacement for
your forge. It is the authorization and evidence layer between them.

## Compare

| Capability | Typical native stack | Change Harness |
| --- | --- | --- |
| Authorizes the exact landing tree | Partial | **Yes** |
| Evidence produced outside the PR | No | **Yes** |
| Separate adjudicator and merger | No | **Yes** |
| Replayable decision record | Partial | **Yes** |
| Human-held root / C0 | No | **Yes** |

Native rulesets, merge queues, merge trains, submit requirements, provenance,
and policy engines are substrate, not competitors. Use them. Change Harness
binds them into one admission decision across GitHub, GitLab, and Gerrit:

> Rulesets check whether a check passed. Change Harness proves what was tested
> on the exact tree that lands, who authorized it, and why.

Comparison reflects native/default capability as of 2026-12; configuration and
add-ons can change the result.

### When not to use it

- You do not use agents to author changes and have no audit requirement.
- You cannot control the forge's admin/ruleset layer or hold a root key.
- You only need candidate-tree testing; a native merge queue is enough.

## Trust model

| Area | Contract |
| --- | --- |
| **Root** | Offline authority for policy, keys, revocation, freeze, and budget. Never a per-PR reviewer. |
| **Roles** | Author proposes; verifier proves; adjudicator issues the verdict; merger lands; root holds C0. |
| **Risk** | R0 docs/tests merge deterministically; R1–R3 add reviewer quorum; C0 needs root approval. |
| **C0** | `root/**`, `spec/**`, `.github/workflows/**`, and pinned inputs. Never auto-merged. |
| **Boundary** | Does not protect against a malicious forge administrator, a compromised root key, or a privileged runner. |

In a conforming deployment, the root, adjudicator, merger, evidence, and permit
keys live outside the agent environment. Key loss is a deployment emergency;
recovery, rotation, and revocation are part of the root ceremony.

Read [C0 and root](docs/design/authority/c0-and-root.md),
[roles](docs/design/admission/role-contract.md), and
[permit and ledger semantics](docs/operations/gate/permit-and-ledger.md).

## Status

**Pre-release · target state.** Change Harness is developed in private and
opened when the target state in this README is verified end to end. We do not
ask you to run a gate we have not run ourselves.

**Day one:** GitHub, GitLab, Gerrit; self-hosted and managed; R0–R3 with
reviewer quorum and C0 root approval. *Day one means launch scope, not current
availability.*

Current findings: [program status](docs/program-status.md). Claim-by-claim
readiness: [launch gates](docs/operations/gate/launch-gates.md).

> Agents move fast. The gate stays deterministic. The root stays human.

## Documentation

- [Documentation index](docs/README.md)
- [Launch gates](docs/operations/gate/launch-gates.md)
- [RFC 0001: Change Harness](docs/rfc/0001-change-harness.md)
- [C0 and root](docs/design/authority/c0-and-root.md)
- [Permit and ledger semantics](docs/operations/gate/permit-and-ledger.md)
- [Project status](docs/program-status.md)
- [Review findings](docs/reviews/README.md)
- [Known gaps](docs/operations/known-gaps.md)
- [Glossary](docs/glossary.md)
- [Roadmap](docs/roadmap.md)

## Community

Change Harness is part of [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack):
one trust model for actions, documents, and changes.

The public repository opens with GitHub Discussions, labeled good first issues,
a public demo repository, and a design-partner program. Until then, security
review and design-partner requests go through the maintainers.

- [Contributing](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Governance](GOVERNANCE.md)
- [Security policy](SECURITY.md)
- [Changelog](CHANGELOG.md)

The useful evaluation path is to read the RFC and the review findings, then
challenge the threat model. Good issues: a concrete gate bypass or replay path,
a misclassified C0 path, a cross-forge semantic gap, a reviewer prompt-injection
scenario, a cost blowup in merge queues.

**If you want agents to move fast without holding the keys, star the repo and
watch the first release.**

## License

Apache-2.0. Contributions use DCO sign-off.
