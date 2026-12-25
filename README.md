<div align="center">
  <img src="docs/assets/change-harness.png" alt="Change Harness — a locked enclosure around code brackets" width="112" height="112" />

# Change Harness

### The merge gate for agent-written changes

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: pre-alpha" src="https://img.shields.io/badge/status-pre--alpha-orange.svg"/></a>
</p>

**English** · [**简体中文**](README.zh-CN.md)

[Why](#why-it-is-needed) · [How it works](#how-it-works) · [Quickstart](#quickstart) · [Capabilities](#capabilities) · [How it fits](#how-it-fits-with-other-tools) · [Trust model](#trust-model) · [Docs](#documentation)

</div>

> **Release status:** `v0.3.2` is a consumer setup preview, not a true release. Change Harness reaches true-release status only after PPTForge can be deployed from the release with real root, reviewer, App, and ruleset evidence. See [the v0.3 release gate](docs/releases/v0.3.md).

Concretely, Change Harness is a **merge gate and authorization/evidence layer for code changes** — not a merge queue or a test runner. It decides whether a candidate tree may enter one, and why. As agents take on a growing share of software development, it answers one question at the point of merge: is this exact code tree authorized, who authorized it, on what evidence, and can that be verified again later?

A change lands not because of who the agent is or what status check it reports, but because of evidence collected independently of the change, a single-use authorization bound to the exact code, and human-held top-level authority. Every decision is signed and recorded.

<div align="center">
  <img src="docs/assets/agentic-harness-stack-hero.jpg" alt="An agent working inside a locked, policy-constrained enclosure" width="720" />
</div>

## Why it is needed

Agents have raised code output by an order of magnitude, and the change-admission mechanisms designed for human developers now face new risks:

- **Human review becomes the bottleneck.** An agent can open many merge requests in a short time, and the review queue grows faster than it is processed.
- **Status checks are no longer inherently trustworthy.** A pull request can carry its own workflow, and that workflow can influence or directly produce the checks used to authorize a merge; CI running on the code under review is within that code's control.
- **What was approved is not always what lands.** A rebase, squash, or merge queue can point the approved version at a different code tree.
- **Decisions become hard to trace.** After some time, "who authorized this change, on what evidence, under which policy version" often has to be reconstructed from expired logs.

The question to answer is therefore not "does this request look right", but "is this exact code tree authorized, who authorized it, on what evidence, and can it be verified afterwards".

## How it works

```mermaid
flowchart LR
  accTitle: Change admission flow
  accDescr: Evidence is collected outside the change, policy and review decide, a single-use permit is bound to the exact tree, a separate identity merges, and a signed ledger records everything.
  A["Change proposed"] --> B["Evidence collected<br/>outside the change"]
  B --> C["Policy and review decide"]
  C --> D["Single-use permit<br/>bound to the exact tree"]
  D --> E["Merged by a separate identity"]
  E --> F[("Signed hash-chained ledger")]
```

Admission happens in four steps:

1. **Evidence.** A trusted environment, not the code under review, recomputes the actual diff from the base and head, runs base tests, hidden tests, and policy checks, and produces evidence the code under review cannot generate or sign itself.
2. **Adjudication.** Policy assigns a risk level from the paths the change touches and combines it with review to reach a decision. The agent's origin, model, and vendor are never grounds for authorization.
3. **Authorization.** The gate issues a single-use, short-lived permit bound to the base, head, result tree, evidence digest, policy digest, and validity window; any mismatch invalidates the permit before merge.
4. **Merge and record.** A separate merge identity verifies that the permit, verdict, and code tree agree, then merges; a signed hash-chained ledger records the decision and the final tree for replay.

Separation of duties is central: the identity that issues a verdict cannot merge, and the identity that merges cannot issue a verdict; the agent holds no root, evidence, permit, or merge keys. The gate runs from a trusted main branch, not from the change under review, so that code cannot authorize itself.

## Quickstart

The project is currently pre-release. The Python packages are not yet published to PyPI, so run them from source. The single public container image is published as `ghcr.io/agentic-harness-stack/change-harness` and pinned by digest; it contains the CLI, the consumer workflow bundle, role services, and the optional control plane. See [deployment profiles](deploy/README.md). The core CLI depends only on the Python 3.12 standard library, with no third-party runtime dependencies.

```bash
git clone https://github.com/Agentic-Harness-Stack/change-harness.git
cd change-harness
pip install -e .
```

Read-only checks — nothing is written and nothing is merged:

```bash
ch doctor              # check onboarding readiness for the current repository
ch observe --repo .    # recompute risk from the real diff, read-only
ch ui                  # start the local read-only console (127.0.0.1)
```

Onboard a repository — plans by default, writes only with --apply:

```bash
ch onboard --repo owner/name
ch onboard --repo owner/name --apply
```

Explain a decision — read-only, never authorizes:

```bash
ch why <change-path> --policy policies/change-harness.policy.json
```

For a consumer that wants one generated, secret-free deployment bundle, use the setup wizard:

```bash
ch setup --plan setup-plan.json --root /path/to/consumer
ch setup --plan setup-plan.json --root /path/to/consumer --write
```

It generates the R2 policy, profile, consumer config candidate, reviewer plan,
base-ref and ruleset candidates, and a `SETUP.md` handoff. It does not create
keys or Apps, sign a registry, or apply a ruleset. See the [setup wizard](docs/operations/start/setup.md).

Onboarding scaffolds the root authority and runs the readiness check. Creating the two GitHub Apps (adjudication and merge identities) and the offline root ceremony remain explicit manual steps; see the [onboarding guide](docs/operations/start/pilot.md) and [GitHub App setup](docs/operations/start/github-app-setup.md). GitLab and private Gerrit are target/partial adapters: they keep the same host-neutral permit, ledger, and root contract, but do not use GitHub App identities. See [private GitLab](docs/operations/providers/gitlab-self-hosted.md) and [private Gerrit](docs/operations/providers/gerrit-private.md) for their boundaries, preflight, and remaining gaps.

## Capabilities

| Capability | How it is achieved |
| --- | --- |
| Keeps up with agent output | Admission is decided by policy, evidence, and review rather than a growing per-change human approval queue. |
| Authorization bound to the exact tree | A permit only matches the tree that will land; any change to base, head, tree, policy, or evidence invalidates it. |
| Agents hold no keys | Agents hold no root, evidence, permit, or merge keys; adjudication and merge identities are isolated. |
| Decisions are verifiable | Signed evidence plus a hash-chained ledger allow replay and re-verification within the retention window. |
| Humans keep final control | Offline root, highest-risk paths, revocation, freeze, and budget stay with the deployment owner. |
| No vendor lock-in | Composes with existing CI, rules, and signing tools; one admission model across GitHub, GitLab, and Gerrit. |

### Not another CI

For platform, DevEx, and security teams, Change Harness is not an agent framework, not a test runner, and not a replacement for your code host. It sits between these tools and handles exactly two things — authorization and evidence: tests still run in your existing CI, and admission rules still live in your platform, while Change Harness proves what was verified on the tree that will land and who authorized it.

## How it fits with other tools

| Capability | Native rulesets / merge queues | Change Harness |
| --- | --- | --- |
| Authorizes the exact landing tree | Partial | **Yes** |
| Evidence produced outside the change | No | **Yes** |
| Adjudication and merge identities separated | No | **Yes** |
| Replayable decision record | Partial | **Yes** |
| Human-held root and highest-risk paths | No | **Yes** |

Rulesets, merge queues, merge trains, submit requirements, provenance, and policy engines all remain in use; Change Harness brings them together into a single admission decision. Rulesets answer "did a particular check pass", while Change Harness answers "what was verified on the tree that will land, who authorized it, and why".

Unlike heavyweight agent-safety platforms bound to specific trusted hardware, Change Harness depends on no dedicated CPU, DPU, or trusted hardware. It ships CLI-first and vendor-neutral, runs on any code host, and composes with hardware trust-root approaches.

The comparison reflects native/default capabilities as of December 2026; configuration and add-ons can change the outcome. It is not recommended when you do not use agents to author changes and have no audit requirement, when you cannot control the platform's administration layer, or when you only need candidate-tree testing that a native merge queue already covers.

## Trust model

**Roles and duties:**

| Role | Duty | Cannot |
| --- | --- | --- |
| Author | Propose changes | Approve or merge |
| Reviewer | Sign off at a given risk level | Merge |
| Verifier | Run trusted tests and produce evidence | Issue a verdict |
| Adjudicator | Publish the verdict check | Merge |
| Merger | Verify and merge an authorized permit | Issue a verdict |
| Root | Policy, keys, revocation, freeze, budget | Per-change review |

**Risk levels:**

| Level | Typical scope | Admission |
| --- | --- | --- |
| R0-preview | Current v0.1 preview; docs/tests with provenance | Deterministic auto-merge only as the preview path; not a general authority class |
| R1 | Small non-protected code changes | One registered reviewer plus evidence |
| R2 | Ordinary code, contracts, schemas, deploy config | Two independent reviewers |
| R3 | Security, auth, release, infrastructure | Two independent reviewers plus a root-signed standing grant |
| C0 | Root, spec, `.github/workflows/**` | Per-change root approval + two C0-scoped seats; never auto-merges |

Backward-compatible policy/API labels still say R0–R3. In the target state, risk levels are R1–R3; R0 is the current v0.1 preview, not a general authority class. C0 is an authority class, not a numeric risk level: `root/**`, `spec/**`, and `.github/workflows/**`. Pinned gate inputs are R2 and become C0 by composition when their pin moves. The reference deployment remains R0-preview (see Status). Risk is computed by the gate from the real diff and policy; a change cannot choose its own.

**Threat boundary:** Change Harness is designed to stop agent self-approval, self-generated evidence, check-name forgery, drift between the approved head and the landing tree, and permit replay at R2+; R1 is a conditional risk acceptance and explicitly accepts residual same-operator self-review risk. It does not defend against a malicious code-host administrator, a compromised root key, or a compromised privileged runner; these are explicitly drawn trust boundaries, not silent assumptions. See [RFC 0001](docs/rfc/0001-change-harness.md), [C0 and root](docs/design/authority/c0-and-root.md), and [permit and ledger semantics](docs/operations/gate/permit-and-ledger.md).

## Documentation

- [User guide](docs/user-guide.md)
- [Documentation index](docs/README.md)
- [Program status](docs/program-status.md)
- [Launch gates](docs/operations/gate/launch-gates.md)
- [RFC 0001: Change Harness](docs/rfc/0001-change-harness.md)
- [C0 and root authority](docs/design/authority/c0-and-root.md)
- [Roles and separation of duties](docs/design/admission/role-contract.md)
- [Permit and ledger semantics](docs/operations/gate/permit-and-ledger.md)
- [Glossary](docs/glossary.md)
- [Roadmap](docs/roadmap.md)
- [Review findings](docs/reviews/README.md)

## Community and contributing

Change Harness is part of the [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack); the same trust model covers an agent's actions, documents, and code changes.

When the repository opens, GitHub Discussions, good first issues, a public demo repository, and a design-partner program will be enabled. Until then, security feedback and design-partner contact go through the maintainers.

- [Contributing](CONTRIBUTING.md)
- [Code of conduct](CODE_OF_CONDUCT.md)
- [Governance](GOVERNANCE.md)
- [Security policy](SECURITY.md)
- [Changelog](CHANGELOG.md)

Please do not open public issues for security problems; follow [SECURITY.md](SECURITY.md).

## License

Apache-2.0, with DCO sign-off for contributions.
