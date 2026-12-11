# Page audit: docs/adr/0014-consumer-risk-policy-ownership.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed target (Proposed ADR; §5 and parts of the consumer path have landed; the page still contains a stale "today" section)
Audit state: design-judged
Doc reader: batch4-target-1 (Design Evaluator)
Code verifier: read-only evidence at base; no tests executed
Target labeling: correct as a Proposed target, but mixed in content — the page presents a 2026-11-28 measurement at `8862edf` as "what is actually true today", and that fail-open measurement is no longer true at base.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Proposed, 2026-11-28. ... Baseline: every claim below was measured against `main` at `8862edf` ... synced 2026-11-28." (L3-7) | status/provenance | target/historical | `docs/adr/status.json` records ADR 0014 as Proposed, implementation `partial`; `docs/adr/README.md:44` says "partial #510; ADR 0030 accepted; broader adoption deferred by ADR 0040." The baseline is explicit and dated. | verified | Correct status label; the baseline is historical, not current. |
| C02 | "ADR 0013 binds a C0 approval to `policy_digest`, and defines it as `digest(json.load(base_tree/policies/change-harness.policy.json))`." (L14-18) | schema/authority | current | ADR 0013 L123 defines exactly that expression; `root_approval.load_policy_from_tree` reads that path. | verified | Correct statement of the ADR 0013 contract. |
| C03 | "`root_approval.load_policy_from_tree()` ... reads exactly that one path and nothing else." (L20) | code path | current | `src/change_harness/verification/root_approval.py:85-93` hardcodes `policies/change-harness.policy.json`; `load_policy_from_path` exists separately. | verified | Still true at base. |
| C04 | "`consumer_init.py:88` lists `policies` in `ROOT_OWNED_PATHS`, and the bootstrap never writes a file there." (L21-23) | code path/authority | current | `scripts/consumer_init.py:118` includes `policies`; **but** `POLICY_OVERLAY_FILE = "policies/consumer.policy.json"` (L70) and `contents.setdefault(POLICY_OVERLAY_FILE, render_policy_overlay(repo))` (L2221) means bootstrap now writes a policy overlay under `policies/`. | contradicted | The "never writes" half is stale. The page's §1 says bootstrap refusing to write is correct; the code now auto-generates the file. |
| C05 | "All seven consumer checkouts ... have no `policies/change-harness.policy.json`, and a real run ... returns `base-tree policy is missing` (#394)." (L23-25) | observation | historical | The error is still constructible at base (`root_approval.py:85-93`); the seven-checkout observation is a local measurement at `8862edf` and was not re-run. | historical | Historical observation; no live rerun. The error text remains, though the builder now also offers `--policy`. |
| C06 | "The builder hides the defect because `build_root_approval.py:129` falls back to `--base-repo` and every in-repo drill passes `--base-repo ../change-harness`." (L27-29) | behavior | historical/current | At base `scripts/build_root_approval.py:142` still calls `load_policy_from_tree(base_repo)` and the missing-policy error still recommends `--base-repo` (L150-158); `--policy` was added (L243-250). | verified | The fallback/remedy is still current; the page treats it as the defect, which is correct. |
| C07 | "The verifier reads `<base_tree>/policies/change-harness.policy.json`." (L39) | code path | current | `src/change_harness/verification/verify.py:1700` still defaults to `load_policy_from_tree`; it also accepts an explicit `root_approval_policy_path` (`:1694-1698`). | partial | Default path remains; an explicit policy path was added after the ADR. |
| C08 | "The permit carries a `policy_digest`, already computed from the base tree." (L40) | schema/authority | current | `scripts/trusted_evidence.py:903,1272` computes `digest(policy)`; `spec/admission/schemas/merge-permit.schema.json` requires `policy_digest`; `verification/permit.py` copies it. | verified | The permit side is implemented; the approval side is the target. |
| C09 | "The consumer gate classifies with its own classification policy ... path from `inputs.risk_policy` or the mechanism's policy." (L41-42) | behavior | current | `.github/workflows/change-harness-enforce.yml:73` declares `risk_policy`; `:352,406,953` pass it; `:956` resolves `POLICY_FILE`; `change-harness-pr.yml:44` declares it. | verified | Correct; consumer policy is a first-class input. |
| C10 | "Overlays are add-only on safety ... But `default_risk` and `risk_overrides` are last-writer-wins." (L43-44) | merge semantics | current | At base `policy.py:201` has `_TIGHTEN_ONLY_FIELDS` including `default_risk`; `_strictest_risk` (`:204-217`) takes the stricter value; `risk_overrides` has a demotion guard (`_overlay_override_risk`, `:472-490`, plus cross-pattern holds in `_merge_policy`); `packages.*_risk` is max-merged (`_merge_packages`). | contradicted | The "last-writer-wins" statement is stale at base. #510/#611/#617 landed this. |
| C11 | "a consumer policy can already lower the fail-closed default ... `merged default_risk: R0` ... `random/unknown.bin R0`." (L62-76) | observation | historical | Measured at `8862edf`; at base the demotion guard holds `default_risk` and `risk_overrides`; `tests/contract/policy/test_policy_demotion_guard.py`, `test_policy_overlay_demotion.py`, and `test_policy_demotion.py` exercise the floor. | contradicted | Historical measurement is now false; the §5 fix landed. This is the main stale section of the page. |
| C12 | "The consumer owns its risk classification policy ... additive on the safety direction. The harness keeps only the universal floor, and the approval binds the file the consumer's own gate classified with." (L83-88) | authority/design | target | The floor exists (`policies/default.policy.json`/`universal.policy.json`); the merge guards exist; `risk_policy` is a workflow input; the approval builder/verifier accept explicit policy paths. Consumer ownership/ceremony and the single resolution function are not fully wired. | partial | Target is sound and partially landed; ownership/ceremony and path resolution remain. |
| C13 | §3 "`policy_digest` becomes `digest()` of the consumer's effective classification policy, resolved the same way the consumer gate resolves it ... `resolve_consumer_policy(repo_tree, risk_policy)`"; §4 reads from the base tree. (L120-168) | authority/schema | target | `build_root_approval` has `--policy` (not `--risk-policy`); `verify.py` can take `root_approval_policy_path`; the consumer enforce workflow passes `--root-approval-policy root/risk-policy.overlay.json` (`:1236,1239,1243`), while classification uses `risk_policy`/`policies/consumer.policy.json`. | partial/contradicted | The target resolution function is not implemented as one function. The workflow's hardcoded approval path can differ from the `risk_policy` classification input; see dependency findings. |
| C14 | §5 anti-self-widening rules: `default_risk` max, `risk_overrides` only raise, `packages.*_risk` max. (L170-194) | merge semantics | target | Implemented at base: `_TIGHTEN_ONLY_FIELDS`/`_strictest_risk`; `_overlay_override_risk` + cross-pattern holds; `_merge_packages` max-merges risk fields; tests pin both directions. | verified | The target was implemented, but the page still presents it as missing. |
| C15 | Landing #394 steps 1-7 and the 12-item consumer checklist. (L352-415) | plan/verification | target | Steps 1-2 landed (#510/#611); steps 3-5 partially (`--policy`, `root_approval_policy_path`); step 6 is contradicted by auto-writing `policies/consumer.policy.json`; step 7 (root ceremony digest) and the 12-item consumer checklist were not run. | partial | Update the landing table to mark landed/partial/contradicted items; checklist item 4 remains explicitly unrun. |

