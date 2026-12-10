# RFC 0001: Change Harness v0.1

> Historical RFC/proposal. It is not current enforcement; ADR 0040 is current and ADR 0041-0044 are target.


- Status: Draft (review fixes applied)
- Date: 2026-11-22
- Owners: ralf003
- Related: Agentic Harness Stack, zeren, doc-harness
- Review fixes: [docs/reviews/archive/0001-findings.md](../reviews/archive/0001-findings.md)
- C0/root design: [docs/design/authority/c0-and-root.md](../design/authority/c0-and-root.md)

## 1. Summary

Change Harness is an admission controller for source changes. It does not write code, review code, run tests, or schedule merges. It verifies independently produced evidence, applies a deterministic policy, issues a single-use merge permit bound to an exact tree, and records the landed result.

The product thesis is:

> **Agents can replace developers, reviewers, and operators. They cannot replace principals.**
>
> Humans leave the daily operational loop, but retain the constitutional root: keys, policy, revocation, budget, emergency stop, and final accountability.

## 2. Confirmed decisions

| Decision | Value |
|---|---|
| Repository | One repository: `change-harness` |
| License | Apache-2.0 + DCO |
| First forge | GitHub.com |
| Second forge | GitLab (design only in v0.1) |
| Third forge | Gerrit (design only in v0.1) |
| Deployment | GitHub App + required check + reusable workflow |
| Autonomy | L5, no human per-PR approval |
| Risk ceiling | R0-R3 auto-merge |
| Root | Embedded `root/`, 1-of-1 solo trustee, offline key |
| C0 | Root-controlled, never auto-merged |
| Deploy/release | Out of scope for v0.1 |
| Launch mode | Experimental red mode; no blocking launch gate |
| Cost | Strict budget, circuit breaker, no five-agent fanout |
| Reviewer seats | Configurable; defaults Kilo, Workbuddy, Qwen, Doubao, OpenClaw |

## 3. Goals

1. Make agent-authored changes admissible without per-PR human approval.
2. Bind every merge decision to an exact tree, policy version, authority set, and evidence root.
3. Support a single-use, expiring, revocable merge permit.
4. Record an append-only, replayable receipt of what actually landed.
5. Keep C0 changes under human root control.
6. Reuse existing agents, CI, policy engines, signing, and native merge queues.
7. Make zeren and doc-harness more efficient by replacing duplicated gate scripts with one policy-driven control plane.

## 4. Non-goals

- Not a coding agent, reviewer, or model.
- Not a CI runner, artifact store, or merge queue.
- Not a general policy language.
- Not a signing library, transparency log, or identity provider.
- Not a multi-tenant SaaS in v0.1.
- Not automatic deploy or release in v0.1.
- Not GitLab/Gerrit implementation in v0.1.
- Not a dashboard-first product.

## 5. Architecture

```text
Reviewer seats (configurable adapters)
  Kilo / Workbuddy / Qwen / Doubao / OpenClaw / Hermes / Codex / Claude Code
        |
        v
Attestations + EvidenceBundle
  in-toto Statement + DSSE + Sigstore + CI OIDC
        |
        v
Change Harness gate
  1. verify schema/digests/signatures
  2. verify reviewer-seat independence and authority
  3. detect C0
  4. evaluate OPA policy
  5. issue MergePermit
        |
        v
Native forge execution
  GitHub merge queue / merge_group / expectedHeadOid
        |
        v
Receipt + Ledger
  append-only git ref, signed JSON
        |
        v
Post-merge CI/regression signal / auto-revert / root freeze
```

v0.1 has no deploy/release automation. "Canary" here means a post-merge required check or regression signal, not a production deployment. If no post-merge signal exists, auto-revert is not claimed.

### 5.1 Planes

| Plane | Responsibility |
|---|---|
| Identity | principals, seats, app installations, short-lived tokens, OIDC |
| Policy | signed OPA bundles, risk classes, C0 detection |
| Evidence | in-toto/DSSE bundles, CI results, test/mutation/scan attestations |
| Admission | decision, permit issuance, revocation, epoch |
| Execution | forge adapter, native queue, merge observation |
| Ledger | append-only receipts, replay, audit export |
| Cost | budgets, routing, circuit breaker, cost receipts |

