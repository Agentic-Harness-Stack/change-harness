# Page audit: docs/adr/0007-root-is-per-deployment.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (accepted decision; historical live-root facts in Context; target migration steps; amended/qualified by ADR 0040, 0041, and 0044)
Audit state: claims-extracted
Doc reader: Kilo (batch2-doc-4, ADR pages)
Code verifier: unassigned

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Accepted. Applies to `root/`, to the CI paths that read it, and to how consuming projects onboard." (L5) | status/scope | current | candidate: ADR status; `root/`; CI workflows | pending | Scope is directories plus CI plus onboarding. |
| C02 | "**ADR 0040 (2026-12-09):** the reference repo has no active root; consumer deployments ship their own root; ADR 0035 is rejected as written." (L5) | authority/live-control | current | candidate: `root/`; reference-repo root state; ADR 0035 | pending | Amends the Context's live-root premise. |
| C03 | "It does not change the solo 1-of-1 model, the C0 set, or the R0-only containment." (L5) | authority/policy | current | candidate: trustee threshold; C0 classification; R0-only policy | pending | Three unchanged items. |
| C04 | "**ADR 0041/0044:** qualifies per-deployment App identities for a project-owned Managed App installed per consumer, with separate adjudicator and merger Apps and one app-global private key in an HSM/KMS signer; private deployments retain their own App/bot identity." (L5) | authority/behavior | target | candidate: App identities; HSM/KMS signer; private-deployment bot | pending | Target identity model layered onto this ADR. |
| C05 | "Consuming projects such as LegacyPilot and doc-harness adopt it to gate their own repositories." (L9) | behavior | current | candidate: consumer deployments LegacyPilot, doc-harness | pending | Named consumers; point-in-time. |
| C06 | "The repository also ships a live root." (L11) | live-control | historical | candidate: reference-repo root state | pending | Directly contradicts the ADR 0040 amendment at L5. |
| C07 | "Adjudicator App `5871655` and merger App `5875157`, installed on `Agentic-Harness-Stack/change-harness`, `Agentic-Harness-Stack/LegacyPilot`, and `Agentic-Harness-Stack/doc-harness`" (L15; refs `root/apps.yaml:3-4`, `root/apps.yaml:15-17`, `root/apps.yaml:22-23`, `root/apps.yaml:35-37`) | count/path | historical | candidate: `root/apps.yaml` App ids and installations | pending | Two App ids; three named repositories; four cited line ranges. |
| C08 | "One solo trustee `ralf003`, key `root-2026-01`, with a specific fingerprint" (L16; refs `root/trustees.yaml:5`, `root/trustees.yaml:7-9`) | count/path | historical | candidate: `root/trustees.yaml` trustee id, key id, fingerprint | pending | One trustee; 1-of-1. |
| C09 | "Trust anchors signed by that root key" (L17; refs `root/trust-policy.json`, `root/trust-policy.bundle`) | path/schema | historical | candidate: `root/trust-policy.json`; `root/trust-policy.bundle` | pending | Signed-anchor pair. |
| C10 | "Gate pins computed over this repository's own gate scripts and workflows" (L18; refs `root/gates.lock:17`, `root/gates.lock:34-35`) | path/behavior | historical | candidate: `root/gates.lock` digests | pending | Gate-script and workflow pins. |
| C11 | "Verifier key pins tied to keys held in this deployment's environment" (L19; ref `root/gates.lock:29-31`) | path/behavior | historical | candidate: `root/gates.lock:29-31` | pending | Environment-bound verifier keys. |
| C12 | "Workflows that read `root/**` through fixed relative paths" (L20; refs `.github/workflows/verdict.yml:138-139`, `.github/workflows/verdict.yml:315-317`, `.github/workflows/ci.yml:31`) | path/behavior | historical | candidate: workflow `root/**` reads | pending | Fixed relative-path reads are testable. |
| C13 | "Layout assumption that the repository root is two levels above `gates.lock`" (L21; ref `scripts/check_trust_policy.py:251`) | path/behavior | historical | candidate: `scripts/check_trust_policy.py:251` | pending | `<gates>/../..` inference. |
| C14 | "The consumer does not hold the private key behind `root/trustees.public.pem`, so its C0 authority cannot be exercised, while the tree still presents a valid, signed trust policy." (L25) | authority/security | current | candidate: consumer key custody; `root/trustees.public.pem`; trust policy | pending | Unexercisable-root failure mode. |
| C15 | "`gate_scripts_digest` and `gate_workflows_digest` describe Change Harness's files. The consumer's first legitimate change fails the gate" (L26) | schema/behavior | current | candidate: `root/gates.lock` digest fields; gate | pending | Two named digest fields; first-change failure. |
| C16 | "`root/apps.yaml` names Apps installed on `Agentic-Harness-Stack` repositories." (L27) | path/behavior | current | candidate: `root/apps.yaml` | pending | Foreign App identity. |
| C17 | "The template made this worse: `root/trustees.example.yaml` carried the factory's trustee id and key id" (L29) | path/historical | historical | candidate: `root/trustees.example.yaml` | pending | Template carried real identity. |
| C18 | "Every consuming project runs its own root ceremony, produces its own `trustees`, `authority`, `apps`, `gates.lock`, `trust-policy.json` and `trust-policy.bundle`, and signs with its own offline root key." (L35) | authority/path | target | candidate: consumer root ceremony; six named root artifacts; offline root key | pending | Six artifacts listed. |
| C19 | "`root/*.example.*` files, `spec/` schemas, `scripts/ceremony/root_ceremony.ps1`, `scripts/ceremony/root_sign_policy.ps1`, `scripts/root_registry.py`, `scripts/check_trust_policy.py`, and the runbooks are the artifact. A signed trust policy and a populated `gates.lock` are not." (L36) | path/scope | target | candidate: named scripts, templates, schemas, runbooks | pending | Shippable-vs-per-deployment boundary. |
| C20 | "It is marked by `root/self-hosted.json`, it is never a default for another repository, and the marker must never appear in a consumer tree." (L37) | path/behavior | target | candidate: `root/self-hosted.json`; consumer trees | pending | Marker presence/absence is testable. |
| C21 | "Tooling takes the root directory from configuration or an argument. A missing or incomplete root is an error, not a fallback to a checked-in default." (L38) | behavior | target | candidate: root-directory resolution | pending | Fail-closed, no default fallback. |
| C22 | "The consumer creates, installs, and keys its own adjudicator and merger Apps on its own repositories. No App id, client id, or installation id is shipped as a default." (L39) | authority/behavior | target | candidate: consumer App registration; shipped defaults | pending | Three identifier classes must not ship. |
| C23 | "Example files use placeholders only." (L40) | behavior | target | candidate: `root/*.example.*` | pending | Placeholder-only rule. |
| C24 | "Explicit root directory in `scripts/check_trust_policy.py` and in both workflows; remove the `<gates>/../..` inference." (L47) | path/target-migration | target | candidate: `scripts/check_trust_policy.py`; both workflows | pending | Migration step 2; step 1 names this ADR plus `docs/operations/start/consumer-root.md` (L46). |
| C25 | "`scripts/init_consumer_root.py` scaffolds a root from templates and never reads or writes private key material." (L48) | path/behavior | target | candidate: `scripts/init_consumer_root.py` | pending | Migration step 3; no private-key I/O. |
| C26 | "`scripts/doctor.py` checks the self-hosted marker in this repository and rejects it in a consumer tree." (L49) | path/behavior | target | candidate: `scripts/doctor.py` | pending | Migration step 4; two-way marker check. |
| C27 | "The factory keeps R0 auto-merge for its own documentation without implying that consumers inherit that ceiling." (L54) | authority/behavior | current | candidate: factory R0 auto-merge scope; consumer policy | pending | Factory-only ceiling. |
| C28 | "After step 2, a consumer who copies live `root/**` fails closed instead of silently verifying the factory's trust anchors." (L55) | behavior | target | candidate: root loading; consumer copy of `root/**` | pending | Conditional on migration step 2. |
| C29 | "one offline ceremony, two App registrations, one environment with ten secrets, and one rule-set edit." (L56) | count | target | candidate: onboarding procedure; environment secrets; ruleset | pending | Two Apps; ten secrets; one ruleset edit. |
| C30 | "Two classes of file become permanently distinguishable: `*.example.*` (shipped) and live root artifacts (per deployment)." (L57) | path/behavior | target | candidate: example/live root file classes; doctor; tests | pending | Distinction enforceable by docs, doctor, tests. |
| C31 | "Does not change the 1-of-1 threshold, key rotation, revocation, or freeze." (L61) | authority/scope | current | candidate: trustee threshold; rotation; revocation; freeze | pending | Four exclusions. |
| C32 | "Does not lower C0 or open R1-R3." (L62) | authority/scope | current | candidate: C0 classification; R1-R3 enablement | pending | Authority ceiling unchanged. |
| C33 | "Does not create consumer keys or App registrations on the consumer's behalf." (L63) | authority/scope | current | candidate: key generation; App registration | pending | No factory action for consumers. |
| C34 | "Does not move the root off the consumer's own forge or into this project." (L64) | authority/scope | current | candidate: root location; consumer forge | pending | Root stays on consumer forge. |

