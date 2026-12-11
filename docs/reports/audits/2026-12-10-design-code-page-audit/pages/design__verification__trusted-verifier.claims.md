# Page audit: docs/design/verification/trusted-verifier.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current v0.1 notes, historical evidence, and reviewed target)
Audit state: claims-extracted
Doc reader: Doc Reader (batch 1, group 1)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "The live ruleset does not require `change-harness/verdict`/root approval; required-check enforcement is target." (L4-L5) | live-control | current + target | candidate: live ruleset required checks | pending | Live-control claim with an explicit target marker. |
| C02 | "Ledger hash-chaining exists; see Gate and Remaining limits for the unsigned-event and receipt gaps." (L5-L6) | implementation-state | current | candidate: ledger chain implementation; receipt producer | pending | Existence plus named gaps. |
| C03 | "evidence.yml (pull_request, no secrets, no id-token)" (L11) | workflow/trigger/permissions | current | candidate: evidence.yml | pending | Trigger and absence of secrets/id-token are testable. |
| C04 | "checkout PR head" (L12) | workflow/behavior | current | candidate: evidence.yml checkout step | pending | None. |
| C05 | "generate raw evidence" (L13) | workflow/behavior | current | candidate: evidence generation step | pending | None. |
| C06 | "upload evidence-raw artifact" (L14) | workflow/artifact | current | candidate: artifact name `evidence-raw` | pending | Artifact name is testable. |
| C07 | "verdict.yml (workflow_run, runs from main)" (L16) | workflow/trigger | current | candidate: verdict.yml trigger and checkout ref | pending | Runs from main is material. |
| C08 | "inspect: download artifact, mint and verify main-run OIDC" (L17) | workflow/behavior | current | candidate: verdict.yml inspect job; OIDC | pending | None. |
| C09 | "test: run base tests against head src in a keyless job" (L18) | workflow/behavior | current | candidate: verdict.yml test job | pending | Keyless head-src test arrangement. |
| C10 | "verify: checkout main only" (L19) | workflow/behavior | current | candidate: verdict.yml verify job checkout | pending | None. |
| C11 | "validate raw repo/base/head" (L21) | verifier behavior | current | candidate: trusted_evidence.py | pending | None. |
| C12 | "load policy/C0/gates from main" (L22) | verifier behavior | current | candidate: trusted_evidence.py policy/C0/gates loading | pending | None. |
| C13 | "reject C0 and test-file changes" (L23) | verifier behavior | current | candidate: trusted_evidence.py C0/test-file checks | pending | None. |
| C14 | "rebuild evidence with main policy" (L24) | verifier behavior | current | candidate: trusted_evidence.py | pending | None. |
| C15 | "sign evidence + permit with verifier keys" (L25) | verifier behavior | current | candidate: verifier key signing | pending | None. |
| C16 | "consume ledger + ch verify" (L26) | verifier behavior | current | candidate: ledger consumption; `ch verify` | pending | None. |
| C17 | "publish App-owned verdict" (L27) | verifier behavior/authority | current | candidate: App check-run creation | pending | App-owned is material. |
| C18 | "upload verdict report" (L28) | verifier behavior/artifact | current | candidate: verdict report artifact | pending | None. |
| C19 | "merge job (separate)" (L30) | workflow/separation | current | candidate: merge workflow/job | pending | Separate job is material. |
| C20 | "download verdict report" (L32) | merge behavior | current | candidate: merge job artifact download | pending | None. |
| C21 | "materialize only merger key" (L33) | merge behavior/security | current | candidate: merge job key materialization | pending | "Only merger key" is testable. |
| C22 | "merge only if report conclusion is success" (L34) | merge behavior | current | candidate: merge job condition | pending | None. |
| C23 | "These auto-merge results predate the current ruleset. The live ruleset does not require `change-harness/verdict`; see Gate below. They are historical evidence, not a current enforcement claim." (L39-L41) | live-control/state | historical | candidate: live ruleset; PR history | pending | Explicitly historical. |
| C24 | "- PR code no longer runs in a job with secrets." (L43) | behavior/security | historical (P0 remediation) | candidate: evidence/verdict workflow job separation | pending | "No longer" implies a past state and a current guarantee. |
| C25 | "- Verifier runs from `main`, not PR head." (L44) | behavior/security | historical (P0 remediation) | candidate: verdict checkout ref | pending | None. |
| C26 | "- Policy/C0 and `gates.lock` are loaded from `main`." (L45) | behavior/security | historical (P0 remediation) | candidate: verifier policy loading | pending | None. |
| C27 | "- Merger key is in a separate job and only reads the report." (L46) | behavior/security | historical (P0 remediation) | candidate: merge job | pending | None. |
| C28 | "- C0 changes fail closed; verified by a workflow-change PR." (L47) | behavior | historical (P0 remediation) | candidate: C0 rejection path; workflow-change PR evidence | pending | Named verification evidence. |
| C29 | "- docs PR #38 auto-merged." (L49) | historical result | historical | candidate: PR #38 | pending | Concrete PR. |
| C30 | "- required-check docs PR #41 auto-merged." (L50) | historical result | historical | candidate: PR #41 | pending | Concrete PR. |
| C31 | "- C0 PR #39 verdict failure, not merged." (L51) | historical result | historical | candidate: PR #39 | pending | Concrete PR. |
| C32 | "`verify_documents` treats admission as evidence, not as merge authority:" (L55) | behavior/authority | current | candidate: `verify_documents` | pending | Function name. |
| C33 | "- R1/R2/R3 require a bundle `admission` object." (L57) | schema/behavior | current | candidate: bundle schema; `verify_documents` | pending | Three risk levels named. |
| C34 | "- The admission must be `ok: true` and `verification_passed: true`." (L58) | schema/behavior | current | candidate: admission validation | pending | Boolean fields. |
| C35 | "- When the admission records authority (`ok` or accepted principals/quorum), it must carry a non-empty `authority_set_hash`; the legacy placeholder hash is rejected as authority." (L59-L61) | schema/behavior | current | candidate: admission authority validation | pending | Placeholder-hash rejection is testable. |
| C36 | "- The permit must bind the admission digest, `admission_ok`, and (when present) the admission `authority_set_hash`." (L62-L63) | schema/behavior | current | candidate: permit issuance/binding | pending | Three bound values. |
| C37 | "- R0 keeps the shadow/legacy behavior: admission is optional and an empty authority hash is not treated as real authority." (L64-L65) | behavior | current | candidate: R0 admission path | pending | None. |
| C38 | "This closes the verifier gap where an R1 bundle with no admission still passed; it does not open R1, which remains blocked by the admission/quorum and evidence gate work tracked separately." (L67-L69) | behavior/status | current | candidate: admission verifier; R1 policy gate | pending | Explicitly not an R1 enablement claim. |
| C39 | "A hidden-test oracle now exists (`scripts/run_admission_tests.py`, invoked by `verdict.yml`), but it runs head code in the same interpreter as the reporter (residual D-15)." (L73-L75) | implementation-state/security | current | candidate: scripts/run_admission_tests.py; verdict.yml invocation | pending | Contradicts C54's "no hidden-test oracle"; see Scope notes. |
| C40 | "The verify report is signed; the gate/merge path appends hash-chained `CONSUMED`/`MERGED` events to the shared `ledger` branch and `ledger-integrity` checks them." (L76-L78) | implementation-state | current | candidate: verify report signing; ledger events; ledger-integrity | pending | None. |
| C41 | "Events are not signed (G-07), and the report still has no live receipt producer (D-19)." (L78-L79) | implementation-state | current | candidate: ledger event signatures; receipt producer | pending | Two named gaps. |
| C42 | "An exact-tree `change-harness-merge-group.yml` check exists but is not a required check and does not re-run the verdict." (L80-L81) | workflow/status | current | candidate: change-harness-merge-group.yml; required-check list | pending | None. |
| C43 | "RootApproval verification and upload are wired (`admission_cli.py`, `verdict.yml`); root signing remains offline/manual and live enforcement still has no root-approval required check." (L82-L84) | implementation-state/live-control | current | candidate: admission_cli.py; verdict.yml; live ruleset | pending | Wiring vs live enforcement distinction. |
| C44 | "The live ruleset requires only `test`, `test-311`, and `ledger-integrity`, with an `always` bypass (#672 closed without applying the verdict check)." (L85-L86) | live-control/count | current | candidate: live ruleset (live query) | pending | Exact required-check set. |
| C45 | "- target: `test` + `change-harness/verdict` required; live ruleset currently lacks the verdict/root-approval check and keeps an always bypass (#672 closed without applying)" (L90) | live-control | target + current | candidate: live ruleset | pending | Target vs live in one bullet. |
| C46 | "- adjudicator creates verdict" (L91) | authority/behavior | target | candidate: adjudicator path | pending | None. |
| C47 | "- merger performs merge" (L92) | authority/behavior | target | candidate: merger path | pending | None. |
| C48 | "- C0 requires root bypass" (L93) | authority/behavior | target | candidate: C0 merge path | pending | Ambiguous wording: "root bypass" vs root approval; see Scope notes. |
| C49 | "- v0.1 is an experimental trusted-verifier preview, not production-safe" (L94) | status | current | candidate: release/status docs | pending | Self-assessment claim. |
| C50 | "Re-gate on the candidate/landing tree, not only the PR head. A `merge_group` event must recompute the candidate tree and bind it to the permit; a base advance invalidates the permit and requires re-verification." (L98-L100) | behavior/timing | target | candidate: LandingPort / merge_group re-gating | pending | Three-part target requirement. |
| C51 | "The verifier emits coverage (`executed/observed/unobserved`, `verified/claimed/unverified`) and `incomplete_reasons`. Missing required evidence is `incomplete`, never PASS." (L101-L103) | schema/behavior | target | candidate: verifier coverage output | pending | Named fields and PASS rule. |
| C52 | "Models may produce review attestations or risk suggestions; they are signed inputs. Deterministic code counts quorum, evaluates policy, builds the permit, and derives the receipt." (L104-L106) | authority/behavior | target | candidate: quorum/policy/permit/receipt path | pending | Model vs deterministic-code division. |
| C53 | "A decision receipt with a detached signature bundle is not merge authority; the merger verifies a separate permit and ledger consumption." (L107-L108) | authority/behavior | target | candidate: merger permit/ledger verification | pending | None. |
| C54 | "The current limits above remain: no `merge_group` re-gating, no receipt, no hidden-test oracle. Do not claim exact-tree/queue binding until the LandingPort and re-gating exist." (L110-L112) | implementation-state/status | current | candidate: merge_group re-gating; receipt; hidden-test oracle; LandingPort | pending | Conflicts with C39 on the hidden-test oracle; see Scope notes. |

## Scope notes

- Current vs target: L3-L94 are current v0.1 behavior notes except C45-C49 in the Gate list, which mix target (`test` + `change-harness/verdict` required) with live-state observations. L37-L51 are explicitly historical P0 evidence and are not current enforcement claims. L96-L112 are "Reviewed target" (ADR 0045) requirements; L110-L112 restates what is currently absent.
- Internal contradiction: C39 says "A hidden-test oracle now exists" (L73) while C54 says "no hidden-test oracle" (L110-L111). Both cannot be current; the verifier should establish which date/state each sentence refers to.
- Ambiguity: C48 "C0 requires root bypass" (L93) reads as "root bypass" rather than "root approval"; this conflicts with the root-approval language in the C0 page and needs design clarification.
- Ambiguity: C41 says the verify report is signed but events are not; C40 says the report is signed. The verifier should confirm which artifact is signed and whether the receipt gap (D-19) is separate.
- Lifecycle labels on C24-C28 are historical remediation statements; their guarantees may still hold currently, but the page presents them as pre-#672 evidence.
- No code-agreement judgment is made in this file; Status and Evidence are left pending for the Code Verifier.
