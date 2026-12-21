# Page audit: docs/adr/0040-v0-1-authority-decisions.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (accepted v0.1 authority; amended by ADR 0041/0042 for the final-state target; no-root preview and control-plane quarantine current until cutover)
Audit state: claims-extracted
Doc reader: Kilo (batch2-doc-4, ADR pages)
Code verifier: unassigned

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Accepted (owner direction), 2026-12-09; **Current** v0.1 authority. Amended by ADR 0041 and ADR 0042 for the final-state target. The no-root preview and control-plane quarantine remain current until cutover." (L3-5) | status/authority | current | candidate: ADR 0040 status; ADR 0041/0042 amendments | pending | Composite status: current v0.1 plus target amendments. |
| C02 | "the v0.1.0.dev0 release may publish the target service artifacts as **experimental**. This does not promote ADR 0041-0044 to current, does not make the service production-ready, and does not satisfy the ADR 0043 §6.3 gates." (L9-12) | status/policy | current | candidate: v0.1.0.dev0 release; ADR 0043 §6.3 | pending | Experimental publication is not promotion. |
| C03 | "The reference repository has **no active root private key**; `main` does not require the verdict/root-approval check (#672); ADR 0037 records the owner bootstrap." (L20-22) | live-control/authority | current | candidate: reference-repo root keys; live `main` ruleset; ADR 0037 | pending | Three-part live state. |
| C04 | "ADR 0036's three-pattern C0 is correct in classification, but `default_risk: C0` and ~165 pins make the effective approval surface larger than three globs; pinned files are integrity inputs, and a pin move is C0 only through `root/gates.lock`." (L23-26) | count/classification | current | candidate: policy `default_risk`; pin set; `root/gates.lock` | pending | "~165 pins" is approximate but testable. |
| C05 | "The root corpus contains 0007 (“live root”), 0010 (managed custody), 0028/0029/0031/0033/0034 (recovery/genesis/establishment/pin), and 0035 (“no consumer name”), which conflict with each other and with the rootless reference." (L27-30) | status/historical | current | candidate: ADR corpus 0007, 0010, 0028, 0029, 0031, 0033, 0034, 0035 | pending | Cross-ADR conflict assessment. |
| C06 | "The current tree is 56 flat `src` modules and 238 tests; ADR 0001 is a target sketch; ADR 0039 is a candidate framework, not a move authorization. The real SCC is `{ledger, policy, root_approval, verify}`." (L31-33) | count/architecture | current | candidate: `src/` modules; test count; SCC `{ledger, policy, root_approval, verify}` | pending | 56 modules; 238 tests; four-module SCC. |
| C07 | "`services/control-plane` has 18 files including auth, tenants, credentials, audit, webhooks, and App clients; it has no accepted ADR and is not a gate dependency. ADR 0038 is Proposed in PR #689." (L34-36) | count/path | current | candidate: `services/control-plane`; ADR 0038; PR #689 | pending | 18 files; six named areas; no gate dependency. |
| C08 | "C0 classification is exactly `root/**`, `spec/**`, and `.github/workflows/**`." (L44-45) | classification/path | current | candidate: C0 classifier; three globs | pending | "Exactly" excludes other paths. |
| C09 | "`default_risk: C0` remains the fail-closed backstop for unknown paths." (L45-46) | config/behavior | current | candidate: policy `default_risk` | pending | Unknown paths default C0. |
| C10 | "Known non-C0 top-level paths (`services/`, `adapters/`, `deploy/`, `establishments/`, `examples/`, and similar) must be explicitly classified R2/R3 rather than relying on the backstop." (L46-48) | classification/policy | current | candidate: R2/R3 path rules; five named top-level paths | pending | Named list plus "similar" is open-ended. |
| C11 | "Pinned files are R2; a pin move is C0 **only because** it moves `root/gates.lock`." (L48-49) | classification/behavior | current | candidate: pin set; `root/gates.lock` | pending | Pin move is C0 by composition, not by path. |
| C12 | "Root approval for C0 must become a required check (#672)." (L49-50) | authority/live-control | target | candidate: live `main` required checks; #672 | pending | Target requirement, not current. |
| C13 | "No injectable approval result or permissive `LedgerPort`; approval and ledger checks stay in pinned verification." (L50-51) | implementation constraint | current | candidate: approval result path; `LedgerPort`; pinned verification | pending | Negative design constraint. |
| C14 | "v0.1 is an explicit **no-root preview**:" (L54) | authority/status | current | candidate: v0.1 authority mode; root keys | pending | No-root preview is the current v0.1 mode. |
| C15 | "ADR 0037 is a time-boxed owner exception with a review date; it does not claim the root-approval path was exercised." (L56-57) | status/authority | current | candidate: ADR 0037 owner exception; review date | pending | Time-boxed; no exercise claim. |
| C16 | "ADR 0013 is Accepted but **unexercised** in this repository." (L58) | status/live-control | current | candidate: ADR 0013; root-approval path usage | pending | Accepted vs unexercised. |
| C17 | "ADR 0007 is qualified: the reference repo has no active root; consumer deployments ship their own root." (L59-60) | status/live-control | current | candidate: ADR 0007; reference/consumer roots | pending | Qualification of ADR 0007. |
| C18 | "ADR 0010, 0028, 0029, 0031, 0033, 0034 are **deferred/withdrawn**; their shipped code and tests are **not** an accepted v0.1 authority claim. The code must be quarantined (no release, no root claim) or deleted; the red team prefers deletion." (L61-64) | status/authority | current | candidate: ADRs 0010, 0028, 0029, 0031, 0033, 0034; shipped code/tests | pending | Six ADRs deferred; code either quarantined or deleted. |
| C19 | "ADR 0035 is **rejected as written**: `root/apps.yaml` and `establishments/` name LegacyPilot/doc-harness; the no-consumer-name claim is false today." (L65-66) | path/live-control | current | candidate: `root/apps.yaml`; `establishments/`; ADR 0035 | pending | Two paths naming two consumers. |
| C20 | "One “v0.1 root limitations” record: lost root is unrecoverable; no managed custody; no recovery/genesis/establishment in v0.1." (L67-68) | status/scope | current | candidate: v0.1 root-limitations record | pending | Four limitations; record location unstated. |
| C21 | "The current flat tree is authoritative for v0.1. **No directory moves.**" (L71) | architecture/policy | current | candidate: repository layout | pending | Flat tree authoritative; move freeze. |
| C22 | "ADR 0001 is amended to “target sketch; no move authorization”; ADR 0039 is accepted only as **Slice 0** (canonical extraction, SCC/import test, test/package prerequisites) plus a candidate framework." (L71-74) | status/scope | current | candidate: ADR 0001; ADR 0039; Slice 0 | pending | Three Slice 0 elements. |
| C23 | "The 56-module/238-test map is non-normative." (L74-75) | count/status | current | candidate: module/test map | pending | Counts are context, not authority. |
| C24 | "ADR 0032 is a consumer-root layout decision, not a repository-layout authority." (L75-76) | status/scope | current | candidate: ADR 0032 | pending | Scope limited to consumer root. |
| C25 | "`services/control-plane` is **quarantined experimental**: not shipped, not in the gate/admission import closure, no package/Docker release, no multi-tenant or remote-UI claim. ADR 0038 must be corrected to the actual 18-file/auth/tenant scope." (L80-83) | path/authority | current | candidate: `services/control-plane`; gate/admission imports; package/Docker release | pending | Four negative claims; 18-file scope. |
| C26 | "Add an import/CI test proving the gate does not import the service." (L83-84) | behavior/test requirement | target | candidate: import/CI test | pending | Test does not yet exist per phrasing. |
| C27 | "The red team's position is to **delete** the service and dependent templates for v0.1; that remains an owner choice." (L84-85) | status/authority | current | candidate: control-plane deletion | pending | Recommendation, not decision. |
| C28 | "0012 Superseded; 0005/0013/0002/0007 Accepted with the qualifications above." (L89) | status | current | candidate: ADR status index | pending | Five ADRs in one bullet. |
| C29 | "0016 **Rejected** (premise false; ADR 0018 adopted the partition invariant)." (L90) | status | current | candidate: ADR 0016; ADR 0018 | pending | Rejection reason. |
| C30 | "0019 **Superseded** by ADR 0036/0040." (L91) | status | current | candidate: ADR 0019 | pending | Two superseding ADRs. |
| C31 | "0020/0027/0030 **Accepted** (shipped)." (L92) | status | current | candidate: ADRs 0020, 0027, 0030 | pending | Three accepted/shipped. |
| C32 | "0022 **Accepted — not applied (#672)**." (L93) | status/live-control | current | candidate: ADR 0022; #672 | pending | Accepted but not applied. |
| C33 | "0010 **Withdrawn**; 0028/0029/0031/0033/0034 **Deferred**; 0035 **Rejected**; 0032 **Deferred** (consumer-root only); 0018 **Deferred**." (L94-95) | status | current | candidate: ADR status index | pending | Six deferred, one withdrawn, one rejected. |
| C34 | "0024 remains Accepted; 0024-rev-1 is its amendment and must be aliased or renumbered (0026 is free); no duplicate 0024 in the effective index." (L96-97) | status/schema | current | candidate: ADR 0024; 0024-rev-1; effective index | pending | Duplicate-number cleanup; 0026 free. |
| C35 | "0038 Experimental; 0039 Slice 0 only; 0036/0037 Accepted with the amendments above." (L98-99) | status | current | candidate: ADRs 0038, 0039, 0036, 0037 | pending | Four statuses. |
| C36 | "The red team voted C for Q2 and Q4: **delete** the rescue/establishment code and control plane rather than defer/quarantine; otherwise “deferred” code is an unowned feature." (L103-105) | authority/dissent | current | candidate: rescue/establishment code; control plane | pending | Delete recommendation for Q2/Q4. |
| C37 | "#672 is the hard precondition: without a required verdict/root-approval check, every C0/no-root/quarantine claim is advisory." (L106-107) | authority/live-control | current | candidate: #672; verdict/root-approval check | pending | All C0/no-root/quarantine claims conditional on #672. |
| C38 | "Owner-only: accept/withdraw/reject the affected ADRs, provision a root key or set the 0037 expiry, fix the ruleset/#672, and decide whether to delete the control plane and rescue code." (L108-110) | authority | current | candidate: owner actions; ruleset/#672; root key | pending | Five owner-only decisions. |
| C39 | "v0.1 is honestly described as an offline gate/R0 preview, not a root-backed or control-plane product." (L114-115) | status/description | current | candidate: v0.1 product description | pending | Offline gate/R0, not root-backed. |
| C40 | "The flat tree and current tests remain the implementation; Slice 0 is the only code prerequisite before any future layout move." (L116-117) | architecture | current | candidate: flat tree; current tests; Slice 0 | pending | One code prerequisite. |
| C41 | "The ADR corpus gets one effective authority decision, while historical ADRs remain as context with explicit qualifiers." (L118-119) | status/policy | current | candidate: ADR corpus; qualifiers | pending | One effective decision; historical context retained. |
| C42 | "The status index (status.json/README) records decision state separately from implementation evidence." (L120-121) | path/behavior | current | candidate: `status.json`; README status index | pending | Decision state vs implementation evidence separation. |
| C43 | "#672: require the verdict/root-approval check; stop treating C0 as advisory." (L125) | authority/target | target | candidate: #672; live ruleset | pending | Follow-up 1. |
| C44 | "Slice 0: canonical extraction and SCC/import test; no directory moves." (L126) | architecture/target | target | candidate: Slice 0; SCC/import test | pending | Follow-up 2. |
| C45 | "Control plane: quarantine or delete; correct ADR 0038 to actual scope." (L127) | path/target | target | candidate: `services/control-plane`; ADR 0038 | pending | Follow-up 3. |
| C46 | "Rescue code: quarantine/delete ADR 0028/0029/0031/0033/0034 code; add the v0.1 root-limitations record." (L128-129) | authority/target | target | candidate: ADR 0028/0029/0031/0033/0034 code; root-limitations record | pending | Follow-up 4. |
| C47 | "Status sweep: apply the Q5 statuses to the ADR bodies/index; resolve 0024." (L130) | status/target | target | candidate: ADR bodies; index; ADR 0024 | pending | Follow-up 5. |

