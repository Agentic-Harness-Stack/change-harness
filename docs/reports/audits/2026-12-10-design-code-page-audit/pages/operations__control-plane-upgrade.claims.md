# Page audit: docs/operations/control-plane-upgrade.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current
Audit state: claims-extracted
Doc reader: kilo (batch3-doc-3)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: runbook for the optional single-tenant control plane. The service store is a read model; the git-anchored ledger and gate receipts remain the authority." L3-5 | authority/status | current | candidate: `services/`, `deploy/control-plane/`, `src/change_harness/ledger.py` | pending | - |
| C2 | "Never rewrite either to recover a service." L5 | policy/authority | current | candidate: `services/`, ledger/receipt code | pending | - |
| C3 | "Core `change-harness` and `change-harness-control-plane` share one version and are released together. Do not mix versions." L9-10 | version/compat | current | candidate: `pyproject.toml`, `deploy/control-plane/Dockerfile`, release tooling | pending | - |
| C4 | "The SQLite store records a schema version. Newer runtime → older store is migrated in place only for the migrations implemented in that runtime (currently v1 → v2)." L11-13 | schema/behavior | current | candidate: control-plane service store migrations | pending | - |
| C5 | "Older runtime → newer store fails closed; restore the backup taken before the upgrade." L13-14 | behavior | current | candidate: control-plane service store schema check | pending | - |
| C6 | "Run one instance per tenant. SQLite is single-writer; there is no HA or shared revocation store." L15-16 | count/permissions/status | current | candidate: `deploy/control-plane/compose.yaml`, control-plane service | pending | - |
| C7 | "cd deploy/control-plane" L23 | command/path | current | candidate: `deploy/control-plane/` | pending | - |
| C8 | "docker compose ps" L24 | command | current | candidate: `deploy/control-plane/compose.yaml` | pending | - |
| C9 | "docker image inspect change-harness-control-plane:local --format '{{index .RepoDigests 0}}' \|\| true" L25-26 | command/schema | current | candidate: `deploy/control-plane/Dockerfile`, compose image naming | pending | - |
| C10 | "install -d -m 0700 backup" L28 | command/permissions | current | candidate: runbook only | pending | - |
| C11 | "src = pathlib.Path(\"data/control-plane.sqlite3\")" / "backup/control-plane-{stamp}.sqlite3" L34-36 | path/schema | current | candidate: `deploy/control-plane/compose.yaml` volume path | pending | - |
| C12 | "cp -a audit backup/audit-$(date -u +%Y%m%dT%H%M%SZ)" L41 | command/path | current | candidate: `deploy/control-plane/` audit directory | pending | - |
| C13 | "The SQLite backup API is safe while the service is running. Stop the service first if you also need a byte-for-byte audit copy." L44-45 | timing/behavior | current | candidate: runbook procedure | pending | - |
| C14 | "docker compose run --rm --no-deps control-plane ch server --check" L53 | command | current | candidate: control-plane CLI config validation | pending | - |
| C15 | Upgrade order: build/pull by digest, validate config, stop service and back up, start new image L49-62 | timing/order | current | candidate: runbook procedure | pending | - |
| C16 | "curl -fsS http://127.0.0.1:8765/healthz" L61 | command/port | current | candidate: control-plane health endpoint | pending | - |
| C17 | "Verify login, `/ui`, tenant/repository isolation, and a logout/restart revocation check. Check the audit log if configured." L64-65 | behavior/permissions | current | candidate: control-plane UI/auth/audit | pending | - |
| C18 | "If the failed version migrated the store, restore the pre-upgrade SQLite backup. A newer schema is not readable by an older runtime." L73-74 | behavior/timing | current | candidate: control-plane store schema handling | pending | - |
| C19 | "Keep the previous image digest and the backup until the next successful upgrade." L66-67 | behavior/timing | current | candidate: runbook procedure | pending | - |
| C20 | "Single-instance boundary respected (no second replica)." L85 / "Ledger and gate receipts untouched." L86 | permissions/authority | current | candidate: `deploy/control-plane/`, ledger/gate code | pending | - |

## Scope notes

- Whole page is a current operational runbook for the optional single-tenant control plane; no target/future section.
- C3-C6 are the compatibility and concurrency contract; C7-C16 are exact backup/upgrade commands and paths; C17-C20 are verification/rollback gates.
- No code verification performed; evidence column lists candidate surfaces only.
