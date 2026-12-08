<div align="center">
  <img src="brand/change-harness.png" alt="Change Harness" width="128" />

# Change Harness

**Let agents merge their own changes. Don't hand them the keys.**

Change Harness is an admission gate between your AI agents and your forge.
Your agents write the code; Change Harness decides whether that exact change
is allowed to land — and records why.

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: preview" src="https://img.shields.io/badge/status-preview-orange.svg"/></a>
</p>

**English** · [**简体中文**](README.zh-CN.md)

[**Get started**](#get-started) · [**How it works**](#how-it-works) · [**What you get**](#what-you-get) · [**Status**](#status) · [**Docs**](#documentation)

</div>

## The problem

Agents can already write code faster than you can review it. So the bottleneck
moved: every agent-written PR still waits for a human to say yes, and when
humans say yes all day they stop reading.

The usual controls were built for human throughput:

- **Approval is prose.** "LGTM" and green checks are authority — and a workflow
  inside the PR can often produce the green check itself.
- **The approved commit isn't the landed tree.** A rebase or a merge queue turns
  an approved head into something else.
- **Nobody can reconstruct the decision.** Months later: who allowed this merge,
  on what evidence, under which policy version? The answer lives in expired CI
  logs.

Change Harness answers a different question:

> **Was this exact change allowed to land — by which authority, on which tree,
> on what evidence — and can you verify that later?**

## What it does

Change Harness does not write code, run tests, or replace your CI. It composes
the agents, CI, and signing tools you already use and adds the layer they lack:
**authorization and evidence**.

Once set up, an agent-written change moves toward merge on its own. The human
interface is the policy and an offline root key — not a queue of PRs waiting
for approval.

- **Agents propose.** An agent opens a PR as usual.
- **The gate decides.** Evidence is collected and re-checked outside the PR,
  risk is computed from your policy and the real diff, and the gate issues a
  **single-use, short-lived permit bound to the exact tree that will land**.
- **A separate identity merges.** The merger holds `contents: write` and merges
  only what the permit authorizes. The agent never gets the key.
- **Every decision leaves a receipt.** An append-only, hash-chained ledger
  records who proposed, what was verified, under which policy, and which commit
  landed — so any past decision can be re-checked later.

## What you get

**You stop reviewing every PR; you keep the constitution.** Policy, risk levels,
revocation, budget, freeze, and the offline root stay in human hands. The root,
the schemas, and the gate workflows are C0 — only the root can authorize them.
Gate code, policy material, and build inputs are pinned: changing one moves
`root/gates.lock`, which is C0, so the change is C0 by composition. Agents
cannot edit the rules that judge them.

> **Reference repository note.** This repository currently has no active root
> key. Its own C0 changes are merged by the owner under ADR 0037 and do not
> exercise the root-approval path; consumer deployments with a root still do.
> See #672 for the `main` protection gap.

| Native controls | Change Harness |
| --- | --- |
| Enforce a check **name** | Verify **who produced the evidence and which tree it covered** |
| "LGTM" is authority | A permit is issued only when the evidence and policy allow it |
| Decision lives in CI logs | A tamper-evident receipt you can re-verify months later |
| Humans in the merge loop | Humans own the root; agents merge inside policy |

## Get started

Requires Python 3.12+. The CLI has no runtime dependencies.

**Try it now, no setup.** Three read-only commands work on any clone with no
credentials, apps, or keys:

```bash
pip install .
cd change-harness        # or any repository you want to look at
ch doctor                 # readiness check; PASS/WARN/FAIL, never merges
ch observe --repo .       # recompute the risk of a real tree; read-only
ch ui                     # local repository console on 127.0.0.1
```

`ch observe` recomputes policy risk from first principles and explains the
result. On this repository a change to `root/**`, `spec/**`, or a gate workflow
is C0; a change to pinned gate code, policy material, or a build input is C0 by
composition through `root/gates.lock`. That is the design working — a red answer
is an answer, never a silent pass. `authorizes_merge` is always `false`.

`ch ui` opens a local, single-column console for one repository at a time:
overview, setup, and evidence. It answers two questions first: **is this repo
protected, and what is the next action?** It never reads a GitHub token and never
creates Apps, secrets, or root keys. Repository views are read-only; the only
writes are the local workspace registry (Add repo) and an explicitly previewed
local scaffold. Sensitive setup steps are copied as terminal commands. The
"protected" state comes from a terminal-generated protection snapshot:

```bash
ch protection refresh      # observe local/remote checks and write the snapshot
ch protection status       # read the snapshot; no token required
```

Use `--no-open` on a headless machine. The API is versioned at `/api/v1/*`.

**Set up your repository** when you want real admission:

```bash
ch onboard --repo owner/name    # plan the setup for your repository
ch onboard --repo owner/name --apply
```

Developers running the full test suite should install the test extras instead:
`python -m pip install -e ".[test]"`. See
[docs/operations/install.md](docs/operations/install.md).

Onboarding walks you through creating the two GitHub Apps (verdict and merger),
granting their consents, and writing down the root recovery phrase. After that
there is nothing to approve per PR. See
[the pilot guide](docs/operations/pilot.md) and
[GitHub App setup](docs/operations/github-app-setup.md).

Inspect decisions any time (read-only — these never authorize a merge):

```bash
ch why <decision>            # explain one decision
ch observe --repo .          # export the repository's decision trail
```

## Status

GitHub.com only in v0.1. R0 auto-merge and the C0 root-approval path are verified
on real repositories. R1–R3 auto-merge requires a reviewer quorum and is not yet
enabled. Use it only on repositories you can restore from scratch, and protect
the root recovery phrase — key loss may be unrecoverable.

## The organization

Change Harness is part of the [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack).
The same mark, one shape change per project: **a ring and a strap — harnessing a
powerful force.** Every project in the stack shares this idea: the agent proposes,
a deterministic gate decides, the human keeps the root, and a receipt proves what
happened.

| Project | It governs | Mark |
| --- | --- | --- |
| [Zeren](https://github.com/Agentic-Harness-Stack/Zeren) | **Actions** — authorize every agent action, enforce it at one exit | <img src="brand/zeren.png" width="40" alt="Zeren" /> a permit knot |
| [doc-harness](https://github.com/Agentic-Harness-Stack/doc-harness) | **Documents** — audit an AI-drafted document before it ships | <img src="brand/doc-harness.png" width="40" alt="doc-harness" /> a folded page corner |
| **change-harness** | **Changes** — decide whether an agent's change may land | <img src="brand/change-harness.png" width="40" alt="change-harness" /> a merge junction |

## Documentation

- [RFC 0001: Change Harness v0.1](docs/rfc/0001-change-harness.md)
- [C0, embedded root, and trusted gate](docs/design/c0-and-root.md)
- [Author-agnostic admission (ADR 0009)](docs/adr/0009-author-agnostic-admission.md)
- [Permit and ledger semantics](docs/operations/permit-and-ledger.md)
- [Prior art and standards adoption](docs/design/prior-art.md)
- [Project status](docs/program-status.md)
- [Glossary](docs/glossary.md)
- [Roadmap](docs/roadmap.md)

## Evaluate and contribute

The useful evaluation path is to read the RFC and the review findings, then
challenge the threat model. Good issues: a concrete gate bypass or replay path, a
misclassified C0 path, a cross-forge semantic gap, a reviewer prompt-injection
scenario, a cost blowup in merge queues.

Project files: [Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Governance](GOVERNANCE.md) · [Changelog](CHANGELOG.md).

Security issues: do not open a public issue — see [SECURITY.md](SECURITY.md).

## License

Apache-2.0. Contributions use DCO sign-off.
