# Change Harness

**Merge agent-authored changes without handing agents the keys.**

English | [简体中文](README.zh-CN.md)

> **Status: design-stage, experimental red mode. Not production-safe.**
>
> v0.1 targets **GitHub.com only**. It implements a split trusted verifier, an App-owned required verdict, cosign-signed evidence and permit, a signed verdict report, and auto-merge with a separate merger identity. The permit ledger is per-run; GitLab/Gerrit adapters and `merge_group` are post-v0.1.
>
> Preview mode means: R0-only auto-merge containment, no per-PR human approval for those R0 docs, no blocking launch gate, and a solo 1-of-1 offline root. R1-R3 auto-merge remains a target gated on reviewer quorum and independent attestation. Use it only on repositories you can restore from scratch. Key loss may be unrecoverable. The App may hold `contents: write` and can push; protection depends on rulesets and audit. LLM reviewers remain prompt-injectable; machine checks must carry the verdict.

## The problem

Agent throughput has outrun controls designed for human throughput.

- **Approval is prose.** "LGTM", labels, PR descriptions, and check names become authority. A workflow inside the PR can often produce the check itself.
- **The approved commit is not the landed tree.** A required check passes on the PR head; a rebase or merge queue produces a different tree. The approval no longer describes what merged.
- **Reviewers are not independent.** Reviewer seats share a vendor, model, or context, so independent review collapses into a second self-report. Tests are edited to pass; the evidence is a boolean the agent asserted.
- **Nobody can reconstruct the decision.** Months later, audit asks who allowed a merge, on what evidence, under which policy version. The answer lives in Slack and expired CI logs.

Existing tools answer "did CI pass?" They do not answer:

> **Was this exact change allowed to land, by which authority, on which tree, with what evidence, and can we verify it later?**

## What Change Harness does

Change Harness is an **admission controller** for source changes. It sits between your agents and your forge.

Target v0.1 pipeline (implemented for GitHub preview):

```text
ChangeSet -> EvidenceBundle -> PolicyDecision -> MergePermit -> Merge -> Receipt
```

- **ChangeSet**: the exact change, identified by base/head trees and patch digest.
- **EvidenceBundle**: signed evidence bound to the exact tree and policy version.
- **PolicyDecision**: deterministic output from OPA/Rego, never prose or labels.
- **MergePermit**: single-use, short-lived authorization bound to the tree that will land.
- **Receipt**: tamper-evident record of what actually landed.

It does **not** write code, review code, run tests, or schedule merges. It composes the agents, CI, policy engine, signing tools, and native merge queue you already use, and adds the authorization and evidence layer they lack.

## What it is — and what it is not

**It is** an admission controller that verifies independently produced evidence, computes risk from the base-tree policy and the real diff, decides with OPA/Rego, issues an exact-tree permit, and records a signed receipt.

**It is not** a coding agent, LLM reviewer, CI runner, merge queue, policy language, signing library, transparency log, identity provider, deploy tool, dashboard, or multi-tenant SaaS. It does not make agents correct or trustworthy. It makes their changes admissible, attributable, and auditable within policy.

v0.1 is **GitHub.com only**. GitLab and Gerrit are design notes, not implementations. Gitee is not supported.

## Why it is different

1. **Exact-head binding.** The verifier binds the PR head, base, and evidence. Merge-group candidate-tree re-gating is post-v0.1.
2. **Verdicts are computed, not asserted.** The gate recomputes digests and verdicts, derives risk from the base-tree policy plus the real diff, rejects test edits as evidence for behavior changes, and treats missing evidence as INCOMPLETE (deny). Agent self-reports are inputs, never authority.
3. **A constitutional root, not a super-admin.** Humans leave per-PR review but retain offline keys, policy, revocation, budget, and freeze. C0 changes (gate, policy, root, agent permissions, signing keys) are hard-failed by the gate; the solo root uses an audited ruleset bypass. RootApproval automation is post-v0.1.
4. **Composition over replacement.** Native merge queues, existing agents, CI, Sigstore, and OPA stay. Seats are roles; adapters are vendors; the gate is one lightweight check, not a platform migration.
5. **Signed receipts, not "proof".** The verdict report is signed and verified before merge. The ledger is currently per-run (`$RUNNER_TEMP`); a protected CAS/DB ledger is post-v0.1.

