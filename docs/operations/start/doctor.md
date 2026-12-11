> Doctor is a readiness check, not a security boundary. It does not prove the local agent cannot read keys.

# Environment and R1 Readiness Doctor

Status: active (2026-11-24). Scope: one-command, read-only readiness check for
the privileged `admission` environment and the local R1 verification profile.

`scripts/doctor.py` reads the GitHub environment/deployment-policy/secret
metadata and the verification profile. It issues only HTTP `GET` requests and
never writes to the repository, the environment, or any secret store.

## Two layers: local and remote

Every check belongs to exactly one layer, and the result reports one status per
layer. The split exists because a token must not decide whether a correct local
setup reads as broken.

| Layer | Checks | Needs a token |
|---|---|---|
| `local` | `profile`, `root-instance`, `template-identity`, `live-root-identity`, `repository` | no |
| `remote` | `token`, `remote-unaddressed`, `environment`, `environment-admin-bypass`, `transport`, `branch-policy`, `environment-secrets`, `repository-secrets` | yes |

When the token variable is unset or empty, the remote layer is **not
applicable**: it emits no checks at all and its status is `SKIP`. `SKIP` is not
`PASS` -- it means *not checked* -- and it is not `FAIL` either, because nothing
was found wrong. A skip has no checks to confuse with passed ones, so no reader
can mistake an unrun token check for a verified token.

The remote layer never runs partially on a missing token: without one it returns
before the first request. With a token, it always runs, so a bad token can never
be hidden by a skip.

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

`--repo` is either the GitHub `owner/name` slug or, like `ch onboard`, an
existing **directory** that names the tree to inspect. A directory is that
tree and only that tree -- it is never searched upward into an enclosing
checkout -- and the repository name is then resolved separately (the tree's
`change-harness.yaml`, then its git remotes, then a loud `local/<dirname>`
placeholder warning). `ch doctor --repo <path>` therefore inspects `<path>` and
never the caller's parent checkout. `--environment` defaults to `admission`,
`--profile` defaults to `profiles/change-harness.json` in this checkout, and
`--token-env` defaults to `GITHUB_TOKEN`.

The token must be able to read the environment, its deployment branch policies,
its secret names, and repository-level Actions secret names. Secret **values**
are never requested; the GitHub API returns names and metadata only.

## What it checks

