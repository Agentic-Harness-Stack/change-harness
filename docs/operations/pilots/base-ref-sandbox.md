# Base-ref sandbox

Status: local evidence harness. It is not an authority and it is not part of
the enforced merge path.

`tools/base_ref_sandbox.py` reproduces the trust shape of the base-ref
workflow on a local base/head pair. It copies the head tree into a temporary
workspace, replaces the trusted test and test-configuration paths with the base
copies, neutralizes the head pytest table in `pyproject.toml`, and runs the
trusted base-owned command there. The command's dependencies must already be
installed in the interpreter that runs the sandbox; the harness installs
nothing.

The canonical workflow template is
[`templates/hosts/github/base-ref.yml`](../../../templates/hosts/github/base-ref.yml);
its active copy is `.github/workflows/base-ref.yml`. The
[PPTForge pilot](pptforge-pilot.md) explains where the sandbox report fits
before enforcement is enabled.

## What the sandbox proves

A completed report proves only the following, for the exact inputs it
inspected:

- the head tree was copied and the trusted base overlay replaced `tests/`,
  `profiles/`, `change-harness.yaml`, and the configured test-runner files, so
  a head change could not delete, weaken, or replace the base test that ran;
- the trusted command ran in the temporary head workspace with an allowlisted
  environment, no inherited secret values, and no dependency installation;
- the exit code and the stdout/stderr bytes that were observed, bound by
  SHA-256 digests rather than by unverified text;
- the base and head tree digests, the trusted test-input digest, the command
  environment digest, and a result digest that binds those values together;
- that the harness itself made no network calls and removed its temporary
  workspace before returning.

When `--require-pass` is used, the harness exits non-zero unless the command
passed and every supplied evidence check matched. A missing base test set,
a digest mismatch, a duplicate/replayed result, a timeout, or a non-zero exit
is a failure, not a pass with a warning.

## What the sandbox does not prove

- **No OS isolation.** The test command is trusted base-owned input, but it is
  not sandboxed at the operating-system level. It can still read files the
  running user can read, write outside the workspace if the OS permits it, or
  make network calls itself. The harness does not install a network namespace,
  seccomp filter, container, or VM.
- **Not evidence authority.** A report is local evidence, not a signature, not
  a host CI record, not a permit, and not a merge authorization. The report is
  not evidence authority. The verdict, permit, ledger, and host required checks
  remain the authority. A green local report does not authorize a merge.
- **No proof of test quality or coverage.** A pass means the trusted base tests
  did not fail against the head code. It does not prove that the tests cover
  the change, that the head is correct, or that the dependency set is what CI
  will use.
- **No remote or immutable input guarantee.** Directory inputs are read from
  the local filesystem. A local commit SHA is resolved only inside `--repo`
  with local git commands; nothing is fetched or verified against a remote.
  Use an audited checkout when the input provenance matters.
- **No tamper-proof replay store.** Duplicate detection works only when a
  prior report is explicitly supplied with `--replay-result`. A local user can
  always forge a new report; that is why the report is not authority.

## Evidence matrix

| Mode | Scenario | Expected report | What it demonstrates |
|---|---|---|---|
| Pass | Base tests pass against the head code | `ok: true`, `passed: true`, `ran: true`, exit `0` | The overlay and trusted command work |
| Base test deletion | Head deletes its `tests/` directory | Base `tests/` still runs | A head cannot remove the deciding test |
| Base test tampering | Head rewrites or weakens its test files | Base test input and output digests are unchanged | A head cannot substitute its own test |
| Failing head | Head source violates the base contract | `ok: false`, `passed: false`, non-zero exit | The base test still judges head code |
| Missing base tests | Base has no `tests/` directory | `ok: false`, `ran: false`, reason names the missing overlay | Fails closed instead of silently passing |
| Symlink or absolute path | A tree contains a symlink, or an overlay path is absolute/traversing | `SandboxError`, exit `2`, no command run | The trusted input cannot escape the tree |
| Timeout | The command exceeds `--timeout` | `timed_out: true`, `ok: false`, no exit code, process group killed | A hang is blocking and cleanup still runs |
| Replay/duplicate result | A prior report is supplied for the same run | `replayed: true`, `duplicate: true`, `ok: false` | Duplicate evidence is refused, not counted twice |
| Digest mismatch | An expected base/head/test/environment/result digest differs | `ok: false`, `ran: false` for input checks, reason starts `digest mismatch` | The run is bound to the inspected evidence |