## Why not just rulesets + CODEOWNERS + required checks?

Use them — but they are not enough:

- They enforce a check **name**, not who produced it or which tree it covered.
- They do not produce a portable evidence bundle or a single-use permit.
- They cannot separate the daily operational loop from the constitutional root.
- They do not carry across GitHub, GitLab, and Gerrit.

Change Harness uses those native mechanisms as the enforcement substrate and adds the missing authorization provenance.

## Status and scope

| Area | Status |
|---|---|
| RFC, threat model, C0/root design, review findings | written |
| JSON schemas for contract, evidence, permit, decision, receipt, root approval | written |
| `ch verify` structural report (head/tree/digest/tests) | working |
| `ch why`, `ch observe` | working: read-only decision audit; `why` explains one decision, `observe` exports the repo's decision trail; neither authorizes a merge |
| Cosign evidence/permit/report verification | working |
| Schema, verifier, report, and ledger tests, CI | working |
| GitHub App installation and check-run write | verified with the adjudicator app |
| Solo 1-of-1 root key and public fingerprint | complete |
| Verify report to App-owned check-run | working |
| Shadow on zeren/doc-harness | policy baseline and live open-PR report done |
| Non-required PR policy shadow report | advisory artifact only |
| App-owned verdict gate | working success/failure path |
| Signed evidence verification (cosign, A1) | working locally |
| Permit issuance and signing | working locally |
| Required verdict check | v0.1 trusted verifier preview; signed report + required verdict + auto-merge |
| Trusted verifier + required verdict | working |
| GitLab/Gerrit adapters | not implemented |
| Local single-use ledger (experimental, single-host) | working |
| Ledger-backed verify report (read-only lookup) | working |
| GitHub-ref permit ledger, append-only receipts | not implemented; per-run local ledger |
| zeren / doc-harness pilot | shadow reports only |

**v0.1 preview:** GitHub.com, R0-only auto-merge containment, C0 root-only, no deploy/release automation, experimental red mode, no blocking launch gate. R1-R3 auto-merge is not enabled until reviewer quorum and independent attestation land.

**Target architecture:** R0-R3 agent-native admission with signed reviewer quorum and standing grants; C0-critical remains per-change root. See `docs/adr/0002-agent-native-authority.md`. R0-only is temporary containment, not the target.

**Not in v0.1:** GitLab/Gerrit implementation, auto-deploy/release, dashboard, multi-tenant SaaS, custom crypto/signing, custom merge queue.

## What is declared but not yet enforced

`root/authority.yaml` describes the intended authority model. **Every field in it is listed below with whether anything actually reads it.** If you are adopting this project, read this table before assuming a protection exists.

Status key:

- **Not implemented** — no code reads this field at all. It is aspiration.
- **Declaration only** — something else enforces an equivalent outcome through a different mechanism. The named field itself is not what does it.

