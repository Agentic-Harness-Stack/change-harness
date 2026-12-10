# Review Findings and Design Fixes (RFC 0001)

> Historical review snapshot. Findings reflect an earlier HEAD; current authority is ADR 0040 (v0.1) and ADR 0041-0044 (target).


- Date: 2026-11-22
- Scope: architecture, embedded root/security, verification/cost, adversarial review
- Status: findings accepted into design; GitHub repo creation is pending the P0 fixes below

## Verdict

The direction is sound, but the first draft was not safe enough to create the public repo:

- Embedded `root/` was declared C0 but had no root-approval artifact.
- The verdict check could be produced by a PR-editable workflow.
- Permit and EvidenceBundle could be schema-valid while unsigned or unbound.
- The ledger ref was not protected and the "CAS" primitive was underspecified.
- `contents: write` is not merge-only; GitHub has no such scope.
- Auto-revert had no post-merge signal because deploy/release is out of scope.
- `upstream/pins.yaml` was a Markdown table in a `.yaml` file.
- The cost model ignored merge-queue amplification and evidence regeneration.

The fixes below are part of v0.1, not optional polish.

## P0 fixes

### 1. Root approval is an artifact

Add `spec/admission/schemas/root-approval.schema.json`.

C0 changes require:

```text
root_approval = DSSE({
  repo, base_sha, head_sha, result_tree_sha,
  c0_paths_digest, policy_digest, epoch, nonce,
  approved_at, expires_at, root_key_id
})
```

The gate verifies it before issuing a permit when the base-tree C0 set is touched. The offline signing ceremony is documented in `docs/design/authority/c0-and-root.md`.

### 2. Trusted gate and App-owned check

- The `change-harness/verdict` check-run is created by the Change Harness App, not by a reusable workflow.
- If a workflow is used, it only returns data; it must not create the required check.
- `root/gates.lock` is loaded from the base/main tree, never from the PR head.
- C0 detection uses `git diff base...head` and the base-tree C0 list; contract claims cannot downgrade risk.
- A PR that touches C0 paths is refused before policy evaluation unless a valid root approval is present.

### 3. Forge-side protection

Use rulesets/CODEOWNERS for:

- `root/**`;
- `.github/workflows/**`;
- `core/gate/**`;
- `spec/**` for permit/evidence schemas;
- `upstream/pins.yaml`;
- ledger branch.

No App bypass actor. One dedicated break-glass human identity only. Required code-owner review on `root/**`. Linear history, no force-push, no deletion.

Residual risk: a ruleset/admin compromise or App key leak still yields total control. Daily drift detection compares the live ruleset/App installation to `root/forge.lock`; drift bumps epoch and invalidates permits.

### 4. Permit and evidence bindings

Add to `MergePermit`:

- `contract_digest`;
- `app_id`, `installation_id`;
- `check_run_id`, `ci_oidc`;
- `risk_class` (computed, not author-declared);
- `revocation_digest`;
- `test_set_digest`;
- `ledger_seq`;
- `upstreams`;
- required `head_tree_sha`, `result_tree_sha`, `gate_digest`, `merge_group_ref`, `consumption_slot`, `signatures`.

Add to `EvidenceBundle`:

- top-level DSSE envelope and gate signature;
- `contract_digest`;
- `ci_oidc` (issuer, subject, repo_id, run_id, attempt, workflow_ref, ref, sha);
- `test_set_digest`;
- `retries`, `attempt`, `skip_cap`;
- required `failed==0` for PASS;
- separate `producer_claims` and `gate_verdict`;
- required JUnit/log/coverage/mutation digests where the risk class requires them.

### 5. Two-phase permit and merge queue

- **Admission permit**: issued after policy allow, short TTL, binds head/evidence.
- **Consumption permit**: issued at `merge_group`, binds the candidate/result tree, TTL measured from queue-head creation.
- Recompute the candidate tree at consumption; `result_tree_sha` is mandatory.
- If main moves, re-gate; never reuse a head-only permit for a different merge tree.
- Merge queue and `merge_group` runs have separate budgets and evidence caching keyed by `(tree_sha, policy_digest, verifier_image_digest)`.

### 6. Ledger

- Put the ledger on a protected branch/ref with no force-push and no deletion.
- The App is not a bypass actor.
- A fast-forward-only commit chain is the CAS: one successor wins; a competing update fails.
- Record `issued -> consumed -> merged` with idempotency keys; the merge API is called only after consumption.
- A separate ledger signer key should not be held by the merge App if feasible.
- State the residual honestly: with `contents: write`, the App can push; protection depends on rulesets and audit. If the platform cannot enforce this, the ledger is tamper-evident, not tamper-proof.

