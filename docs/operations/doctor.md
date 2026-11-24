> Doctor is a readiness check, not a security boundary. It does not prove the local agent cannot read keys.

# Environment and R1 Readiness Doctor

Status: active (2026-11-24). Scope: one-command, read-only readiness check for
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
| `root-instance` | `root/self-hosted.json` is valid and points at existing files, or the tree has no marker and is read as a consumer deployment. | - | The marker is unreadable, not a JSON object, has the wrong schema or kind, or references a missing file. |
| `template-identity` | Every `root/*.example.*` file is free of factory App ids, trustee ids, and fingerprints. | No template files found. | A template carries `5871655`, `5875157`, `ralf003`, a `c6:6f:23` fingerprint prefix, or an `Agentic-Harness-Stack` name. |
| `live-root-identity` | A self-hosting tree keeps its own identity, or a consumer's live root files carry no factory identity. | - | A tree without the self-hosted marker has `trustees.yaml`, `apps.yaml`, or `authority.yaml` carrying factory identity. |
| `repository` | `--repo` is a valid `owner/name` slug. | - | Malformed slug. No API calls are made. |
| `token` | The named environment variable is set (the value is not printed). | - | The variable is missing or empty. No API calls are made. |
| `environment` | The named environment exists. | - | Missing (`404`) or unreadable (for example `401`/`403`). |
| `transport` | - | - | A GitHub API request failed (network, timeout, or invalid JSON); remaining remote checks are skipped. |
| `branch-policy` | Deployment uses a custom policy whose list is exactly one entry: `main` with type `branch`. | - | No policy; the protected-branches policy; an unreadable list; a malformed list or a `total_count` that does not match the returned policies; or any list other than exactly `main` (extra branches, tags, `refs/pull/*/merge`, wildcard, or duplicate `main`). |
| `environment-secrets` | All required `CHANGE_HARNESS_*` secret **names** exist in the environment. | - | One or more names are missing or unreadable; a malformed `secrets` payload; or a missing, non-integer, or mismatched `total_count`. |
| `repository-secrets` | No repository-level secret has a required environment secret name. | - | Repository-level copies with the same names (in any casing) exist; a malformed `secrets` payload; a missing, non-integer, or mismatched `total_count`; or repository secret names cannot be listed so the absence of copies cannot be confirmed. |

Repository-level same-name copies are a blocking failure because they bypass the
environment protection. Secret names are compared case-insensitively because
GitHub names are case-insensitive: a lowercase copy still blocks. A malformed
`secrets` payload or a `total_count` that does not equal the returned list
length is a `FAIL`, never an empty list or `PASS`. Tags and pull-request merge
refs (for example `refs/pull/*/merge`) are not accepted as `main`. The
protected-branches policy is also a failure because it does not prove that only
`main` can deploy; use an explicit custom policy for `main`.

The three root checks are local and run before any API call, so they work without a
token. They enforce [ADR 0007](../adr/0007-root-is-per-deployment.md): a tree either
declares itself a self-hosting deployment instance or is treated as a consumer, and
neither templates nor a consumer's live root may carry this project's App ids, trustee
ids, or fingerprints.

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

- `0`: no `FAIL` check. The current checks emit no `WARN` results, so a clean run
  is `PASS`; future checks may still report `WARN` without failing the run.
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
- that `main` branch protection is enabled; the doctor requires an explicit
  custom `main` policy instead of accepting protected branches;
- rulesets, required checks, hidden tests, verification reports, permits, or
  merge-queue behavior;
- that repository-level secret deletion is complete after the check runs.

Those require the root ceremony, signed policy verification, workflow review,
and the admission/verification test suites.

## Integration note

`scripts/doctor.py` and `scripts/bootstrap.py` are listed in
`GATE_SCRIPT_FILES`, so they are pinned gate scripts. Edits to either change
`gate_scripts_digest`; this change updates that pin in `root/gates.lock` through
the root/integrator path.

## Example: fix a failed check

```text
FAIL branch-policy: deployment branch policy must allow exactly 'main' (type 'branch'); found: release (branch)
FAIL repository-secrets: repository-level secrets with the same required names still exist; remove them: CHANGE_HARNESS_APP_ID
```

Replace the custom policy list with a single `main` entry of type `branch` and
remove tags, wildcard entries, and pull-request merge refs. Delete the
repository-scoped secret copies so only the environment-scoped names remain.
Re-run the same command until it reports `PASS`; same-name repository copies are
now a failure, not a warning.

Doctor also fails if environment admins can bypass protection rules; current `admission` is expected to have `can_admins_bypass=false`.
