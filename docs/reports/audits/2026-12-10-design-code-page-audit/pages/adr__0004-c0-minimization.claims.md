# Page audit: docs/adr/0004-c0-minimization.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (still-in-force principles, an explicitly historical §Decision inventory, current policy/reference config, and a target-only ADR 0044 note)
Audit state: claims-extracted
Doc reader: Doc Reader (batch 2, doc 2)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "the no-lowering condition, and the `default_risk: C0` backstop remain in force." (L5-L6) | policy | current | candidate: policy no-lowering control; `default_risk` | pending | Still in force; not superseded by ADR 0036. |
| C02 | "The explicit C0 inventory in §Decision is historical" (L7) | status/scope | historical | candidate: §Decision inventory | pending | Page self-labels the list historical. |
| C03 | "sets C0 **by classification** to `root/**`, `spec/**`, and `.github/workflows/**`." (L8-L9) | classification | current | candidate: policy `c0` patterns | pending | Three-pattern set from ADR 0036/0040. |
| C04 | "Gate code, policy material, profiles, trusted scripts, tools, build inputs, and test-execution hooks are R2" (L9-L11) | classification | current | candidate: policy `r2` rules | pending | Named categories; hooks overlap C09. |
| C05 | "files in `GATE_SCRIPT_FILES` are pinned, so changing one moves `root/gates.lock` and is C0 **by composition**." (L10-L12) | classification/behavior | current | candidate: `GATE_SCRIPT_FILES`; lock generator | pending | Composition mechanism. |
| C06 | "Lockfiles and most agent configuration are R2 and are not currently pinned; truth documents are R3." (L12-L13) | classification | current | candidate: policy R2/R3 rules; pin set | pending | "most"/"currently" are temporal. |
| C07 | "The policy declares `risk_ceiling: R3` as the target; the reference deployment is `current_risk_ceiling: R0`." (L13-L15) | config | target + current | candidate: policy `risk_ceiling`; `root/authority.yaml` | pending | Two carriers; test both. |
| C08 | "ADR 0044 records target-only adjudicator and merger authority and does not change current classification." (L15-L16) | authority/status | target | candidate: ADR 0044 merge authority | pending | Target-only marker. |
| C09 | "The admission-import and executable-hook pin closure is an open follow-up, not a solved control." (L16-L17) | status/open | current | candidate: pin coverage; admission import closure | pending | Explicit unresolved gap. |
| C10 | "C0 is exactly `root/**`, `spec/**`, and `.github/workflows/**`" (L25) | classification/amendment | current | candidate: amendment table; policy `c0` | pending | "exactly" makes exhaustiveness testable. |
| C11 | "New executables must be pinned, explicitly allowlisted, or fall to the C0 backstop." (L25) | behavior/policy | current | candidate: registration check; `default_risk` | pending | Three allowed dispositions. |
| C12 | "requires known non-C0 top-level paths to be explicitly tiered; keeps the no-root preview and R0-only containment." (L26) | policy/live-control | current | candidate: policy tier coverage; `root/authority.yaml` | pending | ADR 0040 confirmation. |
| C13 | "Records the adjudicator and merger split and permit-based merge authority." (L27) | authority | target | candidate: ADR 0044; merge permission path | pending | Target-only. |
| C14 | "C0 protects the decision boundary; it is a constitutional class, not a directory inventory." (L31-L32) | classification/rationale | current | candidate: C0 classification design; ADR 0045 language rule | pending | "constitutional" constrained by ADR 0045. |
| C15 | "Do not lower protection until admission, reviewer quorum, deterministic verification, merge-queue/candidate-tree recheck, and the secret/environment boundary are wired and independently tested." (L33-L35) | constraint/timing | current | candidate: admission, quorum, verifier, merge queue, secret boundary | pending | Five preconditions; "reviewer quorum" vs "agent quorum" L120. |
| C16 | "`default_risk: C0` remains the fail-closed backstop for any path no lower rule names." (L36-L37) | policy/behavior | current | candidate: `default_risk`; classifier | pending | Fail-closed. |
| C17 | "Moving a path between C0 and a lower tier, or removing a C0 rule, is a policy change requiring root approval." (L38-L39) | process/authority | current | candidate: policy approval path | pending | Root-approval requirement. |
| C18 | "A pin move is C0 by composition through `root/gates.lock`, not by a growing C0 glob." (L39-L40) | classification/behavior | current | candidate: `root/gates.lock` | pending | Explicit mechanism. |
| C19 | "The explicit C0 file/directory inventory in §Decision, including `.github/**` (only `.github/workflows/**` is C0 now), `scripts/**`, `policies/**`, `profiles/**`, `Makefile`, `pyproject.toml`, `AGENTS.md`, `SECURITY.md`, `.kilo/**`, `kilo.json`, lockfiles, build/test execution hooks, and the named gate-critical `src/change_harness/` modules." (L44-L48) | path/inventory | historical | candidate: prior policy C0 list | pending | Historical inventory. |
| C20 | "Under ADR 0036 the requirement is pinning or explicit allowlisting; classification stays R2 unless the path matches one of the three C0 patterns." (L50-L52) | classification | current | candidate: policy; pin registration | pending | Replaces old promotion rule. |
| C21 | "`risk_ceiling` stays `R0`. The policy target is `R3`; the reference deployment keeps `current_risk_ceiling: R0`." (L55-L56) | config | historical/current mix | candidate: policy `risk_ceiling`; `root/authority.yaml` | pending | First sentence historical; second policy/deployment. |
| C22 | "`policies/change-harness.policy.json` (`c0`, `r2`, `default_risk`), `root/gates.lock` (`gate_scripts_digest`, `gate_workflows_digest`)" (L69-L70) | path/fields | current | candidate: policy fields; lock fields | pending | Concrete field names. |
| C23 | "`src/**` was previously listed as a whole in C0." (L75) | classification | historical | candidate: prior policy | pending | Historical premise. |
| C24 | "C0-critical remains explicit and includes:" plus the file list and 16 gate-critical modules (L90-L94) | path/inventory | historical | candidate: old policy C0 list; named modules | pending | Explicitly historical per L86-L88. |
| C25 | "Ordinary product modules under `src/change_harness/` classify as R2, not C0." (L96) | classification | current | candidate: policy R2 rules | pending | Examples at L97-L100. |
| C26 | "`default_risk` stays `C0`, so an unrouted path still fails closed to C0." (L102-L103) | policy/behavior | current | candidate: `default_risk` | pending | Still in force. |
| C27 | "`risk_ceiling` stays `R0`, and R1, R2, and R3 remain `auto_merge: false` in `root/authority.yaml`." (L103-L104) | config | ambiguous (historical paragraph, unmarked sentence) | candidate: `root/authority.yaml` `auto_merge` | pending | Contradicts L55-L56; see Scope notes. |
| C28 | "R1/R2 are still blocked by the gate." (L104-L105) | live-control | current at original decision | candidate: gate policy; live ceiling | pending | Omits R3. |
| C29 | "a new gate-critical or executable file must join `GATE_SCRIPT_FILES`, the explicit R2 allowlist, or `GATE_UNPINNED_DEV`; otherwise `gate-scripts-extra` fails closed." (L114-L116) | behavior | current | candidate: `gate-scripts-extra` check | pending | Named check and destinations. |
| C30 | "An unclassified new path still falls to `default_risk: C0`." (L116-L117) | behavior | current | candidate: classifier | pending | Fail-closed. |
| C31 | "Moving between pinned and unpinned, or between R2/R3/R1/R0/C0, is a policy change; a pin move is C0 by composition." (L117-L118) | process/classification | current | candidate: policy change process; lock generator | pending | Both transitions named. |
| C32 | "Do not lower protection until admission, agent quorum, deterministic verification, merge-queue/candidate-tree recheck, and the secret/environment boundary are wired and independently tested." (L120-L122) | constraint/timing | current | candidate: admission, quorum, verifier, merge queue, secret boundary | pending | "agent quorum" vs "reviewer quorum" L33. |
| C33 | "Moving a module between R2 and C0 is a policy change: update the policy, parity corpus, and tests together." (L124) | process | current (unmarked) | candidate: policy, parity corpus, tests | pending | Only two later bullets are marked historical. |
| C34 | "A module that gains gate, policy, signing, verification, admission, identity, or evidence authority must be promoted to C0 before that authority ships." (L125) | classification/requirement | historical | candidate: old promotion rule | pending | Superseded by ADR 0036 §2. |
| C35 | "A new gate-critical path must be explicitly C0; the fail-closed default is a backstop, not a classification decision." (L126) | classification | historical | candidate: old rule | pending | Superseded by ADR 0036 §2. |
| C36 | "Removing an explicit C0 rule requires the same root approval as changing the C0 set." (L127) | process/authority | current | candidate: root approval path | pending | Still in force. |
| C37 | "Routine product work is classified as R2 instead of being mislabeled C0, but it remains unmergeable under the current R0-only gate." (L137) | classification/live-control | current | candidate: policy; live ceiling | pending | "current" R0-only. |
| C38 | "C0 now names the files that can change classification, admission, verification, signing, identity, or evidence." (L138) | classification statement | historical | candidate: none | pending | Explicitly historical per L131-L135. |
| C39 | "New, unknown, and Dockerfile-style paths remain C0 because they do not match a lower rule." (L139) | behavior | current | candidate: classifier default | pending | Dockerfile is concrete. |
| C40 | "This is a classification and visibility change, not a reduction in merge authority." (L140) | authority | current | candidate: merge authority path | pending | None. |

## Scope notes

- ADR status: Accepted 2026-11-23; **amended, not superseded**. ADR 0036 (2026-12-08) supersedes the §Decision C0 path list; ADR 0040 (2026-12-09) confirms three-pattern C0 and the default backstop; ADR 0044 is target-only for adjudicator and merger authority and does not change current classification.
- Current vs historical: L5-L6 and L29-L40 are still in force; L42-L59, L86-L88, and L131-L135 label material historical; L109-L112 marks only the "promote to C0" and "new gate-critical path must be explicitly C0" bullets historical. C33 and C36 are in that unmarked remainder.
- Intra-page conflict: L103 ("`risk_ceiling` stays `R0`") repeats a sentence L55-L56 explicitly calls historical and corrects to policy target R3 with reference-deployment `current_risk_ceiling: R0`. The verifier should read L55-L56 and the header as the status of record; C27 records the unmarked occurrence.
- Wording variance: L33 requires "reviewer quorum"; L120 says "agent quorum"; both otherwise list the same five preconditions.
- Line references are to the base tree. No code-agreement judgment is made in this file; Evidence and Status remain for the Code Verifier.
