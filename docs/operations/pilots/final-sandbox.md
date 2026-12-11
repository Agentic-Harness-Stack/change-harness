# Final-state sandbox orchestrator

Status: local evidence combiner. It is not an authority, it is not part of the
enforced merge path, and it is not a live GitHub or GitLab record.

`tools/final_sandbox.py` combines the two existing local behavior matrices into
one deterministic report:

- a base-ref sandbox report from `tools/base_ref_sandbox.py` (the local
  GitHub-shaped base-overlay run), and
- a GitLab sandbox report from `tools/gitlab_sandbox.py` (normally the full
  `--matrix` report, or a single fixture report).

It reads only those two JSON documents. It does not run a test command, does not
open a network connection, does not read key material, and does not write
anything except its stdout. The [base-ref sandbox](base-ref-sandbox.md), the
[private GitLab runbook](../providers/gitlab-self-hosted.md), and the
[PPTForge pilot](pptforge-pilot.md) define the inputs it trusts.

## What the final matrix proves

For the exact sanitized reports supplied, a completed `ok: true` report proves:

- the base-ref report passed: the trusted base overlay ran, exited `0`, and did
  not time out, replay, duplicate, or report a digest mismatch;
- the GitLab report passed: the matrix completed with no failed case, the
  expected status semantics are blocking where they must be, and the report
  carries its own bound matrix, protected-variable, and result digests;
- GitHub/GitLab digest parity where the two reports describe the same inputs:
  the base report's base, head, test, environment, output, and result digests
  bind their aliases and recompute from the report evidence; the GitLab matrix
  binds its case list and result; and a fixture-mode GitLab report or a matrix
  run whose fixture matches the base report must agree on every shared digest;
- the GitLab matrix proves the base test input and output digests stay equal
  across a head test deletion and a head test tamper while the head digest
  changes;
- the R3 rehearsal is present: the base-ref pass, `sandbox_positive`, the pass
  status, C0 blocking, and the full negative set are all in the matrix;
- C0 still blocks: `status_c0` carries risk `C0`, a `failed` commit status, and
  a description that names C0 even though the fixture command passed;
- the negative matrix is present and correct: failing head, test deletion, test
  tamper, timeout, replay/duplicate refusal, symlink/absolute overlay refusal,
  and the webhook token/project/SHA rejection cases;
- replay evidence is refused: neither input is a replayed or duplicate report,
  and the matrix itself proves a duplicate result is rejected;
- the reports are sanitized: neither declares network use or secrets, no
  absolute path or traversal segment appears in either document, and no secret
  marker appears; and
- the combined result is deterministic: the same inputs produce byte-identical
  JSON with a `result_digest` that binds the case list, parity payload, R3, C0,
  negative set, and input digests.

## What the final matrix does not prove

- **No OS isolation.** Neither input tool isolates its test command at the
  operating-system level, and this combiner runs no command at all. A green
  matrix does not prove a network namespace, container, seccomp filter, or VM
  was used.
- **Not merge authority.** The combined report is local evidence, not a
  signature, permit, ledger record, required check, or merge authorization. The
  verdict, permit, ledger, and host required checks remain the authority. A
  green final matrix does not authorize a merge.
- **No live GitHub.** No GitHub App runs, no check run appears, and no live
  pull request is read. The base overlay is a local directory or local-commit
  run.
- **No live GitLab.** No GitLab webhook is delivered, no runner starts, no
  commit status is published, and no merge request is read. The GitLab matrix
  is a local simulation against fixtures.
- **No live R3 claim.** The R3 case is an R3-path rehearsal, not proof that the
  first live R3 pull request ran the final policy. The R3 profile phases,
  quality matrix, merge queue, per-deployment Apps, reviewer seats, and ledger
  remain live activation requirements. An R2 Phase B deployment may use the
  same local evidence but must not describe it as R3 evidence or as proof that
  the release freeze is lifted.
- **No test-quality or coverage proof.** A pass means the trusted base tests did
  not fail for this fixture. It does not prove the tests cover the change, that
  the change is correct, or that the dependency set matches CI.
- **No tamper-proof store.** A local user can forge a report. The combiner
  checks internal binding and sanitization, not a remote signature or an
  immutable record.
- **No hidden-suite evidence.** The hidden suite stays disabled; this matrix
  does not run it and does not replace it.

## Inputs

| Input | Producer | Required shape |
|---|---|---|
| `--base-report` | `tools/base_ref_sandbox.py --json` | `change-harness/base-ref-sandbox/*`; `ok`, `passed`, `ran`, exit state, six digests |
| `--gitlab-report` | `tools/gitlab_sandbox.py --matrix --json` | `change-harness/gitlab-sandbox/*`; matrix cases, digests, protected-variable model (or a fixture report with `sandbox`, `decision`, `commit_status`) |