## 5.2 Review corrections

The first review found several load-bearing gaps. These are mandatory:

- C0 requires a signed `RootApproval` artifact, not just a policy constant.
- The verdict check is created by the App, not a PR-editable workflow.
- C0 detection uses the base-tree C0 list and the real diff; contract risk is a claim.
- `contents: write` is not merge-only; separate adjudicator and merger identities are preferred.
- Permit and EvidenceBundle require signatures, contract digest, CI OIDC, tree bindings, and epoch/revocation bindings.
- Permits are two-phase: admission and consumption at `merge_group`.
- Ledger uses a protected branch/ref and fast-forward CAS; it is tamper-evident, not tamper-proof.
- Upstream pins are machine-readable and fail CI when unpinned.
- Cost caps include merge-queue amplification, retries, evidence regeneration, and storage.
- Red mode is explicitly not production-safe and carries `experimental: true` on receipts.

See [review findings](../reviews/archive/0001-findings.md) and [C0/root design](../design/authority/c0-and-root.md).

## 6. Domain model

### 6.1 Entities

| Entity | Description | Key invariants |
|---|---|---|
| `Principal` | human, agent, service, or organization | one accountable principal per action |
| `Seat` | named governance slot | reviewer/verifier/merger are distinct; author and fixer are not seats |
| `AuthorityGrant` | scoped authority | can only narrow, never amplify; TTL and epoch |
| `ChangeSet` | exact change | base/head tree and patch digest are immutable |
| `ChangeContract` | declared intent/risk/evidence/rollback | is untrusted input; risk is computed from policy and diff |
| `Attestation` | signed claim by a seat | bound to subject digest, seat, model, policy |
| `EvidenceBundle` | content-addressed evidence | subject tree must equal tested tree |
| `PolicyDecision` | deterministic decision | replayable; default deny |
| `MergePermit` | single-use authorization | bound to exact tree, policy, evidence, nonce |
| `Receipt` | landed result (historical term; see LandingReceipt in ADR 0045) | records actual landed tree; no embedded signature (ADR 0020) |
| `Revocation` | key/agent/permit revocation | monotonic epoch |

### 6.2 State machine

```text
DRAFT
  -> EVIDENCE_PENDING
  -> EVIDENCE_READY
  -> POLICY_ALLOW | POLICY_DENY | POLICY_ESCALATE
  -> PERMIT_ISSUED
  -> QUEUED
  -> MERGED
  -> RECEIPT_RECORDED

Any state -> REVOKED | EXPIRED | FAILED
```

Rules:

- `PERMIT_ISSUED` is not merge authority until consumed.
- `QUEUED` requires the forge to test the exact candidate tree.
- `MERGED` requires `landed_tree == permit.result_tree_sha`.
- A base/head/policy/epoch change invalidates the permit.

## 7. Seats and authority

### 7.1 Default seats

| Seat | Default occupant | Authority |
|---|---|---|
| `primary_reviewer` | Kilo | review, attest |
| `adversarial_reviewer` | Workbuddy | adversarial/security review, attest |
| `contracts_reviewer` | Qwen | spec/contract review, attest |
| `docs_reviewer` | Doubao | docs/rules review, attest |
| `verifier` | deterministic service | execute trusted checks, attest |
| `merger` | Change Harness | consume permit, merge |
| `root` | human trustee | C0, keys, revocation, freeze |

### 7.2 Configurable adapters

Seats are roles; adapters are implementations.

```yaml
seats:
  primary_reviewer: { role: review, adapter: kilo }
  adversarial_reviewer: { role: adversarial, adapter: workbuddy }
  contracts_reviewer: { role: contracts, adapter: qwen }
  docs_reviewer: { role: docs, adapter: doubao }
```

Users may replace adapters with Hermes, Codex, Claude Code, OpenHands, or internal agents. An adapter must implement `AgentPort` and emit signed attestations. Author and fixer are not governance seats: any principal with forge write access may open or update a change, and its identity is not an admission input.

### 7.3 Independence