## Scope notes

- ADR status: ADR 0040 is the accepted, current v0.1 authority decision. Its own status line says ADR 0041 and 0042 amend it for the final-state target, while the no-root preview and control-plane quarantine remain current until cutover. The 2026-12-10 implementation note allows experimental publication of target service artifacts but explicitly does not promote ADR 0041-0044 or make the service production-ready.
- Current vs target: C01-C11, C13-C25, and C27-C42 are current decision/status claims; C12, C26, and C43-C47 are target requirements/follow-ups. C36 and C38 are dissent/owner-only statements. C04 and C06-C07 are point-in-time counts.
- Q5 (C28-C35) is the normative status sweep for the ADR corpus. It is directly relevant to the other ADR pages in this batch: 0007 is "Accepted with the qualifications above", 0022 is "Accepted — not applied (#672)", and 0028 is "Deferred".
- C18/C33/C46 make the deferral of ADR 0028 and its code explicit, including the quarantine-or-delete requirement; this controls how ADR 0028's target claims should be treated.
- "~165 pins" (C04), "56 flat `src` modules and 238 tests" (C06), and "18 files" (C07) are approximate or point-in-time; C23 marks the module/test map as non-normative, while C07's 18-file scope is repeated as a correction requirement in C25.
- Line-wrapped slash-separated tokens such as `0028/0029` and `test/package` are closed up in quotes; all other source line breaks are normalized to spaces.
- No code-agreement judgment is made here; Status and Evidence are pending for the Code Verifier.

