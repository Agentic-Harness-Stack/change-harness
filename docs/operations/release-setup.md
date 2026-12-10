# Release setup and first-tag runbook

Status: owner-side operational runbook (2026-12-10). The release workflow is
implemented; the remaining blockers are external PyPI/GitHub settings.

The target service artifacts are included in `v0.1.0.dev0` as **experimental**.
This runbook does not promote ADR 0041-0044 to live and does not create
production claims.

## Current blockers

- No `pypi` GitHub environment (only `admission` exists).
- No repository variable `PYPI_PUBLISH=true`.
- No pending PyPI trusted publishers for the five projects.
- No `v*` tag ruleset that prevents updates/deletions.
- The failed `v0.1.0-preview.6` tag exists on `bf80301` and must not be moved or
  reused; see
  [the incident report](../reports/audits/2026-12-10-v0.1.0-preview.6-tag-incident.md).

## PyPI trusted publishers

The five names returned 404 from PyPI JSON on 2026-12-10, so they are available.
For each name, create a **pending trusted publisher** (the first successful
upload creates the project):

| Project | Owner | Repository | Workflow | Environment |
|---|---|---|---|---|
| `change-harness` | `Agentic-Harness-Stack` | `change-harness` | `release.yml` | `pypi` |
| `change-harness-control-plane` | `Agentic-Harness-Stack` | `change-harness` | `release.yml` | `pypi` |
| `change-harness-signer` | `Agentic-Harness-Stack` | `change-harness` | `release.yml` | `pypi` |
| `change-harness-publisher` | `Agentic-Harness-Stack` | `change-harness` | `release.yml` | `pypi` |
| `change-harness-merger` | `Agentic-Harness-Stack` | `change-harness` | `release.yml` | `pypi` |

Requirements:

- Enable 2FA on the PyPI owner account.
- Do not create an API token; the workflow uses OIDC trusted publishing.
- Keep the `pypi` environment name exactly `pypi`.

## GitHub environment and variable

- Create the `pypi` environment.
- Restrict deployment branches and tags to tag pattern `v*`.
- Required reviewers: **none** (owner decision on 2026-12-10). The tag ruleset,
  evidence dependencies, and environment tag restriction remain the controls.
- Add repository variable `PYPI_PUBLISH=true`.

## Tag ruleset

Create a tag ruleset for `v*` that:

- blocks tag update and deletion for non-owners;
- does not allow force-push or tag moves;
- keeps `v0.1.0-preview.6` untouched.

## Preflight

Run on a clean checkout of the frozen green `main` SHA:

```bash
version=$(python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")
printf 'package version: %s\n' "$version"
git status --short
git rev-parse HEAD
python3 tools/live_pins.py --json

# Tag/version equality (must pass before creating a tag)
test "v${version}" = "v0.1.0.dev0"

# The version must not already exist remotely.
git ls-remote --tags origin "refs/tags/v${version}"

# Names must remain unregistered before the first upload.
for name in change-harness change-harness-control-plane change-harness-signer \
  change-harness-publisher change-harness-merger; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "https://pypi.org/pypi/${name}/json")
  printf '%s %s\n' "$code" "$name"
done
```

Then run the manual release dry run:

```bash
gh workflow run release.yml --ref main
gh run list --workflow release.yml --limit 3
```

Expected: `build`, `native-windows`, and `native-linux` pass; `image`,
`native-evidence`, `publish-release`, `publish-pypi`, and `verify-pypi` are
skipped.

## Tag and release

Only after the preflight and dry run are green:

```bash
git tag -a v0.1.0.dev0 -m "Change Harness v0.1.0.dev0 experimental release"
git push origin v0.1.0.dev0
```

Do not move the tag. Monitor:

```bash
gh run list --workflow release.yml --limit 3
gh run watch <run-id> --interval 20
```

Expected job order:

1. `build`, `image`, `native-windows`, `native-linux`
2. `native-evidence`
3. `publish-release`
4. `publish-pypi`
5. `verify-pypi`

## Failure handling

- Failure before any PyPI upload: fix and use `v0.1.0.dev1`.
- Partial PyPI upload or consumed version: never retag; use a new dev version.
- Image/native evidence failure: no GitHub Release and no PyPI.
- Gitleaks high/critical finding: fail closed.
- Tag moved/deleted/force-updated: release incident; stop and record it.
- The failed `v0.1.0-preview.6` tag is not a release; do not reuse or move it.

## Post-release evidence

Follow the evidence checklist in
[release channels](release-channels.md) and record the result in
`docs/reports/audits/`. The minimum is: three checksum files, cosign image/native
verification, SBOM/OSV/gitleaks reports, PyPI JSON/attestations, all-five-package
clean install, `uvx`, image `/healthz`/`/readyz`, and Helm rendering with the
release values file.
