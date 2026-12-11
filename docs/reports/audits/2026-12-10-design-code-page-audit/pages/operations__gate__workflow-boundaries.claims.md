# Page audit: docs/operations/gate/workflow-boundaries.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (static guard)
Audit state: claims-extracted
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page is explicit that the guard is defense-in-depth and not the authoritative live-GitHub control; claims keep that limitation.
- No code agreement is assessed; Evidence lists candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C01 | "Status: read-only static guard. `.github/workflows/ci.yml` runs it on every pull request and on pushes to `main`, over the workflow files from the checked-out revision. It is defense-in-depth, not the authoritative control." (L3-L5) | status/workflow | current | `.github/workflows/ci.yml` | — | pending | Trigger set and checked revision. |
| C02 | "`scripts/check_workflow_boundaries.py` inspects `.github/workflows/*.yml` for privileged workflow wiring that would bypass the admission environment. It never executes a workflow, never uses the network, and never reads secret values." (L7-L9) | path/behavior | current | `scripts/check_workflow_boundaries.py` | — | pending | Three negative behavior guarantees. |
| C03 | "Because the guard runs on the PR checkout, a PR can edit workflow files or the guard itself. Required reviews for gate-critical files, the trusted base revision, and GitHub's environment configuration remain authoritative." (L11-L13) | authority/limitation | current | guard runner; gate-critical review rules | — | pending | Passing report is not proof the live boundary is configured correctly. |
| C04 | "**No `pull_request_target`.** Any workflow whose `on:` trigger includes `pull_request_target` fails." (L18-L19) | behavior/rule | current | workflow scanner rule 1 | — | pending | Any trigger occurrence is a failure. |
| C05 | "**Privileged jobs need the admission environment.** A job that references a privileged secret must have a job-level `environment:` equal to `admission` (configurable with `--environment`)." (L20-L22) | permission/behavior | current | workflow scanner rule 2; `--environment` | — | pending | Privileged references include `secrets.CHANGE_HARNESS_*`, `secrets.*CHANGE_HARNESS*`, and dynamic `secrets[...]` subscripts (L23-L26). |
| C06 | "**Environment jobs must not reference PR head.** A job with a job-level environment fails if any job or step value (including `with`, `run`, `env`, and job-level fields) contains:" ... "`github.event.pull_request.head`" ... "`workflow_run.head_sha`" ... "`head.sha`" ... "`refs/pull`" ... "`pull/<n>/head` or `pull/<n>/merge`" (L29-L36) | behavior/rule | current | workflow scanner rule 3 | — | pending | Five marker families; broader than checkout-only. |
| C07 | "**Files must parse safely.** Malformed YAML, duplicate keys, unsupported YAML constructs, and unexpected indentation fail closed." (L39-L40) | behavior/fail-closed | current | workflow scanner rule 4 | — | pending | Parse safety rather than best-effort parsing. |
| C08 | "A file with no findings prints `PASS`. Each finding prints `FAIL <path>:<line>: <reason>`. The process exits `0` when every workflow passes, `1` when any finding exists, and `2` for invalid CLI usage." (L42-L44) | output/exit-code | current | checker output and exit codes | — | pending | Exact output format and 0/1/2 mapping. |
| C09 | "python3 scripts/check_workflow_boundaries.py" ... "python3 scripts/check_workflow_boundaries.py --environment admission" ... "python3 scripts/check_workflow_boundaries.py --root ." (L49-L51) | command/flags | current | checker CLI | — | pending | Three supported invocation forms. |
| C10 | "`--root` defaults to the repository containing the script. There is no network access, no GitHub API call, and no secret resolution." (L54-L55) | default/behavior | current | checker root resolution | — | pending | Default root and three no-side-effect guarantees. |
| C11 | "The checker uses a small line-aware YAML subset parser. It does not require or import PyYAML to parse workflows. It supports the mapping, block-sequence, scalar, quoted-scalar, flow-list, flow-map, and block-scalar forms used by the current workflows, and preserves line numbers for findings." (L59-L62) | behavior/parser | current | checker YAML subset parser | — | pending | Seven supported forms; no PyYAML dependency. |
| C12 | "Any construct outside that subset is rejected rather than guessed. On a parse error the report says `cannot parse workflow safely`, includes the line, and explains that PyYAML is unavailable or available for an independent manual cross-check." (L64-L67) | behavior/error | current | parse-error reporting | — | pending | Reject-not-guess and exact message fragment. |
| C13 | "A passing report means the checked files match the static rules above. It does **not** prove that:" ... "the `admission` environment exists" ... "required reviewers, wait timers, deployment branch policies, or environment secrets are configured correctly" ... "repository or organization secrets resolve to the expected values" ... "a reusable workflow or composite action does not introduce privileged wiring" ... "PR code is not obtained through a raw `git fetch`/`git checkout`, a downloaded archive, or another action" ... "GitHub's live evaluation of `on:`, `environment:`, or expression contexts matches this static model" (L73-L85) | limitation | current (negative) | static guard coverage | — | pending | Six explicit non-proofs. |
| C14 | "GitHub environment configuration and the GitHub Actions evaluator remain authoritative. Re-run this guard after changing workflows, and verify environment settings in GitHub before relying on the boundary." (L87-L89) | authority/procedure | current | operational procedure | — | pending | Re-run and manual verification requirement. |
| C15 | "Rule 3 applies to `workflow_run` contexts as well. An environment job that needs PR-head values should obtain them from a keyless job or a reviewed artifact, not by fetching or checking out PR code with the admission environment. Do not weaken the rule for one workflow; change the workflow." (L93-L96) | behavior/procedure | current | `workflow_run` usage pattern | — | pending | Rule-3 scope extension and prescribed alternative. |
| C16 | "python3 -m unittest tests.test_check_workflow_boundaries -v" (L101) | command/path | current | `tests.test_check_workflow_boundaries` | — | pending | Test module and verbose invocation; coverage list at L104-L108. |

## Findings

- Not judged. All claims are current behavior/limits of the static guard.
- Doc-internal consistency: C05 says any missing/unnamed/dynamic/different environment fails (L27-L28), which is consistent with the executable rule description.
- Design/implementation conflict (if any): not assessed here.
- Target claim that is correctly not implemented: not assessed here.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: none
- `owner_decision`: no
- Next action: code verifier maps C02 and C04-C16 to the checker, CI workflow, and test module.
