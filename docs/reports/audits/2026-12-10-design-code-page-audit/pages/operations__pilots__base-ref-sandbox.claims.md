# Page audit: docs/operations/pilots/base-ref-sandbox.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (local evidence harness; explicitly not authority)
Audit state: claims-extracted
Doc reader: batch3-doc-2 (Doc Reader)
Code verifier: pending

## Scope notes

- The page is presented as current local tooling: a local evidence harness that is "not an authority and … not part of the enforced merge path" (L3-L4).
- The "What the sandbox does not prove" section is as material as the positive claims; those limitations are recorded rather than treated as defects.
- Command blocks are backslash-continued; quotes flatten only within a claim where noted.
- No code-agreement judgment is made in this file; Status and Evidence are left for the Code Verifier.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: local evidence harness. It is not an authority and it is not part of the enforced merge path." (L3-L4) | status/authority | current | candidate: `tools/base_ref_sandbox.py`; merge/verdict/permit path | pending | Explicit non-authority, non-enforced-path status. |
| C02 | "`tools/base_ref_sandbox.py` reproduces the trust shape of the base-ref workflow on a local base/head pair." (L6-L7) | path/behavior | current | candidate: `tools/base_ref_sandbox.py`; base-ref workflow | pending | Tool path and purpose. |
| C03 | "It copies the head tree into a temporary workspace, replaces the trusted test and test-configuration paths with the base copies, neutralizes the head pytest table in `pyproject.toml`, and runs the trusted base-owned command there." (L7-L10) / "The command's dependencies must already be installed in the interpreter that runs the sandbox; the harness installs nothing." (L10-L12) | behavior/order | current | candidate: sandbox overlay; `pyproject.toml` pytest table; command execution | pending | Overlay targets and no dependency installation. |
| C04 | "The canonical workflow template is [`templates/hosts/github/base-ref.yml`] (../../../templates/hosts/github/base-ref.yml); its active copy is `.github/workflows/base-ref.yml`." (L14-L16) | path | current | candidate: `templates/hosts/github/base-ref.yml`; `.github/workflows/base-ref.yml` | pending | Two exact paths; template/active relationship. |
| C05 | "- the head tree was copied and the trusted base overlay replaced `tests/`, `profiles/`, `change-harness.yaml`, and the configured test-runner files, so a head change could not delete, weaken, or replace the base test that ran;" (L25-L28) | behavior/security | current | candidate: overlay implementation; four named path classes | pending | Four overlay targets; deletion/tamper resistance claim. |
| C06 | "- the trusted command ran in the temporary head workspace with an allowlisted environment, no inherited secret values, and no dependency installation;" (L28-L30) | behavior/security | current | candidate: command environment allowlist; secret stripping | pending | Three environment properties. |
| C07 | "- the exit code and the stdout/stderr bytes that were observed, bound by SHA-256 digests rather than by unverified text;" / "- the base and head tree digests, the trusted test-input digest, the command environment digest, and a result digest that binds those values together;" (L31-L33) | behavior/schema | current | candidate: result digest computation; report binding | pending | Five digest classes plus result digest. |
| C08 | "- that the harness itself made no network calls and removed its temporary workspace before returning." (L34-L35) | behavior/security | current | candidate: sandbox network behavior; temp workspace cleanup | pending | Negative network claim plus cleanup guarantee. |
| C09 | "When `--require-pass` is used, the harness exits non-zero unless the command passed and every supplied evidence check matched. A missing base test set, a digest mismatch, a duplicate/replayed result, a timeout, or a non-zero exit is a failure, not a pass with a warning." (L37-L40) | behavior/exit | current | candidate: `--require-pass`; evidence check evaluation | pending | Five failure classes; no pass-with-warning. |
| C10 | "**No OS isolation.** The test command is trusted base-owned input, but it is not sandboxed at the operating-system level. It can still read files the running user can read, write outside the workspace if the OS permits it, or make network calls itself. The harness does not install a network namespace, seccomp filter, container, or VM." (L44-L48) | limitation/security | current | candidate: sandbox process isolation; namespaces/seccomp/container/VM | pending | Explicit absence of four isolation mechanisms. |
| C11 | "**Not evidence authority.** A report is local evidence, not a signature, not a host CI record, not a permit, and not a merge authorization. The report is not evidence authority. The verdict, permit, ledger, and host required checks remain the authority. A green local report does not authorize a merge." (L49-L52) | authority/limitation | current | candidate: verdict/permit/ledger authority; report use | pending | Four things the report is not; no merge authorization. |
| C12 | "**No proof of test quality or coverage.** A pass means the trusted base tests did not fail against the head code. It does not prove that the tests cover the change, that the head is correct, or that the dependency set is what CI will use." (L53-L56) | limitation | current | candidate: report semantics | pending | Three things a pass does not prove. |
| C13 | "**No remote or immutable input guarantee.** Directory inputs are read from the local filesystem. A local commit SHA is resolved only inside `--repo` with local git commands; nothing is fetched or verified against a remote. Use an audited checkout when the input provenance matters." (L57-L60) | limitation/scope | current | candidate: `--repo`; local git resolution | pending | Local-only input provenance. |
| C14 | "**No tamper-proof replay store.** Duplicate detection works only when a prior report is explicitly supplied with `--replay-result`. A local user can always forge a new report; that is why the report is not authority." (L61-L63) | limitation/behavior | current | candidate: `--replay-result`; duplicate detection | pending | Replay detection requires explicit prior report; forgeability. |
| C15 | "\| Pass \| Base tests pass against the head code \| `ok: true`, `passed: true`, `ran: true`, exit `0` \| ..." / "\| Base test deletion \| Head deletes its `tests/` directory \| Base `tests/` still runs \| ..." / "\| Base test tampering \| Head rewrites or weakens its test files \| Base test input and output digests are unchanged \| ..." (L69-L71) | behavior/output | current | candidate: evidence matrix cases; report fields | pending | Three expected report outcomes. |
| C16 | "\| Failing head \| ... \| `ok: false`, `passed: false`, non-zero exit \|" / "\| Missing base tests \| ... \| `ok: false`, `ran: false`, reason names the missing overlay \|" / "\| Symlink or absolute path \| ... \| `SandboxError`, exit `2`, no command run \|" (L72-L74) | behavior/failure | current | candidate: sandbox failure paths; `SandboxError` | pending | Input failure exits 2 before command execution. |
| C17 | "\| Timeout \| ... \| `timed_out: true`, `ok: false`, no exit code, process group killed \|" / "\| Replay/duplicate result \| ... \| `replayed: true`, `duplicate: true`, `ok: false` \|" / "\| Digest mismatch \| ... \| `ok: false`, `ran: false` for input checks, reason starts `digest mismatch` \|" (L75-L77) | behavior/failure | current | candidate: timeout handling; replay fields; digest mismatch reasons | pending | Timeout kills process group; exact field/reason values. |
| C18 | "`--json` prints a deterministic report. The same inputs and the same observed output produce the same JSON. It contains no timestamps, no durations, and no absolute temporary paths." (L81-L83) | output/schema | current | candidate: `--json` report serializer; result JSON fields (L85-L103) | pending | Determinism and three exclusions; field contract spans schema, base/head, digests, command, run state, stream/test/env digests, policy, ok/reasons, result_digest, expectations, replay, static claims. |
| C19 | "PYTHONPATH=src .venv/bin/python -m unittest tests.test_base_ref_sandbox -q" / "python tools/base_ref_sandbox.py --base /path/to/pptforge-base --head /path/to/pptforge-head --test-command \"python -m pytest\" --json" / "python tools/base_ref_sandbox.py --repo /path/to/local/pptforge-checkout --base <base-sha> --head <head-sha> --policy root/verification.json --json --require-pass" / "Use `--replay-result prior.json` to check a prior report before counting it again." (L114-L152) | command | current | candidate: `tests.test_base_ref_sandbox`; `tools/base_ref_sandbox.py` flags | pending | Exact invocations; exit contract at L157-L160 is exit 0 inspection completed, 1 `--require-pass` not ok, 2 unsafe/uninspectable input with no report. |
| C20 | "The harness makes no network calls and uses only local git verbs (`rev-parse`, `archive`)." / "The command environment is an allowlist. Inherited secret variables and proxy configuration are not forwarded." / "`PIP_NO_INDEX=1` and `UV_OFFLINE=1` are set so accidental dependency installation cannot silently reach an index." / "Symlinks in either input tree, in overlay sources, in policy files, or in a replay report are refused. … The temporary workspace is removed even when the command times out or the inspection fails." / "The test command itself is not OS-isolated. Treat it as trusted base-owned code …" (L171-L184) | security/behavior | current | candidate: network/git usage; environment allowlist; dependency-install guards; symlink/overlay path checks; cleanup | pending | Five safety properties; symlink/absolute-path refusals; test command still not OS-isolated. |

## Findings

- C09-C14 are explicit limitations that a verifier must not recast as failures; they define what a report does and does not establish.
- C15-C17 provide exact output-field contracts for each evidence-matrix mode.
- C19-C20 provide the command surface and safety properties, including offline dependency-install guards.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: none; the page explicitly marks OS isolation and authority as absent.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to compare C01-C20 against `tools/base_ref_sandbox.py`, `tests/test_base_ref_sandbox.py`, and the base-ref workflow/template.