## Dependency findings

- **§5 is already implemented, contrary to the page's "today" section.** `src/change_harness/policy/policy.py:201-217` makes `default_risk` tighten-only; `:472-490` guards `risk_overrides`; `_merge_packages` max-merges risk fields. Tests `tests/contract/policy/test_policy_demotion_guard.py`, `test_policy_overlay_demotion.py`, and `test_policy_demotion.py` pin the behavior. The fail-open measurement at L62-80 is a `8862edf` snapshot, not base.
- **The approval/classification path is still inconsistent.** The consumer enforce workflow hardcodes `--root-approval-policy root/risk-policy.overlay.json` (`.github/workflows/change-harness-enforce.yml:1236,1239,1243`), while classification uses `inputs.risk_policy` (`:73,352,956`) and `scripts/consumer_init.py` generates `policies/consumer.policy.json` (`:70,2221`). The consumer docs tell operators to pass `policies/consumer.policy.json` (`docs/operations/start/consumer-root.md:475-525`). Unless the consumer separately creates `root/risk-policy.overlay.json`, the approval and permit can be built under different policies — exactly the defect ADR 0014 exists to close.
- **The builder still recommends the rejected `--base-repo` flow.** `scripts/build_root_approval.py:150-158` tells the operator to point at the harness checkout; the ADR's landing step 5 says `--base-repo` becomes deprecated with a warning. The code has `--policy`, not the ADR's `--risk-policy`; the verifier default still loads from the base tree (`verify.py:1700`).
- **Bootstrap now writes the policy file.** `consumer_init.py:2221` writes `policies/consumer.policy.json` and the overlay docstring cites ADR 0014 (`:1292-1306`). That directly contradicts §1's "bootstrap never writes a file there" and the page's ownership/ceremony model. The generated overlay is floor-bounded and has `demotions: []`, so it is not unsafe, but it is a design/implementation divergence the ADR must resolve.
- **ADR 0030 amendment is real.** The page's "Known gap 4" is superseded by ADR 0030 (Accepted/shipped); the page already records the amendment. No further action beyond keeping the amendment visible.
- **Unverified live item:** issue #394's current state and the seven consumer checkouts were not re-read; the code path and error text remain the evidence. The 12-item consumer checklist (especially item 4, approval digest equals permit digest) has not been run.