| Item | Status | What actually enforces it |
|---|---|---|
| `autonomy.current_mode` | **Not implemented** | — |
| `autonomy.target` | **Not implemented** | — |
| `autonomy.current_risk_ceiling` | **Not implemented** | `policies/*.policy.json` `risk_ceiling` (different field name, see below) |
| `autonomy.target_risk_ceiling` | **Not implemented** | — |
| `autonomy.human_per_change` | **Not implemented** | — |
| `red_mode.enabled` | **Not implemented** | — Red mode is not a runtime gate; it is a statement of project status |
| `red_mode.experimental` | **Not implemented** | — |
| `red_mode.expires_at` | **Not implemented** | — Nothing checks the date; red mode does not expire on its own |
| `red_mode.no_blocking_launch_gate` | **Not implemented** | — Not a bypass flag; nothing reads it |
| `red_mode.r3_allowlist` | **Not implemented** | — |
| `red_mode.forbid_production_secret_repos` | **Not implemented** | — |
| `red_mode.require_auto_freeze` | **Not implemented** | — |
| `red_mode.require_budget_breaker` | **Not implemented** | — |
| `red_mode.watermark_receipts` | **Not implemented** | — |
| `risk.classes.R0.auto_merge` | **Declaration only** | `policies/*.policy.json` `risk_ceiling: "R0"` + `gate/github/merge_pr.mjs` |
| `risk.classes.R1/R2/R3.auto_merge` | **Declaration only** | Same as R0 — the gate never consults this file |
| `risk.classes.*.blocked_reason` | **Not implemented** | — Free text for humans |
| `risk.classes.C0.requires_root` | **Declaration only** | `root/trust-policy.json` + `scripts/check_trust_policy.py` (doctor, not the merge gate) |
| `seats.*.principals` | **Not implemented** | — The roster is never loaded. Individual attestation principals are checked by `attestation.py` against attestation input, not against this list |
| `seats.*.write` | **Not implemented** | — |
| `constraints.author_may_not_review` | **Not implemented** | — See the warning below |
| `constraints.author_may_not_merge` | **Not implemented** | — |
| `constraints.fixer_may_not_review_own_fix` | **Not implemented** | — |
| `constraints.independent_review.*` (4 flags) | **Declaration only** | `attestation.py` `QuorumPolicy` enforces distinct vendor / model family / framework / context on attestation input |
| `constraints.max_review_seats_per_change` | **Not implemented** | — |
| Whole-file parsing | **Only existence + placeholder scan** | `scripts/doctor.py`, `scripts/pilot_preflight.py` |

### ⚠️ Role separation is NOT enforced in v0.1

`author_may_not_review`, `author_may_not_merge`, and `fixer_may_not_review_own_fix` are **the central claims of this product** — "merge agent-authored changes without handing agents the keys" means little if the same agent can author, review, and merge. **In v0.1 nothing checks them.**

**"Nothing checks them" does not mean "nothing was written".** This is the more dangerous of the two, so be precise about what exists:

| Layer | State |
|---|---|
| `reviewers.py` `role_conflicts()` (line 653) | **Implemented and correct** — checks reviewer≠author, reviewer∉fixers, by principal and by seat |
| `reviewers.py` `orchestrate_review()` (line 819) | The only caller of `role_conflicts`. **Zero production call sites** — 14 of 16 references are in tests; the other two are the definition and the `__all__` export |
| `admission.py` → `attestation.verify_quorum()` (line 361) | This **is** the production admission path. **It takes no `author` argument** — `grep author src/change_harness/admission.py` returns nothing |
| `gate/github/merge_pr.mjs` | Does not read `pr.user.login` — the gate has no notion of who authored the PR |

So the correct statement is not "role separation was never written" — it is **"role separation was written, on a path the merge flow never walks, and the production path has no way to receive an author identity at all."** A reviewer reading only the source would reasonably conclude the check runs. It does not.

If you adopt this today, enforce those three constraints yourself — in workflow permissions, in branch protection, or in review assignment — until the wiring exists.

> **Wiring this up is harder than adding a parameter.** `verify_quorum` cannot receive an author it was never given, and the gate never establishes one. Any fix needs a trustworthy author source first — the plausible candidate is the OIDC caller binding added in `9bb1d9d`.

### The two files do not agree on field names

`root/authority.yaml` and `policies/*.policy.json` describe the same concepts with **different key names**:

| Concept | `authority.yaml` | `policies/*.policy.json` |
|---|---|---|
| Current autonomy level | `autonomy.current_mode` | `autonomy` |
| Target autonomy level | `autonomy.target` | `autonomy_target` |
| Current risk ceiling | `autonomy.current_risk_ceiling` | `risk_ceiling` |
| Target risk ceiling | `autonomy.target_risk_ceiling` | `target_risk_ceiling` |

**The two files are not cross-validated**, and a future cross-check keyed on field name would **silently skip** `current_mode`, `target`, and `current_risk_ceiling` — producing a check that passes without checking anything. Align the names before writing that check.

## Install

Requires Python 3.12 or newer (`requires-python = ">=3.12"` in `pyproject.toml`; a 3.11 interpreter is rejected at install time). The package has no runtime dependencies.

```bash
pip install .
ch --help
```

For development, `pip install -e .` then `make test`. The Makefile uses `python3` when present and falls back to `python`; tests spawn `sys.executable`, so they work on hosts without a `python` shim. CI runs the full suite on Python 3.12, plus a Python 3.11 job that runs the suite from source (`PYTHONPATH=src`, no `pip install`). 3.11 is observed, not supported: `pip install` rejects the package below 3.12.

## Repository layout

```text
root/        constitutional trust anchors, authority, policy, gate pins (C0)
gate/        main-controlled admission tests and production Node merge gate (C0)
spec/v0.1/   JSON schemas
docs/        RFC, C0/root design, review findings, roadmap
upstream/    upstream pins and compatibility notes
src/         package, CLI, and structural verifier
tests/       PR-editable tests; never the hidden oracle
scripts/     pinned gate/CI entrypoints pending extraction into src
integrations/ third-party project registry and extension boundary
tools/       developer and adopter utilities (never a gate home)
policies/    canonical policy
profiles/    verification profiles
.github/     CI and CODEOWNERS
```

## Documentation

- [RFC 0001: Change Harness v0.1](docs/rfc/0001-change-harness.md)
- [C0, embedded root, and trusted gate](docs/design/c0-and-root.md)
- [Author-agnostic admission (ADR 0009)](docs/adr/0009-author-agnostic-admission.md)
- [Root key ceremony](docs/design/root-ceremony.md)
- [Trusted verifier](docs/design/trusted-verifier.md)
- [Historical reports and snapshots](docs/reports/README.md)
- [Signature stack decision](docs/design/signature-choice.md)
- [A1 evidence signing](docs/design/a1-evidence.md)
- [Permit signing](docs/design/permit-signing.md)
- [Production secrets](docs/design/production-secrets.md)
- [Review findings and design fixes](docs/reviews/0001-findings.md)
- [Roadmap](docs/roadmap.md)
- [Machine-checked plan DAG](docs/plan.json)
- [v0.1 release notes](docs/releases/v0.1.md)
- [Project status](docs/status.md)
- [Shadow baseline 2026-11-22](docs/shadow/2026-11-22-baseline.md)
- [Live shadow 2026-11-22](docs/shadow/2026-11-22-live.md)
- [v0.1 roadmap issue](https://github.com/Agentic-Harness-Stack/change-harness/issues/1)

## Evaluate and contribute

This is design-stage, but there is an install path: `python -m venv .venv && pip install -e .` then `ch --help` (see [Install](#install) above and `docs/operations/install.md`). The enforcement path is preview-only (R0 auto-merge containment); the useful evaluation path is to read the RFC and review findings, then challenge the threat model.

Good issues:

- a concrete gate bypass or replay path;
- a misclassified C0 path;
- a cross-forge semantic gap;
- a reviewer prompt-injection scenario;
- a cost blowup path in merge queues.

Project and community files: [Contributing](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md), [Governance](GOVERNANCE.md), [Maintainers](MAINTAINERS.md), [Changelog](CHANGELOG.md).

Security issues: do not open a public issue. See [SECURITY.md](SECURITY.md). The project currently has one maintainer (solo root); responses may be slow. That is a known trade-off, not a disappearance.

## License

Apache-2.0. Contributions use DCO sign-off.