Reviewer independence is defined among reviewers only. An attestation records:
> Historical note (2026-12-10): the independence model below is superseded in
> part by ADR 0009 and the current role contract. `Attestation` has no
> credential or trust-domain fields, so those dimensions are not verified by the
> current gate; vendor/model/framework/context are self-reported unless
> provenance-signed. ADR 0045 adds the coverage/`claimed` vs `verified`
> distinction. This RFC remains historical, not current guidance.


- principal, seat, and app ID;
- credential and key id;
- trust domain and context isolation claim;
- vendor, model family and version, framework and version, with provenance;
- tool permission manifest;
- prompt/policy digest.

Two reviewer seats are independent only if they differ in principal, seat, credential, and trust domain. The same tuple counts once. Vendor, model-family, framework, and context claims are provenance-aware: provider- or gateway-signed claims may support independence, framework-signed claims count only for a trusted framework, and self-reported or unknown claims do not establish independence or relax the verifiable tuple.

There is no author-framework inequality requirement. The author's and fixer's identity, vendor, model family, framework, and context are not inputs. Self-review prevention is out of scope: the gate does not resolve the author, so a deployment that requires that separation must add a separate org policy with an auditable author binding. A reviewer cannot also be the merger for the same change.

## 8. Root and C0

### 8.1 Embedded root

v0.1 uses one repository with a protected root directory:

```text
change-harness/
  root/
    trustees.yaml
    authority.yaml
    policy/
    gates.lock
    revocations/
```

- `root/` is C0.
- Private keys are never in the repository; they are offline.
- The repository contains only public keys, signed policy bundles, and pins.
- The solo root is 1-of-1: ralf003 with an offline hardware key and encrypted backup.
- The schema supports later upgrade to 2-of-3 without changing the model.

### 8.2 C0

C0 means any change that can alter what the system may do or how it decides:

- `.github/workflows/**`, `.github/actions/**`;
- gate/verifier code;
- `.kilo/agent/**`, agent permission manifests;
- `root/**`, policy bundles, authority table;
- signing keys and key references;
- App permissions/installations;
- required checks, rulesets, branch protection;
- evidence/permit schemas, C0 path list;
- auto-merge allowlists;
- evidence retention policy;
- deploy/release authority.

C0 changes require the root principal, even at L5. They are never auto-merged by agents.

Policy is layered:

| Layer | Example | C0? |
|---|---|---|
| Constitution | autonomy ceiling, C0 list, seat rules, root | yes |
| Policy pack | risk paths, evidence requirements, thresholds | usually R2; C0 if it changes authority/auto-merge scope |
| Operational config | budgets, timeouts, labels | no |

The test: if a policy change can expand what agents may auto-merge, weaken evidence, or alter C0, it is C0.

## 9. Evidence, permit, and ledger

### 9.1 EvidenceBundle

Use in-toto Statement in a DSSE envelope, signed with Sigstore/cosign. The subject is the exact git tree.

Required groups:

- subject: repo, change, base/head/tree/patch digest;
- policy: policy digest, engine version, risk class;
- producer: seat, vendor, model, framework, prompt digest;
- verifier: verifier ID, image digest, independence;
- execution: runner, commands, exit codes, log hashes;
- tests: suite, counts, exact head, trusted test set;
- coverage and mutation;
- attestations and signatures;
- verdict: PASS/FAIL/INCOMPLETE.

Rules:

- A test changed by a behavior-bearing PR is not evidence.
- Hidden tests or base-tree tests are required for behavior changes.
- Missing evidence is INCOMPLETE, which blocks.
- Flaky is not pass.
- The gate recomputes digests and verdicts; it never trusts an agent boolean.

### 9.2 MergePermit

```text
permit_id, nonce, repo, change,
base_sha, head_sha, head_tree_sha,
result_tree_sha, merge_group_ref,
policy_digest, gate_digest,
evidence_bundle_digest, authority_set_hash,
epoch, issued_at, expires_at, consumption_slot
```

Invariants:

- single use via compare-and-swap;
- TTL <= 10 minutes;
- all fields revalidated at merge;
- any base/tree/policy/epoch change invalidates;
- landed tree must equal `result_tree_sha`;
- revoked keys invalidate permits with an older epoch.

### 9.3 Ledger

v0.1 uses a fast-forward-only git ref in the repository or a dedicated ledger ref:

```text
refs/change-harness/ledger
```