## Findings

- `C03` and `C37` are the page's hard live-control claims: no active root private key, `main` lacks the verdict/root-approval check, and every C0/no-root/quarantine claim is advisory without #672.
- `C04`/`C06`/`C07`: the approximate pin count, the 56-module/238-test count, and the 18-file control-plane count are the concrete numbers to verify. C23 limits the module/test map's authority but does not make the counts untestable.
- `C18`/`C33`/`C46`: ADR 0028/0029/0031/0033/0034 are deferred/withdrawn and their code is to be quarantined or deleted. This is the controlling status for the ADR 0028 page in this batch.
- `C19`: `root/apps.yaml` and `establishments/` naming LegacyPilot/doc-harness is a concrete path-and-content claim; it also supports the ADR 0035 rejection.
- `C25`/`C26`: control-plane quarantine is current; the import/CI test proving the gate does not import the service is phrased as a requirement, so absence is a drift candidate.
- `C34`/`C47`: the duplicate 0024/0024-rev-1 index issue and the Q5 status sweep are doc/status-index tasks, not code behavior.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: C12/C43 (#672 required check) and C26 (import/CI test) are target requirements, while C37 says the current state makes related claims advisory.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: yes (owner-only list at C38; #672 and deletion choices)
- Next action: Code Verifier to check the live root state/ruleset (#672), `default_risk` and pin count, `src`/test counts, `services/control-plane` file count and import isolation, `root/apps.yaml`/`establishments/` consumer names, `status.json`/README status separation, and the 0024 index cleanup.
