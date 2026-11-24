> Doctor is a readiness check, not a security boundary. It does not prove the local agent cannot read keys.

# Environment and R1 Readiness Doctor

Status: active (2026-11-23). Scope: one-command, read-only readiness check for
the privileged `admission` environment and the local R1 verification profile.

`scripts/doctor.py` reads the GitHub environment/deployment-policy/secret
metadata and the verification profile. It issues only HTTP `GET` requests and
never writes to the repository, the environment, or any secret store.

## Exact command

From the repository root, with a read-only token in `GITHUB_TOKEN`:

```bash
python scripts/doctor.py \
  --repo owner/repo \
  --environment admission \
  --profile profiles/change-harness.json \
  --token-env GITHUB_TOKEN
```

Add `--json` for deterministic machine-readable output:

```bash
python scripts/doctor.py \
  --repo owner/repo \
  --environment admission \
  --profile profiles/change-harness.json \
  --token-env GITHUB_TOKEN \
  --json
```

On PowerShell, set the token first:

```powershell
$env:GITHUB_TOKEN = "<read-only-token>"
python scripts/doctor.py --repo owner/repo --environment admission --profile profiles/change-harness.json --token-env GITHUB_TOKEN
```

`--repo` is the GitHub `owner/name` slug. `--environment` defaults to
`admission`, `--profile` defaults to `profiles/change-harness.json` in this
checkout, and `--token-env` defaults to `GITHUB_TOKEN`.

The token must be able to read the environment, its deployment branch policies,
its secret names, and repository-level Actions secret names. Secret **values**
are never requested; the GitHub API returns names and metadata only.

## What it checks

| Check | PASS | WARN | FAIL |
|---|---|---|---|
| `profile` | Profile loads and defines the `static`, `docs`, and `tests` phases, the `verify` and `merge` cadences, and `R0`/`R1` risks. `R1` must require `tests`. | - | File missing, invalid schema, missing phase/cadence/risk, or `R1` does not require `tests`. |
| `repository` | `--repo` is a valid `owner/name` slug. | - | Malformed slug. No API calls are made. |
| `token` | The named environment variable is set (the value is not printed). | - | The variable is missing or empty. No API calls are made. |
| `environment` | The named environment exists. | - | Missing (`404`) or unreadable (for example `401`/`403`). |
| `transport` | - | - | A GitHub API request failed (network, timeout, or invalid JSON); remaining remote checks are skipped. |
| `branch-policy` | Deployment is restricted to `main` by a custom branch policy containing only `main`. | `main` is allowed but other branches are also allowed, or the protected-branches policy is selected and `main` protection is not verified here. | No policy, wildcard/no-`main` custom policy, or unreadable policy. |
| `environment-secrets` | All required `CHANGE_HARNESS_*` secret **names** exist in the environment. | - | One or more names are missing or unreadable. |
| `repository-secrets` | No repository-level secret has a required environment secret name. | Repository-level copies with the same names still exist. | Repository secret names cannot be listed, so the absence of copies cannot be confirmed. |

Required environment secret names:

```text
CHANGE_HARNESS_APP_ID
CHANGE_HARNESS_INSTALLATION_ID
CHANGE_HARNESS_APP_PRIVATE_KEY
CHANGE_HARNESS_EVIDENCE_KEY
CHANGE_HARNESS_EVIDENCE_PASSWORD
CHANGE_HARNESS_PERMIT_KEY
CHANGE_HARNESS_PERMIT_PASSWORD
CHANGE_HARNESS_MERGER_APP_ID
CHANGE_HARNESS_MERGER_INSTALLATION_ID
CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY
```

The list covers the verifier/App secrets in `docs/design/production-secrets.md`
and the merger App secrets in `docs/design/merger-identity.md` and
`.github/workflows/verdict.yml`. The doctor compares names only.

## Exit codes and result

- `0`: no `FAIL` check. The overall result is `PASS`, or `WARN` when explicit
  warnings exist; warnings are listed in the output.
- `1`: at least one `FAIL` check.

The JSON result has this shape (key order is sorted; checks are emitted in a
fixed order):

```json
{
  "checks": [
    {"name": "profile", "reason": "...", "status": "PASS"},
    {"name": "environment", "reason": "...", "status": "FAIL"}
  ],
  "counts": {"fail": 1, "pass": 5, "warn": 0},
  "environment": "admission",
  "ok": false,
  "profile": "profiles/change-harness.json",
  "repository": "owner/repo",
  "schema": "change-harness/doctor/v0.1",
  "status": "FAIL"
}
```

## What this does not verify

The doctor is a readiness aid, not an authority or a complete audit. It does
**not** verify:

- the offline root key, root custody, root signatures, or `root/gates.lock`
  contents;
- agent private keys, cosign signatures, attestations, seat registration, or
  quorum;
- actual secret values, secret validity, rotation age, or that a key matches a
  public key;
- that privileged workflows declare `environment: admission` or that they are
  correctly wired;
- that `main` branch protection is enabled when the environment uses the
  protected-branches policy;
- rulesets, required checks, hidden tests, verification reports, permits, or
  merge-queue behavior;
- that repository-level secret deletion is complete after the check runs.

Those require the root ceremony, signed policy verification, workflow review,
and the admission/verification test suites.

## Integration note

`scripts/doctor.py` is a new file under the existing `scripts/*.py` gate
pattern. Once it is committed, `scripts/check_trust_policy.py` treats it as an
unpinned gate script until that existing script adds it to
`GATE_SCRIPT_FILES` and `root/gates.lock` is regenerated. This doctor change
does not modify those files.

## Example: fix a failed check

```text
FAIL branch-policy: deployment branch policy does not include 'main' (allowed: release)
```

Add a deployment branch policy for `main` and remove the other branch
deployments. Re-run the same command; `WARN` for extra repository-scoped
secret names is not a failure, but the copies should still be deleted after the
environment copies are verified.