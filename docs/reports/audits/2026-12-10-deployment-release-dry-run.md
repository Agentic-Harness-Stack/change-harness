# Deployment/release dry run — 2026-12-10

Status: **pass, with two offline-bundle defects found and fixed locally**.
No tag was created and nothing was published.

Base: `origin/main` at `e9fd998` (clean worktree; the shared main checkout was
dirty with unrelated root/CLI work, so this ran in a detached worktree).

## Built and installed

Built all five distributions with `python -m build`:

- `change-harness`
- `change-harness-control-plane`
- `change-harness-signer`
- `change-harness-publisher`
- `change-harness-merger`

A clean Python 3.12 venv installed every wheel (control-plane with `[server]`)
and passed:

- `ch version` → `0.1.0.dev0`
- `import control_plane, signer, publisher, merger`
- `ch server --check` → `ok: true`, `providers: ["github"]`
- `change-harness-publisher --check` → `ok: true`
- `change-harness-merger --check` → `ok: true`
- `change-harness-signer --check` with a generated RSA key and a 16+ char
  service token → `ok: true` (`app_id: 123`, `127.0.0.1:8770`)

## Helm

Pinned Helm 3.16.4:

- `helm lint` → 1 chart, 0 failed (only the icon recommendation)
- `helm template` with `image.digest` + `persistence.enabled` + an existing
  secret rendered the digest-pinned Deployment and migration Job
- `helm package --app-version 0.1.0.dev0` produced
  `change-harness-control-plane-0.1.0.tgz`, a release values file, and
  `SHA256SUMS`

This branch also adds the missing single-writer guards: `replicaCount` must be
1, the Deployment uses `strategy: Recreate` for the RWO SQLite claim, and
enabling the Remote UI without a PVC/existing claim fails rendering. Helm tests
cover all three.

## Offline bundle defects and fixes

The first `deploy/offline/build-bundle.sh` run failed:

1. It copied `adapters/`, which no longer exists after the host-template
   rename. Fixed to copy `templates/`, `integrations/`, and `examples/` when
   present.
2. It only built the core and control-plane wheels, while release publishes
   five packages. Fixed to build signer/publisher/merger too.

After the fixes:

- `MANIFEST.sha256` verified.
- A clean venv installed all five wheels with `--no-index --find-links
  wheelhouse`.
- `ch version`, `ch server --check`, publisher and merger `--check` passed.

## Native Linux

`tools/build_native.py freeze` could not run on this host: the local Python
3.12 was built without a shared library, which PyInstaller requires. This is an
environment limitation, not a code failure; the latest `native-build` CI run
is the current native evidence.

## Not exercised

- Any `release.yml` job (no tag).
- GHCR push, SBOM/OSV, cosign sign/verify.
- PyPI trusted publishing and `uvx`.
- Windows portable ZIP and Linux deb/rpm clean install smokes.
- Helm in a real cluster, upgrade/rollback, PVC/backup.
- Remote UI OAuth/TLS and the signer deployment topology.

## Follow-ups

1. Merge the offline bundle fix and this report when the shared main checkout
   is clean.
2. Add a `workflow_dispatch` dry-run mode to `release.yml` so the release jobs
   can be exercised without a tag.
3. Merge the Helm single-instance/RWO guards already on this branch.
4. Add signer deployment assets or declare self-hosted publication
   experimental.
5. Run the first tagged pre-release once the release blockers are fixed.