Each consumption is a signed JSON receipt. Compare-and-swap on the ref enforces single use. There is no database in v0.1.

Ports:

```text
LedgerPort: append, get, compare_and_swap, export, verify
StateStorePort: get, put, watch
```

Later implementations may use Postgres, Tessera, or Rekor without changing the core.

## 10. GitHub adapter

### 10.1 Permissions

```text
metadata: read
contents: write        # GitHub has no merge-only contents scope; the App can push
pull_requests: write
checks: write
actions: read
administration: read
members: read
```

No `workflows: write`, no `secrets:*`, no broad PAT. The App private key is never exposed to an agent.

**Important:** `contents: write` is not merge-only. Use separate adjudicator and merger Apps where possible, never put the merger credential in agent context, protect `root/` and the ledger ref with rulesets, and audit every push. If the platform cannot enforce this, the ledger is tamper-evident, not tamper-proof.

### 10.2 Required check

- Check name: `change-harness/verdict`.
- Ruleset requires the check by `integration_id`/App ID, not by name only.
- Check-run `head_sha` must equal the permit head.
- The check cannot complete without a verified bundle.
- The check is produced for both `pull_request` and `merge_group`.

### 10.3 Merge

- Use the native GitHub merge queue.
- Use `expectedHeadOid` where available.
- Trigger on `merge_group`; the queue head differs from the PR head, so recompute the candidate tree and re-gate.
- `dismiss_stale_reviews_on_push` and `require_last_push_approval` are enabled.
- The merge API must receive the permit and expected head; stale head fails.
- Stacked PRs: every commit in `base..head` must belong to the PR; no auto-merge from a non-main base.
- Fork PRs: no secrets, no auto-merge, maintainer adoption required.

### 10.4 Webhooks

- Verify HMAC on the raw body.
- Reject timestamp skew.
- Check installation target ID.
- Deduplicate `X-GitHub-Delivery`.
- Re-read state from the API; never trust a single event as truth.

## 11. GitLab and Gerrit (design only)

### GitLab

- MR -> ChangeSet; approvals/pipelines -> EvidenceBundle; merge/train -> permit-bound action.
- External status checks are Ultimate-only; probe license/tier. On lower tiers use a required pipeline job, and fail closed if the gate cannot be expressed.
- Merge trains rebuild the candidate tree; re-verify.
- CI JWT via `id_tokens`, not legacy tokens.

### Gerrit

- Change + PatchSet -> ChangeSet revision; label votes/submit requirements -> evidence.
- `Change-Id` is the stable key, not the numeric change.
- Prefer submit requirements over label votes.
- Checks plugin availability/version is capability-probed; fallback to `Verified` plus a structured comment digest.
- `submitWholeTopic` is atomic; the whole topic is one unit.

## 12. Upstream reuse and continuous absorption

Change Harness integrates, not forks.

| Upstream | Stable seam | Do not depend on |
|---|---|---|
| gh-aw | safe-outputs authorization OIDC, decision_evidence, public outputs | compiler internals, lockfile internals, prompts |
| Claude Code Action | PR/check/status, OIDC | internal prompts |
| Copilot coding agent | PR/check API, rulesets | proprietary internals |
| OpenHands/Codex | PR/check/artifact | runtime internals |
| PR-Agent/CodeRabbit/Greptile | JSON/SARIF findings | prose comments |
| Sigstore/cosign | bundles, DSSE, verification | Rekor internals |
| in-toto/SLSA | statement/predicate | custom formats |
| OPA/Conftest | Rego bundle eval | custom DSL |
| GitHub merge queue | merge_group, expectedHeadOid | custom queue |
| Tessera/Rekor | receipts/inclusion proofs | custom Merkle |

### Version channels

| Channel | Use | Policy |
|---|---|---|
| production | production | pinned release/commit; conformance green |
| canary | pre-production | latest release; daily/weekly shadow; failures open issues |
| experimental | research | upstream main; weekly; evaluate only |

Every EvidenceBundle and MergePermit records upstream versions for replay.

### Upstream watch