## Result JSON

`--json` prints a deterministic report. The same inputs and the same observed
output produce the same JSON. It contains no timestamps, no durations, and
no absolute temporary paths.

| Field | Meaning |
|---|---|
| `schema` | Report schema identifier |
| `base` / `head` | `kind` (`directory` or `commit`), commit `sha` when applicable, `digest`, `digest_kind: tree` |
| `base_digest` / `head_digest` | Deterministic tree digests over relative names, modes, and bytes |
| `command` / `test_command` | The trusted command that ran or would have run |
| `ran`, `exit_code`, `timed_out` | Whether the command ran and how it ended |
| `stdout_sha256` / `stderr_sha256` / `output_digest` | Digests of the observed streams; the raw output is not copied into the report |
| `test_digest` / `test_file_digest` | Digest of the trusted test and test-configuration inputs after overlay and pytest neutralization |
| `test_files` | The relative paths, presence, modes, sizes, and per-file SHA-256 values covered by `test_digest` |
| `environment_digest` | Digest of the allowlisted command environment with sandbox roots normalized |
| `environment` | Environment variable names and the normalization note; values are not published |
| `policy` | Policy name, SHA-256, provider, and hidden-suite setting when available |
| `ok` / `reasons` | The evidence decision and every blocking reason |
| `passed` / `failure_reason` | Compatibility aliases for the command outcome and the first reason |
| `result_digest` | SHA-256 binding of the schema, digests, command, exit state, and policy digest |
| `expectations` | Supplied expected digests and whether each matched |
| `replay` / `duplicate` | Prior-result binding and duplicate status |
| `network`, `secrets`, `isolation` | Static claims about the harness, not about the test command's OS behaviour |

An `ok: false` report is still useful evidence: it states exactly which
invariant failed. Do not rewrite it into a pass, and do not use it as a merge
authority.

## How to run before PPTForge enforcement

Install the test dependencies in the interpreter that will run the sandbox
first. The sandbox never installs them itself.

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.integration.gate.test_base_ref_sandbox -q

python tools/base_ref_sandbox.py \
  --base /path/to/pptforge-base \
  --head /path/to/pptforge-head \
  --test-command "python -m pytest" \
  --json
```

Use a policy document when the command and provider must come from the root
kit:

```bash
python tools/base_ref_sandbox.py \
  --repo /path/to/local/pptforge-checkout \
  --base <base-sha> --head <head-sha> \
  --policy root/verification.json \
  --json \
  --require-pass
```

Use expected digests when a previous review or an approval binds exact inputs:

```bash
python tools/base_ref_sandbox.py \
  --base /path/to/pptforge-base \
  --head /path/to/pptforge-head \
  --test-command "python -m pytest" \
  --expect-base-digest <sha256> \
  --expect-head-digest <sha256> \
  --expect-test-digest <sha256> \
  --json \
  --require-pass
```

Use `--replay-result prior.json` to check a prior report before counting it
again. The harness refuses a duplicate run or a report whose digests do not
bind to the current inputs.

Successful run, failed test, timeout, missing base tests, and malformed
evidence all remain distinguishable:

- exit `0`: inspection completed; read `ok` and `reasons` from the report;
- exit `1`: `--require-pass` was supplied and the result was not ok;
- exit `2`: the fixture, policy, command, or evidence could not be inspected
  safely, so no report was produced.

Before enabling PPTForge enforcement, run the sandbox against a disposable
base/head rehearsal pair and retain the JSON report with the activation
evidence. The report is supporting evidence for the local overlay and command;
the host `base-ref` check, the verdict, and the permit remain the deciding
authority. If the sandbox reports a mismatch or fails to run, stop and fix the
input rather than enabling the required check.

## Safety properties

- The harness makes no network calls and uses only local git verbs
  (`rev-parse`, `archive`).
- The command environment is an allowlist. Inherited secret variables and
  proxy configuration are not forwarded.
- `PIP_NO_INDEX=1` and `UV_OFFLINE=1` are set so accidental dependency
  installation cannot silently reach an index.
- Symlinks in either input tree, in overlay sources, in policy files, or in a
  replay report are refused. An absolute path is refused for overlay paths.
  Overlay paths must be relative, non-traversing, and outside excluded
  directories.
- The temporary workspace is removed even when the command times out or the
  inspection fails.
- The test command itself is not OS-isolated. Treat it as trusted base-owned
  code and do not run untrusted pull-request code as that command.
