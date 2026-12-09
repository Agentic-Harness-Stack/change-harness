# Zizmor triage (2026-12-08)

- Tool: zizmor 1.33.1 (pinned binary download in CI; the third-party Action is not used because the org Actions allowlist caused `ci` startup_failure)
- Mode: offline, pinned binary, `--min-severity high`; SARIF artifact only
- Result: **29 high findings**; CI keeps zizmor **advisory** (`advanced-security: false`).

## Findings by class

| Class | Count | Files | Meaning | Decision |
|---|---:|---|---|---|
| `template-injection` | 17 | `change-harness-enforce.yml`, `change-harness-pr.yml`, `change-harness-verify.yml`, `verdict.yml` | `${{ inputs.* }}` / context values expand inside `run:` blocks; caller-controlled values can break shell quoting | Fix by moving values to `env:` and referencing quoted `$VAR`; 17 sites need a C0 workflow review. |
| `github-app` | 6 | `change-harness-enforce.yml`, `change-harness-pr.yml`, `change-harness-verify.yml` | GitHub App token action use; intentional privileged design | Review token scope/audience and pin the action; keep out of PR-triggered jobs. |
| `github-env` | 5 | `verdict.yml` | Values written to `GITHUB_ENV` from possibly untrusted inputs | Audit each write; use a fixed allowlist or avoid `GITHUB_ENV` for untrusted data. |
| `dangerous-triggers` | 1 | `verdict.yml` | `workflow_run` is a privileged trigger | Intentional adjudication path; keep the artifact/trust-root checks and do not add untrusted checkout refs. |

## Why blocking is deferred

Making zizmor blocking now would either:

- fail every workflow run on the 29 existing findings, or
- require disabling the rules wholesale, which hides real risk.

The correct path is a dedicated C0 workflow-hardening change:

1. Move `inputs.*`/context values into job/step `env:` and use quoted shell
   variables (template injection).
2. Review the GitHub App token scopes and `GITHUB_ENV` writes.
3. Keep `workflow_run` but document and test the artifact trust root.
4. Re-run zizmor with `--min-severity high` and only then switch the action to
   blocking.

Until then, zizmor is a **review signal**, not a gate.