### 7. `contents: write` semantics

GitHub has no merge-only `contents` permission. The App can push branches.

Mitigation:

- separate adjudicator App (`checks: write`, read-only contents) from merger App (`contents: write`);
- merger App never enters agent context;
- `root/` and ledger protected by rulesets;
- all pushes audited; any push outside the merge path is an incident;
- docs use "merge credential" not "merge-only credential".

### 8. Auto-revert

Deploy/release is out of scope, so "canary" must be defined as post-merge CI/regression signal, not production canary.

v0.1 auto-revert triggers:

- post-merge required check fails on main;
- main-broken incident;
- a signed root freeze.

If no post-merge signal exists, auto-revert is not claimed. Canary is a post-v0.1 feature.

### 9. Risk class is computed

- The gate computes risk from the base-tree policy and the real diff.
- `ChangeContract.risk_class` is a claim, not authority.
- A mismatch between contract and computed risk is DENY, never an upgrade/downgrade.
- `scope.excluded_paths` cannot subtract C0 paths.
- All `policy/**` is C0; changing the policy that classifies policy is not R2.

### 10. Root 1-of-1 safeguards

- Offline FIDO2/PIV/hardware key; air-gapped ceremony.
- Pre-published successor key in `trustees.yaml`.
- Encrypted offline backup; quarterly restore drill.
- Shamir split for recovery only.
- A freeze token that does not require the offline key: a signed freeze file on a protected ref plus App suspension.
- Automatic degrade to shadow after N days of root inactivity.
- Incident playbook: rotate App key, uninstall App, revert, reissue root key.
- Document explicitly: loss of the only root key may be unrecoverable.

### 11. Upstream pins

Replace the Markdown table with machine-readable YAML:

```yaml
version: 1
upstreams:
  - id: gh-aw
    repo: github/gh-aw
    ref: <tag-or-sha>
    commit: <40-hex>
    digest: sha256:<64-hex>
    seam: safe-outputs-authorization
    channel: production
    owner: ralf003
    last_verified: 2026-11-22
    expires: 2026-12-22
```

Rules:

- Missing commit/digest/owner fails CI.
- `upstream/compatibility.json` is a single tested tuple in v0.1, not a combinatorial matrix.
- Recorded fixtures are the default; live canaries only for cosign and the GitHub API version header.
- Drop unused upstreams and the experimental channel from v0.1.

### 12. Cost model

Replace the optimistic per-PR cap with measured, tiered caps:

- separate budgets: PR gate, merge_group re-gate, canary/upstream watch, LLM tokens, storage;
- max queue depth;
- max retries/head;
- max evidence regenerations/change;
- evidence cache keyed by tree/policy/verifier;
- hard USD/day and USD/PR caps;
- gate wall-clock cap;
- cost receipt per job.

At 85% budget, degrade to deterministic-only; at 100%, pause auto-merge. Humans may still merge only if the ruleset does not require the paused check; otherwise the system is unavailable by design.

### 13. Red mode

Even without a launch gate, v0.1 must carry:

- `experimental: true` watermark on every receipt;
- `red_mode` block in `root/authority.yaml` with an expiry;
- R3 allowlist;
- `forbid_production_secret_repos`;
- mandatory auto-freeze and budget breaker;
- daily audit reminder.

## Acceptance criteria

- 20/20 negative fixtures DENY: PR body approval, fake check, stale head, replay, stacked parent, C0 without root, test-change evidence, unsigned permit.
- 0/50 C0 fixtures auto-merge.
- Exactly 1 of N concurrent permit consumptions succeeds.
- 100% of permits have required signatures and tree bindings.
- p95 gate <= 120s for metadata path.
- Shadow decision agreement >= 95% on R0-R2 over two weeks.
- Revert drill <= 15 minutes.
- Cost per merged change measured and under the agreed cap.
- No automatic deploy/release.

## Remaining residual risks

- Solo 1-of-1 root is a single point of failure and coercion.
- Embedded root shares a repo with product code; separation is logical, not physical.
- GitHub App merge credentials can push; protection depends on rulesets.
- LLM reviewer judgment can be prompt-injected; machine checks carry the verdict.
- Red mode is explicitly not production-safe.
