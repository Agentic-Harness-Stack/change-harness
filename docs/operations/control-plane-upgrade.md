# Control-plane backup, upgrade, and rollback

Status: runbook for the optional single-tenant control plane. The service store
is a read model; the git-anchored ledger and gate receipts remain the
authority. Never rewrite either to recover a service.

## Compatibility

- Core `change-harness` and `change-harness-control-plane` share one version
  and are released together. Do not mix versions.
- The SQLite store records a schema version. Newer runtime → older store is
  migrated in place only for the migrations implemented in that runtime
  (currently v1 → v2). Older runtime → newer store fails closed; restore the
  backup taken before the upgrade.
- Run one instance per tenant. SQLite is single-writer; there is no HA or
  shared revocation store.

## Before upgrading

Record what is running and make a recoverable copy:

```bash
cd deploy/control-plane
docker compose ps
docker image inspect change-harness-control-plane:local \
  --format '{{index .RepoDigests 0}}' || true

install -d -m 0700 backup
python3 - <<'PY'
import datetime
import pathlib
import sqlite3

src = pathlib.Path("data/control-plane.sqlite3")
stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
dst = pathlib.Path("backup") / f"control-plane-{stamp}.sqlite3"
with sqlite3.connect(src) as source, sqlite3.connect(dst) as target:
    source.backup(target)
print(dst)
PY
cp -a audit backup/audit-$(date -u +%Y%m%dT%H%M%SZ)
```

The SQLite backup API is safe while the service is running. Stop the service
first if you also need a byte-for-byte audit copy.

## Upgrade

1. Build or pull the new image by digest.
2. Validate the new configuration before replacing the running container:

   ```bash
   docker compose run --rm --no-deps control-plane ch server --check
   # --check validates Settings/provider/publishing and, when the Remote UI is
   # enabled, OAuth/tenant plus the store path. It does not build the UI, open
   # or create the store, or contact GitHub.
   ```

3. Stop the service and take the backup above.
4. Start the new image:

   ```bash
   docker compose up -d
   curl -fsS http://127.0.0.1:8765/healthz
   ```

5. Verify login, `/ui`, tenant/repository isolation, and a logout/restart
   revocation check. Check the audit log if configured.
6. Keep the previous image digest and the backup until the next successful
   upgrade.

## Rollback

1. Stop the service.
2. Switch back to the previous image digest.
3. If the failed version migrated the store, restore the pre-upgrade SQLite
   backup. A newer schema is not readable by an older runtime.
4. Start the service; verify `/healthz`, login, `/ui`, and audit writes.
5. Do not "repair" the ledger or gate receipts. The store is a read model.

## Automated local drill

[`deploy/control-plane/drill/control_plane_upgrade_drill.py`](../../deploy/control-plane/drill/control_plane_upgrade_drill.py)
rehearses the backup, v1 → v2 migration, health/UI checks, fail-closed schema
behavior, and restore path in a disposable scratch directory. It is bounded
automation for a workstation or CI, not a substitute for the clean-host release
drill.

```bash
python3 deploy/control-plane/drill/control_plane_upgrade_drill.py \
  --runtime image --image change-harness-control-plane:local
```

The report is JSON on stdout. Exit status 0 means every check passed.
Exit status 1 means a check failed. Exit status 2 means the drill was skipped
because a documented precondition was unavailable (this is not a pass). The
script never pulls, builds, tags, pushes, or publishes an image, and never uses
a real store or real OAuth/App credentials.

### Preconditions

Image mode:

- Docker CLI and a reachable daemon.
- The image tag already exists locally. The default is
  `change-harness-control-plane:local` (or `$CONTROL_PLANE_IMAGE`); build it
  with `make control-plane-image` or pass `--image`.
- A writable temporary directory. The compose plugin, registry access, TLS,
  and a reverse proxy are not required. The drill does not start the compose
  project; it runs a scratch container with the compose image tag and the same
  read-only, non-root, capability-dropped boundary.

Local mode (`--runtime local`) instead needs:

- Python 3.12 with the core package and
  `change-harness-control-plane[server]` importable (FastAPI and uvicorn), or a
  checkout with those packages installed in the selected interpreter.
- No Docker daemon.

### What the drill verifies

- It validates the service configuration with `ch server --check`, initializes
  an empty scratch store through the migration entrypoint (the install path),
  and creates a separate schema-v1 store with fixture rows. It refuses any path
  outside its scratch directory.
- It starts the fake v1 runtime on the schema-v1 store.
- It takes a live backup through the SQLite backup API, migrates the scratch
  store with `change-harness-control-plane-migrate` (v1 → v2), verifies the
  schema and fixture rows, and starts the selected image.
- It probes `/healthz`, `/readyz`, `/version`, `/metrics`, `/ui/login`,
  unauthenticated `/ui/` and `/ui/config`, `/ui/login/start`, `/ui/callback`
  rejection, and the stylesheet.
- It proves the fake v1 runtime fails closed on the migrated store and that
  the migration rejects a store marked with a newer schema.
- It restores the pre-upgrade backup and proves the v1 runtime becomes healthy
  again.

### Known limitations

- The previous runtime is a fake schema-v1 gate built from the same image by
  overriding its command. This does not execute the actual previous release
  binary or prove an older image digest is still available.
- OAuth login is not completed. The drill checks the login page, the authorize
  redirect, and fail-closed callback handling only; it makes no external
  request and uses fake OAuth values.
- TLS, browser-enforced `__Host-` cookies, real login/logout, cross-restart
  session revocation, tenant isolation with real identities, and audit-log
  login events are not exercised.
- Image digest provenance, registry pulls, signing, Helm, compose
  orchestration, and clean-host behavior are out of scope. Use release evidence
  and a clean-host run for those claims.
- Rollback proves SQLite backup restore plus the v1 gate. It does not prove a
  real older service binary reads every v1 feature.

Run with `--keep` to retain the scratch directory, `--report PATH` to write the
JSON report, or `--verbose` for phase progress on stderr.

## Drill checklist

- [ ] Pre-upgrade version and image digest recorded.
- [ ] Automated drill run passes, or its skip/failure reason is recorded.
- [ ] SQLite and audit backup restored into a scratch directory.
- [ ] New image passes `ch server --check`.
- [ ] Upgrade followed by `/healthz`, login, `/ui`, and logout/restart checks.
- [ ] Rollback to the previous digest verified, or the backup restore verified.
- [ ] Single-instance boundary respected (no second replica).
- [ ] Ledger and gate receipts untouched.