- `upstream/pins.yaml`: repo, version, commit, digest, owner.
- `upstream/compatibility.json`: tested combinations.
- `.github/workflows/upstream-watch.yml`: weekly release/advisory check.
- Recorded fixtures for most tests; live canary weekly.
- Bump PRs are never auto-merged if gate-critical.
- Security advisory: assess within 24h, mitigate within 72h.
- Breaking change: fix within one release cycle.
- New capability: evaluate monthly.
- Upstream-first: patch locally only for 30 days, then remove.

## 13. Cost model

At the current ~90% Actions alert, cost is a correctness constraint.

Principles:

- One lightweight gate job; <=2 job-minutes per admitted PR.
- Consume existing Kilo/agent check-runs; do not re-run models.
- At most two review seats per PR; escalate only on findings, R2+, security, disagreement, or sampling.
- Docs-only path has a near-zero-minute path.
- Heavy tests run on ephemeral self-hosted runners; signing and merge stay on GitHub-hosted.
- Hard budget and circuit breaker.
- At 85% budget, degrade to deterministic-only; at 100%, pause auto-merge; humans may still merge.

Budget baseline (proposal, measure later):

```yaml
per_change:
  R0/R1: 0.25 USD
  R2: 0.90 USD
  R3: 2.00 USD
monthly:
  actions: 120 USD
  llm: 150 USD
  storage_egress: 15 USD
```

Every job/seat call records `repo, pr, head, run, minutes, tokens, api_calls, storage, total_usd, routing_decision`.

## 14. Migration from zeren and doc-harness

Replace:

- `tools/agent_gate_common.py`
- `tools/review_gate.py`
- `tools/guardian.py`
- `repo_guardian.py`
- duplicate `review-gate.yml`, `guardian.yml`, `maintenance.yml`

Keep:

- `check_commits.py`
- `check_docs_metadata.py`
- `check_links.py`
- `validate_specs.py`
- `check_licenses.py`
- `generate_sbom.py`
- `build_project_map.py`
- `smoke_api.py`

Migration:

1. Freeze gate changes; create `root/`; fix the known P0s.
2. Install the App; add `change-policy.yml`; run shadow.
3. Dual-run old and new gates; compare decisions for two weeks.
4. Flip the required check; keep the old gate for rollback.
5. Delete duplicate scripts; keep domain checks and policy packs.
6. Rollback = ruleset edit only.

## 15. Security and threat model

Threats and controls:

| Threat | Control |
|---|---|
| PR body/label/comment approval prose | never policy input; signed attestations only |
| Check-name spoofing | app ID/integration ID + head SHA + run ID |
| Stale head/rebase | tree-bound permit; re-gate on new tree |
| Stacked PR smuggling | full base..head attribution; no auto-merge off main |
| Self-certified evidence | CI OIDC + gate-side recomputation |
| Test gaming | reject test changes as evidence; hidden tests; mutation |
| Agent collusion | distinct trust domains; randomized seats; blind verdicts |
| Prompt injection | PR text is data; no execution; structured outputs |
| Secret exfiltration | no secrets in agent context; egress allowlist; scanning |
| Supply chain | SHA-pinned actions; SBOM/provenance; dependency review |
| Replay | nonce + CAS ledger + TTL + epoch |
| Bot loops | rate limits, circuit breaker, cooldown |
| Gate self-modification | C0 root; trusted gate from main; pinned digest |
| Root/key compromise | offline key, 1-of-1 solo, backup, break-glass |

The experimental red mode is explicitly not claimed production-safe.

## 16. v0.1 acceptance

- One repository, embedded `root/`, 1-of-1.
- GitHub App and `change-harness/verdict` required check.
- Exact tree/patch/policy binding.
- Single-use permit with CAS ledger.
- App ID and head SHA verification.
- C0 root enforcement.
- EvidenceBundle with in-toto/DSSE/Sigstore.
- Test changes rejected as evidence for behavior changes.
- Hidden tests/mutation for R1+.
- Auto-freeze, auto-revert, budget circuit breaker.
- zeren/doc-harness shadow and cutover.
- No GitLab/Gerrit implementation, no deploy/release.

## 17. Open decisions

None blocking. Defaults:

- Solo root 1-of-1, embedded.
- L5 all-risk, experimental red mode.
- Actions budget baseline above, measured and adjusted.
- R3 has no mandatory soak in red mode; canary/auto-revert remain.
- Repository under the current organization; neutral org later if external maintainers join.