## Scorecard

Scale: 1 (poor/absent) to 5 (strong/ready).

| Dimension | Score | Rationale |
|---|---|---|
| Problem validity | 5 | The consumer C0 path and the approval/permit policy mismatch are real and still visible in the workflow paths. |
| Authority/security fit | 5 | Consumer ownership is bounded by the universal floor; the approval binds the policy bytes; the anti-widening rules are implemented. |
| Advancedness | 4 | The monotone-merge semantics and base-tree binding are well designed; the single-resolution function is clean. |
| Dependency readiness | 4 | §5 and tests are ready; the workflow path mismatch, bootstrap write, and missing single resolution are the remaining gaps. |
| Operability | 3 | The 12-item checklist is excellent, but the documented policy path and the hardcoded approval path disagree, which is an operator trap. |
| Alternatives | 5 | Options A-D are compared with security and operational consequences; the `--base-repo` rejection is well argued. |
| Cost/benefit | 5 | High benefit (fixes a real C0 defect and a fail-open class); moderate cost (merge semantics and path alignment already largely paid). |

## Recommendation

**implement-later** (highest priority of this batch).

Prerequisites:

1. Owner/architecture decision on the ownership model: consumer overlay authored/signed by the consumer root, or the generated `policies/consumer.policy.json` explicitly blessed by an ADR amendment.
2. Replace the hardcoded `root/risk-policy.overlay.json` with the same resolved `risk_policy` path used for classification; thread one `resolve_consumer_policy(repo_tree, risk_policy)` through builder and verifier.
3. Make `build_root_approval` use `--risk-policy` (or accept `--policy` with a documented alias) and deprecate `--base-repo` with a warning; make the verifier's default path explicit rather than silently reading the base tree.
4. Resolve the bootstrap contradiction: either stop writing `policies/consumer.policy.json` (restore the root ceremony) or amend §1/§6 to bless the generated overlay and document how it is signed.
5. Run checklist item 4 (approval digest equals permit digest) on a real consumer and record it; update the page's "today" section to mark #510/#611/#617 and the remaining binding gap.
6. Compare the approval's `policy_digest` to the permit's first, then the recomputed value, per the page's step 4 note.

## Architecture Review packet (proposed)

- Packet: **AR-B4T1-02** (proposed; not filed in `decisions/architecture-review.md`)
- Pages/claims: `docs/adr/0014-consumer-risk-policy-ownership.md` C04, C10-C15.
- Decision requested: Approve consumer-owned policy and the one-resolution binding, and decide whether the generated `policies/consumer.policy.json` is the blessed ownership artifact or a bootstrap defect.
- Audit recommendation: implement-later; §5 is already done, so land the binding/ownership alignment next and correct the stale "today" section.
- Prerequisites: owner sign-off on ownership/ceremony; single resolved policy path in workflow, builder, verifier; `--base-repo` deprecation; bootstrap/ADR reconciliation; consumer checklist item 4; `gates.lock` valid for the full-tree path.
- Owner decision: yes (policy ownership and root ceremony are constitutional decisions).
- Evidence: `docs/adr/0014-consumer-risk-policy-ownership.md:35-44,62-80,120-168,170-194,352-415`; `src/change_harness/policy/policy.py:201-217,472-490`; `src/change_harness/verification/root_approval.py:85-93`; `src/change_harness/verification/verify.py:1694-1700`; `scripts/build_root_approval.py:142,150-158,243-250`; `scripts/consumer_init.py:70,118,2221`; `.github/workflows/change-harness-enforce.yml:73,956,1236`; `tests/contract/policy/test_policy_demotion_guard.py`; `docs/adr/status.json` (0014).
