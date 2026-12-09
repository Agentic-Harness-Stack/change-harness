<div align="center">
  <img src="docs/assets/change-harness.png" alt="Change Harness" width="112" />

# Change Harness

### The change control plane for the agent era.

**Let agents merge their own changes. Don't hand them the keys.**

Change Harness sits between your AI agents and your forge. It proves what was
tested, decides what may land, and records why — so autonomy scales without
giving up control.

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: preview" src="https://img.shields.io/badge/status-preview-orange.svg"/></a>
</p>

**English** · [**简体中文**](README.zh-CN.md)

[**Why**](#the-bottleneck-moved) · [**How it works**](#how-it-works) · [**What you get**](#what-you-get) · [**Quickstart**](#quickstart) · [**Status**](#status) · [**Docs**](#documentation)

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

## The end state

**Every change carries its own case file.**

A human or an agent proposes. Evidence is assembled outside the change. Risk is
computed from real policy and the real diff. A short-lived permit authorizes one
exact tree. A separate identity lands it. An append-only ledger proves what
happened.

You stop being the merge queue. You become the constitution.

- **Any agent can propose.** Author, vendor, model, framework, and provenance are
  not trust inputs.
- **Evidence is produced outside the PR.** The change cannot grade its own
  homework.
- **The permit names one tree.** Change anything after approval and the permit
  dies.
- **The merger is a separate identity.** Agents never hold merge credentials.
- **The ledger remembers.** Any past decision can be reconstructed and re-checked.
- **The root stays human.** Policy, keys, revocation, freeze, and budget remain
  under human control.

The destination is one control plane across GitHub, GitLab, and Gerrit —
self-hosted or managed — with the same policy, evidence, permit, and ledger
semantics everywhere.

## How it works

```mermaid
flowchart LR
  A["Agent or human proposes"] --> B["Evidence outside the PR"]
  B --> C{"Policy + quorum"}
  C -->|block| A
  C -->|pass| D["Single-use permit<br/>bound to the exact tree"]
  D --> E["Independent merger"]
  E --> F[("Append-only ledger")]
```

1. **Propose.** Any agent, framework, or human opens a change. Identity is not a
   trust input.
2. **Prove.** Trusted compute re-checks the exact base, head, and tree; runs base
   tests against head code, plus hidden tests and policy checks; and produces
   signed evidence the PR cannot forge.
3. **Permit.** The gate issues a single-use, short-lived permit bound to the
   tree that will land. A changed base, head, tree, policy, or evidence kills it.
4. **Preserve.** An independent merger lands only what the permit names. The
   ledger records the evidence, policy, permit, and final tree, so the decision
   can be re-verified later.

## What you get

| Outcome | How Change Harness delivers it |
| --- | --- |
| **Ship at agent speed** | No per-change human approval by default. Policy, evidence, and quorum decide. |
| **Keep the keys** | Two identities: one adjudicates, one merges. The agent holds neither. |
| **Approve the tree, not the commit** | The permit binds base, head, tree, evidence, policy, and expiry. |
| **Reconstruct any decision** | Signed evidence plus a hash-chained ledger; re-verify months later. |
| **Human control where it matters** | Offline root, C0 paths, revocation, freeze, budget. |
| **No lock-in** | Composes your agents, CI, and signing tools; provider-neutral by design. |

### Not another CI

Change Harness is not an agent framework, a test runner, or a replacement for
your forge. It is the **authorization and evidence layer** between them.

### The control you keep

Policy, risk levels, revocation, budget, freeze, and the offline root stay in
human hands. The root, the schemas, and the gate workflows are C0 — only the
root can authorize them. Gate code, policy material, and build inputs are
pinned: changing one moves `root/gates.lock`, which is C0, so the change is C0
by composition. Agents cannot edit the rules that judge them.

> **Reference repository note.** This repository has no active root key. Its own
> C0 changes are merged by the owner under ADR 0037 and do not exercise the
> root-approval path; consumer deployments with a root still do. See #672 for
> the `main` protection gap.

## Quickstart

Requires Python 3.12+. The CLI has no runtime dependencies.

**Try it now, with no setup.** These commands work on any clone with no
credentials, apps, or keys:

```bash
pip install .
ch doctor                 # readiness check; PASS/WARN/FAIL, never merges
ch observe --repo .       # recompute the risk of a real tree; read-only
ch ui --no-open           # local repository console on 127.0.0.1
```

`ch observe` recomputes policy risk from first principles and explains the
result. On this repository, a change to `root/**`, `spec/**`, or a gate workflow
is C0; a change to pinned gate code, policy material, or a build input is C0 by
composition through `root/gates.lock`. That is the design working — a red answer
is an answer, never a silent pass. `authorizes_merge` is always `false`.

`ch ui` opens a local, single-column console for one repository at a time:
overview, setup, and evidence. It answers two questions first: **is this repo
protected, and what is the next action?** It never reads a GitHub token and
never creates apps, secrets, or root keys. Repository views are read-only; the
only writes are the local workspace registry (Add repo) and an explicitly
previewed local scaffold. Sensitive setup steps are copied as terminal commands.
On a headless machine, use `--no-open`; the API is versioned at `/api/v1/*`.

To create the protection snapshot the console reads:

```bash
ch protection refresh      # observe local/remote checks and write the snapshot
ch protection status       # read the snapshot; no token required
```

**Connect a repository when you want real admission:**

```bash
ch onboard --repo owner/name         # plan the setup
ch onboard --repo owner/name --apply
```

Onboarding walks you through creating the two GitHub Apps (verdict and merger),
granting their consents, and writing down the root recovery phrase. After that,
there is nothing to approve per change. See [the pilot guide](docs/operations/pilot.md)
and [GitHub App setup](docs/operations/github-app-setup.md).

Developers running the full test suite should install the test extras:
`python -m pip install -e ".[test]"`. See
[docs/operations/install.md](docs/operations/install.md).

Inspect decisions any time — read-only, and never an authorization to merge:

```bash
ch why <decision>            # explain one decision
ch observe --repo .          # show the repository's decision trail
```

## Status

The current release is **v0.1 preview** on GitHub.com. The R0 auto-merge path is
verified; the C0 root-approval path is implemented but not exercised in this
reference repository (ADR 0037/0042). R1–R3 require a reviewer quorum and are
not yet enabled. Use it only on repositories you can restore from scratch, and
protect the root recovery phrase — key loss may be unrecoverable.

| | Today (v0.1 preview) | End state |
| --- | --- | --- |
| **Forge** | GitHub.com | GitHub, GitLab, Gerrit |
| **Autonomy** | R0 auto-merge verified; C0 root approval implemented | R0–R3 with reviewer quorum |
| **Deployment** | Self-hosted reference | Managed or self-hosted |
| **Interfaces** | CLI, local console | CLI, API, remote console |
| **Control** | Root per deployment; C0 constitution | Same, plus org policy and budgets |

> **The destination is simple:** agents move fast, the gate stays deterministic,
> the root stays human, and every change can explain itself.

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
challenge the threat model. Good issues: a concrete gate bypass or replay path,
a misclassified C0 path, a cross-forge semantic gap, a reviewer prompt-injection
scenario, a cost blowup in merge queues.

Project files: [Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Governance](GOVERNANCE.md) · [Changelog](CHANGELOG.md).

Security issues: do not open a public issue — see [SECURITY.md](SECURITY.md).

## License

Apache-2.0. Contributions use DCO sign-off.
