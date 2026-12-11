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
   # --check validates Settings/provider/publishing only. It does not build the
   # Remote UI, open the store, or validate OAuth/tenant; those fail at startup.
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

## Drill checklist

- [ ] Pre-upgrade version and image digest recorded.
- [ ] SQLite and audit backup restored into a scratch directory.
- [ ] New image passes `ch server --check`.
- [ ] Upgrade followed by `/healthz`, login, `/ui`, and logout/restart checks.
- [ ] Rollback to the previous digest verified, or the backup restore verified.
- [ ] Single-instance boundary respected (no second replica).
- [ ] Ledger and gate receipts untouched.
