# Page audit: docs/operations/pilots/final-sandbox.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed
Audit state: claims-extracted
Doc reader: kilo (batch3-doc-3)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: local evidence combiner. It is not an authority, it is not part of the enforced merge path, and it is not a live GitHub or GitLab record." L3-4 | authority/status | current | candidate: `tools/final_sandbox.py` | pending | - |
| C2 | "`tools/final_sandbox.py` combines the two existing local behavior matrices into one deterministic report" L6-7 | path/behavior | current | candidate: `tools/final_sandbox.py` | pending | - |
| C3 | "a base-ref sandbox report from `tools/base_ref_sandbox.py` ... and a GitLab sandbox report from `tools/gitlab_sandbox.py`" L9-11 | path | current | candidate: `tools/base_ref_sandbox.py`, `tools/gitlab_sandbox.py` | pending | - |
| C4 | "It reads only those two JSON documents. It does not run a test command, does not open a network connection, does not read key material, and does not write anything except its stdout." L14-16 | behavior/permissions | current | candidate: `tools/final_sandbox.py` | pending | - |
| C5 | "the base-ref report passed: the trusted base overlay ran, exited `0`, and did not time out, replay, duplicate, or report a digest mismatch" L23-25 | behavior | current | candidate: `tools/final_sandbox.py`, `tools/base_ref_sandbox.py` | pending | - |
| C6 | "the GitLab report passed: the matrix completed with no failed case, the expected status semantics are blocking where they must be, and the report carries its own bound matrix, protected-variable, and result digests" L26-28 | behavior/schema | current | candidate: `tools/gitlab_sandbox.py`, `tools/final_sandbox.py` | pending | - |
| C7 | "GitHub/GitLab digest parity where the two reports describe the same inputs: the base report's base, head, test, environment, output, and result digests bind their aliases and recompute from the report evidence" L29-33 | schema/behavior | current | candidate: `tools/final_sandbox.py` parity checks | pending | six named base digests |
| C8 | "the GitLab matrix proves the base test input and output digests stay equal across a head test deletion and a head test tamper while the head digest changes" L34-36 | behavior | current | candidate: `tools/gitlab_sandbox.py` matrix, `tools/final_sandbox.py` | pending | - |
| C9 | "the R3 rehearsal is present: the base-ref pass, `sandbox_positive`, the pass status, C0 blocking, and the full negative set are all in the matrix" L37-38 | behavior | current | candidate: `tools/gitlab_sandbox.py` R3 cases, `tools/final_sandbox.py` | pending | - |
| C10 | "C0 still blocks: `status_c0` carries risk `C0`, a `failed` commit status, and a description that names C0 even though the fixture command passed" L39-40 | behavior/schema | current | candidate: `tools/final_sandbox.py`, `tools/gitlab_sandbox.py` | pending | - |
| C11 | "the negative matrix is present and correct: failing head, test deletion, test tamper, timeout, replay/duplicate refusal, symlink/absolute overlay refusal, and the webhook token/project/SHA rejection cases" L41-43 | behavior/count | current | candidate: `tools/gitlab_sandbox.py`, `tools/final_sandbox.py` | pending | - |
| C12 | "the combined result is deterministic: the same inputs produce byte-identical JSON with a `result_digest` that binds the case list, parity payload, R3, C0, negative set, and input digests" L49-51 | behavior/schema | current | candidate: `tools/final_sandbox.py` | pending | - |
| C13 | "**No OS isolation.** Neither input tool isolates its test command at the operating-system level, and this combiner runs no command at all." L55-56 | limitation | current | candidate: `tools/base_ref_sandbox.py`, `tools/gitlab_sandbox.py`, `tools/final_sandbox.py` | pending | - |
| C14 | "**Not merge authority.** The combined report is local evidence, not a signature, permit, ledger record, required check, or merge authorization." L59-61 | authority | current | candidate: `tools/final_sandbox.py`, verdict/permit/ledger code | pending | - |
| C15 | "**No live GitHub.** No GitHub App runs, no check run appears, and no live pull request is read. ... **No live GitLab.** No GitLab webhook is delivered, no runner starts, no commit status is published" L63-68 | status/limitation | current | candidate: `tools/final_sandbox.py`, sandbox tools | pending | - |
| C16 | "**No live R3 claim.** The R3 case is an R3-path rehearsal, not proof that the first live R3 pull request ran the final policy. The R3 profile phases, quality matrix, merge queue, per-deployment Apps, reviewer seats, and ledger remain live activation requirements." L69-72 | status/target | target | candidate: live R3 activation surfaces, `docs/operations/pilots/pptforge-pilot.md` | pending | explicitly not live |
| C17 | "`--base-report` ... `change-harness/base-ref-sandbox/*`; `ok`, `passed`, `ran`, exit state, six digests" L86 / "`--gitlab-report` ... `change-harness/gitlab-sandbox/*`; matrix cases, digests, protected-variable model" L87 | schema/path | current | candidate: `tools/final_sandbox.py` input validation | pending | - |
| C18 | "A missing file, a symlink, an oversized document, invalid JSON, a non-object document, an unknown schema, or a missing/wrongly typed evidence field is a malformed input. The tool fails closed and exits `2`" L89-92 | behavior/exit | current | candidate: `tools/final_sandbox.py` | pending | - |
| C19 | "`PYTHONPATH=src .venv/bin/python tools/base_ref_sandbox.py ... --json` ... `tools/gitlab_sandbox.py --matrix --json --require-pass` ... `tools/final_sandbox.py --base-report ... --gitlab-report ... --json --require-pass`" L115-127 | command/flags | current | candidate: `tools/`, tests | pending | - |
| C20 | "`0`: inspection completed; read `ok`, `reasons`, and `matrix.cases`; `1`: `--require-pass` was supplied and the combined result is not ok; `2`: an input could not be read or was malformed, so no report was produced." L140-142 | behavior/exit | current | candidate: `tools/final_sandbox.py` | pending | - |

## Scope notes

- Current portions: combiner status, two-input contract, proof/non-proof matrices, input shapes, fail-closed behavior, exact commands, exit codes, safety properties.
- Target portion: C16's live R3 activation requirements and the PPTForge activation sequence (first live R3 PR needs real quality matrix, observed `base-ref` check, verdict check, merge queue, ledger `CONSUMED`/`MERGED`, C0 root approval).
- The page also requires the GitLab matrix as the complete-pass input (a single fixture report cannot complete a pass) and lists 8 MiB/symlink refusal and replay-refusal safety rules; not extracted under the 20-claim cap.
- No code verification performed; evidence column lists candidate surfaces only.