A missing file, a symlink, an oversized document, invalid JSON, a non-object
document, an unknown schema, or a missing/wrongly typed evidence field is a
malformed input. The tool fails closed and exits `2`; it never turns a malformed
input into a pass.

## Evidence matrix

| Scenario | Expected combined result | What it demonstrates |
|---|---|---|
| Both reports pass | `ok: true`, `result: passed`, `failed: 0` | The two local matrices agree on a clean fixture |
| One report fails | `ok: false`, reason names `base_ref_pass` or `gitlab_evidence_pass` | A failing input cannot be averaged away |
| Missing R3 support | `ok: false`, reason names `r3_evidence` | R3 cannot be claimed without the pass-status chain |
| Missing C0 | `ok: false`, `c0.present: false`, reason names C0 | A pass matrix cannot omit the C0 blocker |
| Digest mismatch | `ok: false`, parity mismatch | Evidence is bound to the inspected bytes |
| Replay marker | `ok: false`, reason names `replay_refused` | Replayed or duplicate evidence is refused |
| Absolute or traversing path or secret | `ok: false`, reason names `sanitized_reports` | Reports cannot leak paths or secret material |
| Missing or malformed report | exit `2`, no report | Fail closed before any decision |
| Repeated run | identical JSON | The verdict is deterministic |

## Exact commands

Run the tests and the local matrix:

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.integration.gate.test_final_sandbox -q

PYTHONPATH=src .venv/bin/python tools/base_ref_sandbox.py \
  --base /path/to/pptforge-base \
  --head /path/to/pptforge-head \
  --test-command "python -m pytest" \
  --json > /tmp/base-report.json

PYTHONPATH=src .venv/bin/python tools/gitlab_sandbox.py \
  --matrix --json --require-pass > /tmp/gitlab-report.json

PYTHONPATH=src .venv/bin/python tools/final_sandbox.py \
  --base-report /tmp/base-report.json \
  --gitlab-report /tmp/gitlab-report.json \
  --json --require-pass
```

The GitLab matrix remains the required input for a complete final pass because
it carries the baseline cases (`sandbox_positive`, `test_deletion`,
`test_tamper`, `status_*`, and the negatives). A single GitLab fixture report
can be combined for digest-parity checks, but it does not carry the matrix
cases and will not produce a complete pass. Use `--no-require-r3` only for a
diagnostic run that deliberately omits the R3 support chain; it does not relax
the C0 or negative requirements.

Exit codes:

- `0`: inspection completed; read `ok`, `reasons`, and `matrix.cases`;
- `1`: `--require-pass` was supplied and the combined result is not ok;
- `2`: an input could not be read or was malformed, so no report was produced.

## How it feeds the PPTForge tracks

Before PPTForge required checks are enabled on either track, run the base-ref
rehearsal and the GitLab matrix, then run this combiner against both JSON
reports and retain the combined report with the activation evidence. It is the
single artifact that shows the local overlay, the GitHub-shaped pass, the
GitLab-shaped pass, digest parity, C0 blocking, the R3 rehearsal, the negative
matrix, replay refusal, and sanitization were all present at the same time.

It is supporting evidence only. On the R3 track, the first live R3 pull request
still needs the real `quality` matrix, the observed `base-ref` check name, the
`change-harness/verdict` check, the merge queue, the ledger
`CONSUMED`/`MERGED` sequence, and the C0 root-approval path described in the
[PPTForge pilot](pptforge-pilot.md). The Phase B R2 track runs the same
rehearsal before its R2 canary, keeps the R2 profile, and makes no R3 claim; an
R2 canary does not lift the release freeze, which still requires a real R3
change live. If the combined report is not ok, stop and fix the input; do not
enable the required checks to work around it.

This tool lives under `tools/`, so the reviewed change that lands it must also
classify it in the gate script set (pinned or an explicit development utility)
through the normal root-owned pin path. The tool itself edits no policy, pin,
workflow, or trusted-test file.

## Safety properties

- It makes no network call and starts no process.
- It reads each report at most once and never writes outside stdout.
- It refuses symlinked report paths and documents larger than 8 MiB.
- It scans every string for absolute paths, traversal segments, and secret
  markers, and reports only the field location, never the offending value.
- It rejects replayed or duplicate input reports even though the GitLab matrix
  must contain a replay-refusal case as evidence.
- It publishes no raw test output, no environment values, no tokens, and no
  temporary paths.
