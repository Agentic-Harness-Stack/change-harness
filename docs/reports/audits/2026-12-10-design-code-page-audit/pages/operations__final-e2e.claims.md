# Page audit: docs/operations/final-e2e.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (local fake-evidence harness)
Audit state: claims-extracted
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page describes a local, fake-input harness and is explicit about what it does not prove; claims preserve that split.
- No code agreement is assessed; Evidence lists candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C01 | "Status: local fake evidence. It is not a live GitHub, GitLab, root, or GitHub App run, it is not a merge authority, and it is not part of the enforced merge path." (L3-L5) | status/authority | current | `tools/final_state_e2e.py` | — | pending | Four negative claims in the status header. |
| C02 | "`tools/final_state_e2e.py` runs the final-state chain once, locally, using fakes" (L7-L8) | path/behavior | current | `tools/final_state_e2e.py` | — | pending | Single local run over fake inputs. |
| C03 | "\| `base-ref` \| A temporary base/head fixture through `tools/base_ref_sandbox.py` \| Trusted-base overlay result and the six sandbox digests \|" (L12) | path/count/order | current | `tools/final_state_e2e.py`, `tools/base_ref_sandbox.py` | — | pending | Quoted row is first of six stages in the L10-L17 table; six digests is a count. |
| C04 | "The combined report is `ok: true` only when every stage passes. Each stage carries its own `status`, `ok`, `reasons`, `evidence`, `digests`, and a stage `digest`; the report carries the per-stage digests plus a final `result` digest." (L19-L21) | schema/order | current | combined E2E report builder | — | pending | Six per-stage fields plus final result digest. |
| C05 | "A failure in one stage is not averaged away: the dependent stages fail and the combined result is `failed`." (L22-L23) | behavior/order | current | stage dependency/failure propagation | — | pending | Failure propagation, not scoring. |
| C06 | "the base-owned test overlay ran a trusted command against a head fixture, exited `0`, and produced bound base, head, test, environment, output, and result digests" (L29-L31) | behavior/count | current (what passing proves) | base-ref sandbox | — | pending | Six bound digest kinds. |
| C07 | "three distinct fake reviewer seats produced attestations that the quorum and seat registry accepted with a fake signature port" (L32-L33) | behavior/count | current (what passing proves) | reviewer orchestration/quorum | — | pending | Exactly three seats; fake signature port. |
| C08 | "a deterministic evidence bundle and permit agree with the event repository, base, head, result tree, and policy digest, and the fake verifier accepts the exact gate payload" (L34-L36) | behavior/schema | current (what passing proves) | `change_harness.verification.publisher.verify_publisher_input` | — | pending | Five binding dimensions plus exact-payload acceptance. |
| C09 | "the `change-harness/verdict` decision is built only after the base-ref, reviewer, and publisher evidence all passed, and it binds their digests" (L37-L38) | behavior/order | current (what passing proves) | verdict stage | — | pending | Ordering precondition. |
| C10 | "the desired ruleset keeps the mandatory verdict and root-approval checks, strict checks, the merge queue, and no bypass actors, and the diff/audit path sees no weakening" (L39-L41) | behavior/permission | current (what passing proves) | `tools/ruleset_plan.py`, `scripts/ops/ruleset_apply.py` | — | pending | Named checks, strict mode, merge queue, no bypass actors. |
| C11 | "the PPTForge activation candidate is ready, remains an unsigned candidate, keeps the required base-ref/verdict/quality checks, and the preview writes nothing" (L42-L44) | behavior/status | current (what passing proves) | `scripts/ops/pptforge_activate.py` | — | pending | Unsigned candidate and no-write preview. |
| C12 | "The report is deterministic for the fixed inputs: the same run produces byte-identical JSON and the same result digest." (L46-L47) | behavior | current | E2E report serialization | — | pending | Byte-identical JSON plus same digest. |
| C13 | "**Not a live GitHub run.** No webhook is delivered, no check run is created, no ruleset is exported or updated, and no pull request or merge queue exists." ... "**Not a live GitLab run.** No GitLab webhook, runner, commit status, project, or merge request is contacted." (L51-L57) | status | current (negative) | live host APIs not exercised | — | pending | Two host families; each bullet is a set of negative host operations. |
| C14 | "**Not a live root operation.** No root key is read, held, used, or rotated. The root-signed registry in the activation plan is an unsigned fixture candidate whose signature value comes from a deterministic fake signer." ... "**Not a live GitHub App.** No App, installation, token, OAuth exchange, session, store, or Remote UI is started." (L57-L63) | status | current (negative) | root path; control-plane app/web/auth/store | — | pending | Root registry is an unsigned fixture with fake signer. |
| C15 | "**Not real cryptography.** Reviewer and gate signatures are fake strings checked by injected fake ports." ... "**Not OS isolation.** ... it does not prove a container, namespace, seccomp filter, or VM." (L64-L70) | status | current (negative) | fake signature ports; workspace isolation | — | pending | "verified" means fake-port acceptance, not Ed25519/cosign. |
| C16 | "**Not merge authority.** The report is local evidence only. It is not a permit, ledger record, required check, root approval, or authorization to merge" ... "**Not PPTForge activation.** The activation stage is readiness and preview only." (L71-L77) | authority | current (negative) | report consumers; activation stage | — | pending | Five things the report is not; live activation gates remain. |
| C17 | "PYTHONPATH=src .venv/bin/python tools/final_state_e2e.py --json --require-pass" (L82) | command/flags | current | `tools/final_state_e2e.py` CLI | — | pending | Exact command; exit codes at L87-L90: 0 completed, 1 stage failed under `--require-pass`, 2 harness could not complete. |
| C18 | "PYTHONPATH=src .venv/bin/python -m unittest tests.e2e.admission.test_final_state_e2e -q" (L95) | command/path | current | `tests.e2e.admission.test_final_state_e2e` | — | pending | Focused test module path. |
| C19 | "No network access: the harness makes no network call and starts no host API client." ... "No live writes: the only files written are the base/head fixture and the base-ref workspace below a temporary directory, which is removed before the harness returns." (L100-L108) | behavior/security | current | harness network/filesystem behavior | — | pending | Five safety properties at L100-L112, including no secrets/keys, no absolute paths, no timestamps. |
| C20 | "The tool lives under `tools/`, so the reviewed change that lands it must also classify it in the gate script set (pinned or an explicit development utility) through the normal root-owned pin path." (L140-L143) | path/authority | current requirement | `GATE_SCRIPT_FILES` / gate pin path | — | pending | Tool classification obligation on the landing change. |

## Findings

- Not judged. This page is a current, deliberately bounded local-evidence harness; most claims are negative scope statements.
- Doc-internal consistency: C03 says six sandbox digests, C06 enumerates six bound digest kinds; C08 lists five binding dimensions.
- Design/implementation conflict (if any): not assessed here.
- Target claim that is correctly not implemented: not assessed here.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: none
- `owner_decision`: no
- Next action: code verifier checks the harness stages, report schema, exit codes, test path, and the tool's gate-script classification.