## Scope notes

- ADR status: accepted, but the status line is composite. ADR 0040 (2026-12-09) corrects the reference-repo premise to "no active root"; ADR 0041/0044 qualify the App-identity model. The Context at L11 and the table at L15-L21 were not rewritten and therefore read as at-authoring/historical facts, not current live-control claims.
- Current vs target: C01-C03 and C05-C17 describe the decision and the at-authoring root; C04, C18-C26, and C28-C30 are target decisions/migration steps; C27 asserts a current factory behavior; C31-C34 are non-goals.
- Table-row quotes at C07-C13 are normalized onto one line; cited `file:line` references are preserved inside the quote column.
- Internal inconsistency: C06 ("also ships a live root") contradicts the ADR 0040 amendment in C02 ("no active root"). The verifier should establish which state the tree is in before treating C07-C13 as present.
- No code-agreement judgment is made here; Status and Evidence are pending for the Code Verifier.

## Findings

- `C06` vs `C02`: the page's own amendment says the reference repo has no active root while the Context still asserts a live root. This is a doc-level current/target conflict that the verifier must resolve against the tree.
- `C07`-`C13`: exact App ids, trustee/key ids, gates.lock line ranges, workflow line ranges, and the `check_trust_policy.py:251` layout inference are the highest-value testable facts on the page; they are at-authoring claims under the amended premise.
- `C18`-`C26` and `C28`-`C30`: migration steps and target decisions name concrete files and behavior but are not evidence of implementation; `C27` is a current factory-behavior claim.
- `C29`: "ten secrets" and "two App registrations" are countable and should be checked against the onboarding runbook, not inferred from this ADR alone.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: not determined here.

## Proposed disposition

- `drift_type`: pending code verification; known doc-internal current/target conflict at C02/C06
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: yes (reconcile ADR 0040 amendment with the Context and table)
- Next action: Code Verifier to check `root/apps.yaml`, `root/trustees.yaml`, `root/gates.lock`, `root/trust-policy.*`, `.github/workflows/verdict.yml`, `.github/workflows/ci.yml`, `scripts/check_trust_policy.py`, `scripts/init_consumer_root.py`, `scripts/doctor.py`, and the current presence/absence of a live reference root.