| Check | Layer | PASS | WARN | FAIL |
|---|---|---|---|---|
| `profile` | local | Profile loads and defines the `static` and `tests` phases (a `docs` phase is optional and must not be required), the `verify` and `merge` cadences, and `R0`/`R1` risks. `R1` must require `tests`, and no risk class may name a phase that is not declared. | - | File missing, invalid schema, missing phase/cadence/risk, `R1` does not require `tests`, or a risk class references an unknown phase. |
| `root-instance` | local | `root/self-hosted.json` is valid and points at existing files, or the tree has no marker and is read as a consumer deployment. | - | The marker is unreadable, not a JSON object, has the wrong schema or kind, or references a missing file. |
| `template-identity` | local | Every `root/*.example.*` file is free of factory App ids, trustee ids, and fingerprints. | No template files found. | A template carries `5871655`, `5875157`, `ralf003`, a `c6:6f:23` fingerprint prefix, or an `Agentic-Harness-Stack` name. |
| `live-root-identity` | local | A self-hosting tree keeps its own identity, or a consumer's live root files carry no factory identity. | - | A tree without the self-hosted marker has `trustees.yaml`, `apps.yaml`, or `authority.yaml` carrying factory identity. |
| `repository` | local | `--repo` resolves to a valid `owner/name` slug (an `owner/name` argument verbatim, or a name inferred from a directory tree's config/remote, or its `local/<dirname>` placeholder). | - | Malformed slug (exit `2` is returned before the checks run, with a message naming the value). |
| `token` | remote | The named environment variable is set and non-empty (the value is not printed). Its validity is proven by the remote checks that follow it, not by this check. | - | This check only exists when a token is present, so it cannot fail: an unset variable skips the whole remote layer instead (`remote_status: SKIP`). |
| `remote-unaddressed` | remote | - | - | A token is present but the slug is malformed, so no remote check can be addressed. Reported instead of letting an empty remote layer read as `PASS`. |
| `environment` | remote | The named environment exists. | - | Missing (`404`) or unreadable (for example `401`/`403`). |
| `environment-admin-bypass` | remote | `can_admins_bypass` is `false`. | - | Environment admins can bypass protection rules. |
| `transport` | remote | - | - | A GitHub API request failed (network, timeout, or invalid JSON); remaining remote checks are skipped. |
| `branch-policy` | remote | Deployment uses a custom policy whose list is exactly one entry: `main` with type `branch`. | - | No policy; the protected-branches policy; an unreadable list; a malformed list or a `total_count` that does not match the returned policies; or any list other than exactly `main` (extra branches, tags, `refs/pull/*/merge`, wildcard, or duplicate `main`). |
| `environment-secrets` | remote | All required `CHANGE_HARNESS_*` secret **names** exist in the environment. | - | One or more names are missing or unreadable; a malformed `secrets` payload; or a missing, non-integer, or mismatched `total_count`. |
| `repository-secrets` | remote | No repository-level secret has a required environment secret name. | - | Repository-level copies with the same names (in any casing) exist; a malformed `secrets` payload; a missing, non-integer, or mismatched `total_count`; or repository secret names cannot be listed so the absence of copies cannot be confirmed. |

When a token is absent, no `remote` row in this table can produce a result: the
layer is `SKIP` and lists no checks.

Repository-level same-name copies are a blocking failure because they bypass the
environment protection. Secret names are compared case-insensitively because
GitHub names are case-insensitive: a lowercase copy still blocks. A malformed
`secrets` payload or a `total_count` that does not equal the returned list
length is a `FAIL`, never an empty list or `PASS`. Tags and pull-request merge
refs (for example `refs/pull/*/merge`) are not accepted as `main`. The
protected-branches policy is also a failure because it does not prove that only
`main` can deploy; use an explicit custom policy for `main`.

The three root checks are local and run before any API call, so they work without a
token. They enforce [ADR 0007](../../adr/0007-root-is-per-deployment.md): a tree either
declares itself a self-hosting deployment instance or is treated as a consumer, and
neither templates nor a consumer's live root may carry this project's App ids, trustee
ids, or fingerprints.

`template-identity` warns rather than fails when no `root/*.example.*` templates
exist, because a consumer tree legitimately has none. That warning does not fail
the run: the layer and exit code stay `0`.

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

The list covers the verifier/App secrets in `docs/design/history/production-secrets.md`
and the merger App secrets in `docs/design/permits/merger-identity.md` and
`.github/workflows/verdict.yml`. The doctor compares names only.

## Exit codes and result

Exit codes follow the layers that ran:

- `0`: no `FAIL` check in any layer that ran. A clean local layer with no token
  exits `0` even though `remote_status` is `SKIP`.
- `1`: at least one `FAIL` check.
- `2`: CLI usage error or an unreadable/unnameable `--repo` path; checks do not run.

**Exit `0` does not mean the remote layer passed.** It means nothing that ran
failed. Read `remote_status`: `PASS`/`WARN` verified the environment, `SKIP`
means it was never checked.

Why a token-less run exits `0`: the token is not a property of the tree. A
person checking their own setup before they have a token must be able to read
"my configuration is consistent" without also being told "my project is
broken". The security checks are not loosened by this: with a token, the remote
layer always runs, and any remote `FAIL` -- including the `401` a bad token
produces -- still exits `1`.

The JSON result has this shape (key order is sorted; checks are emitted in a
fixed order):

```json
{
  "checks": [
    {"layer": "local", "name": "profile", "reason": "...", "status": "PASS"}
  ],
  "counts": {"fail": 0, "pass": 5, "warn": 0},
  "environment": "admission",
  "local_ok": true,
  "local_status": "PASS",
  "ok": true,
  "profile": "profiles/change-harness.json",
  "remote_ok": false,
  "remote_status": "SKIP",
  "repository": "owner/repo",
  "schema": "change-harness/doctor/v0.1",
  "status": "PASS"
}
```

Fields:

- `status`: the worst status across all checks (`FAIL` > `WARN` > `PASS`).
- `local_status`, `remote_status`: the status of one layer. A layer with no
  checks -- which happens only when no token is present -- is `SKIP`.
- `local_ok`: the local layer has no `FAIL`.
- `remote_ok`: the remote layer ran and has no `FAIL`. `false` for `SKIP`,
  because a layer that did not run is not verified.
- `ok`: no check failed. Equal to `local_ok` when the remote layer is skipped.
- `counts`: check counts. Skipped checks are not counted as `pass`.

The human output adds one line after `RESULT`: `LAYERS: local=<status>
remote=<status>`, plus a note when the remote layer was skipped.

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
LAYERS: local=PASS remote=FAIL
```

Replace the custom policy list with a single `main` entry of type `branch` and
remove tags, wildcard entries, and pull-request merge refs. Delete the
repository-scoped secret copies so only the environment-scoped names remain.
Re-run the same command until it reports `PASS`; same-name repository copies are
now a failure, not a warning.

Doctor also fails if environment admins can bypass protection rules; current `admission` is expected to have `can_admins_bypass=false`.

A token-less run against a consumer tree looks like this: local checks all pass,
the empty root/template identity check is PASS, and the remote layer is skipped. Exit code `0`; set
a read-only token to check the environment.

```text
PASS profile: profile loads and defines static/tests phases, verify/merge cadences, and R0/R1 risks
PASS root-instance: no self-hosted marker; treating this tree as a consumer deployment
PASS template-identity: root/ carries nothing to inherit: no templates and no root files
PASS live-root-identity: no live root artifacts to check
PASS repository: repository is owner/repo
RESULT: PASS (pass=5 warn=0 fail=0)
LAYERS: local=PASS remote=SKIP
NOTE: remote checks were not run (no token); they did not pass. Set a read-only token and re-run to check the environment.
```
