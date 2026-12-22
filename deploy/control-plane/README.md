# Unified Change Harness image (CLI, public bundle, control plane)

`deploy/control-plane/Dockerfile` builds the single published Change Harness
image. It contains the Change Harness core CLI (`ch`), the public consumer
tool bundle at `/change-harness`, the deployment role services
(`change-harness-signer`, `change-harness-publisher`, `change-harness-merger`),
and the optional `control_plane` service. The core wheel stays CLI-only; the
image installs the separate `change-harness-control-plane` distribution (with
its `server` extra) and the role distributions into the same virtual
environment. All distributions share one product version and one image
manifest.

The published package is
`ghcr.io/agentic-harness-stack/change-harness`, pinned by immutable digest.
Consumer workflows copy `/change-harness/.` from the image; remote deployments
use the default control-plane entrypoint. The image also bundles `README.md`,
`DEPLOY.md`, and `deploy/*/README.md` read-only under `/opt/change-harness`.

This is a packaging target only. It does not grant the control plane authority.
The image starts the standalone `change-harness-control-plane` entrypoint on
`0.0.0.0:8765` by default; run `ch <command>` to use the CLI instead.

## Build

Build from the repository root so the local packages resolve without a package
index:

```bash
make control-plane-image
```

The Makefile target uses the explicit `CONTROL_PLANE_IMAGE` tag, which defaults
to `change-harness:0.1.0.dev0`. Override it when needed:

```bash
make control-plane-image CONTROL_PLANE_IMAGE=registry.example/change-harness:2026-12-09
```

The equivalent direct build is:

```bash
docker build -f deploy/control-plane/Dockerfile \
  -t change-harness:0.1.0.dev0 .
```

A service-only build context is not supported: the image needs the root
`pyproject.toml` and `src/change_harness` to satisfy the control-plane
dependency from local source.

## Run the CLI

The image's default command is the standalone control-plane entrypoint. Run a
CLI command by overriding it:

```bash
docker run --rm change-harness:0.1.0.dev0 ch --help
docker run --rm change-harness:0.1.0.dev0 ch version
```

## Preflight

Validate the environment without binding a socket:

```bash
docker run --rm \
  -e CHANGE_HARNESS_PROVIDERS=github \
  -e CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET \
  -e CHANGE_HARNESS_EXPECTED_REPO=owner/repo \
  change-harness:0.1.0.dev0 ch server --check
```

The command prints a JSON summary (`providers`, `check_name`,
`publish_enabled`) and exits 0; invalid configuration exits 2. It does not
import FastAPI or uvicorn, so it also works as a CLI-only check.

## Run the server

The image starts `change-harness-control-plane` (host `0.0.0.0`, port `8765`)
by default. The service requires its bindings from the environment and fails
closed when they are missing. A GitHub-only deployment needs only the GitHub secret and expected
repository; `CHANGE_HARNESS_PROVIDERS=github` makes that selection explicit:

```bash
docker run --rm -p 8765:8765 \
  -e CHANGE_HARNESS_PROVIDERS=github \
  -e CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET \
  -e CHANGE_HARNESS_EXPECTED_REPO=owner/repo \
  change-harness:0.1.0.dev0
```

Without `CHANGE_HARNESS_PROVIDERS`, GitHub and GitLab are enabled from their
inbound webhook credentials. Gerrit has no inbound secret, so it must be named
explicitly in the provider list.

Pass secret values by reference (environment file, secret manager, or mounted
file) rather than baking them into a derived image. The `HEALTHCHECK` probes
`http://127.0.0.1:8765/healthz`; `/readyz` additionally probes an attached
store, `/version` reports the service and API version, and `/metrics` exposes
per-process request/5xx/readiness counters. The API surface is documented in
[`services/control-plane/api/openapi.yaml`](../../services/control-plane/api/openapi.yaml).

GitHub publication requires `CHANGE_HARNESS_SIGNER_URL` and
`CHANGE_HARNESS_SIGNER_TOKEN`; the App private key stays in the separate
signer process and is never mounted into this image. See
[deploy/signer](../signer/README.md) for the image, compose profile, and
systemd unit, or [services/signer/README.md](../../services/signer/README.md)
for the package contract.

## Compose, TLS, and the Remote UI

[`compose.yaml`](compose.yaml) runs the image read-only, non-root, and bound to
`127.0.0.1:8765`; terminate TLS at a reverse proxy and forward to that port.
Copy [`control-plane.env.example`](control-plane.env.example) to
`.env.control-plane` and fill it. The example includes the webhook binding,
GitHub OAuth App, tenant, store, and audit-log variables.

The Remote UI is single-tenant and experimental. Its cookies use the `__Host-`
prefix, so HTTPS is required. Follow
[control-plane-remote-ui.md](../../docs/operations/control-plane-remote-ui.md)
for the OAuth App, store ownership, verification, and single-instance
boundary. Backup, upgrade, and rollback are in
[control-plane-upgrade.md](../../docs/operations/control-plane-upgrade.md).

## Upgrade and rollback drill

[`drill/control_plane_upgrade_drill.py`](drill/control_plane_upgrade_drill.py)
is a bounded local drill for the procedure in the
[upgrade runbook](../../docs/operations/control-plane-upgrade.md). It creates a
scratch SQLite v1 store, takes a live backup through the SQLite backup API,
migrates it to v2, starts the image, probes health and the unauthenticated
Remote UI surface without OAuth, fails closed on a newer schema, and restores
the backup.

```bash
python3 deploy/control-plane/drill/control_plane_upgrade_drill.py \
  --runtime image --image change-harness:local
```

The drill uses an image that already exists in the local Docker daemon; it
never pulls, builds, tags, pushes, or publishes one. It runs a scratch container
with the same image tag and boundary the compose file declares (read-only root,
UID 10001, dropped capabilities, `no-new-privileges`, bind-mounted data/audit),
without starting the compose project or publishing a host port. It never opens
a production store and uses only fake OAuth values. Without Docker, use
`--runtime local` (with the `server` extra) for the reduced no-container run. If
Docker or the image is unavailable it exits 2 with a skip report rather than
reporting a pass. The runbook lists exact preconditions and known limitations,
including the fake v1 runtime and the unexercised real OAuth login.

## Helm chart

[`helm/change-harness`](helm/change-harness/Chart.yaml) is the one chart for
the control plane. It runs the same image as a non-root, read-only pod, probes
`/healthz` and `/readyz`, and expects webhook/OAuth/signer secrets in an
existing Secret. It does not deploy the signer, publisher, or merger, and it
has no merge or App-key signing capability.

Pin a release by digest so the Deployment and the migration Job run exactly one
image manifest. `image.tag` and `image.digest` are mutually exclusive; without
either the chart uses `appVersion`. Set `persistence.enabled=true` to create a
claim (or pass `persistence.existingClaim`) and share it between the pod and
the pre-upgrade Job.

```bash
helm lint deploy/control-plane/helm/change-harness
helm template change-harness deploy/control-plane/helm/change-harness \
  --set image.digest=sha256:<64 hex characters> \
  --set persistence.enabled=true \
  --set existingSecret.name=change-harness-control-plane
```

An upgrade runs `templates/migration-job.yaml` as a `pre-upgrade` hook before
the new Deployment rolls out. The Job uses the same image, service account,
security context, secret reference, and store volume, and calls the
`change-harness-control-plane-migrate` entrypoint. When
`persistence.existingClaim` is set, the hook also runs on install so an adopted
store is migrated; a first install without an existing claim has no store to
migrate, so the service initializes the empty store itself.

`helm lint` and `helm template` are exercised by the repository tests when Helm
is available; the static tests always validate the chart values, digest
handling, secret exclusion, migration Job, and one-chart layout. CI installs a
pinned Helm before the service tests. A tagged release packages the chart with
the image digest in a release values file and attaches both to the GitHub
release.

## systemd (no container)

[`../systemd/change-harness-control-plane.service`](../systemd/change-harness-control-plane.service)
runs the same `ch server` under a dedicated user with a read-only system,
private tmp/home/devices, no capabilities, and `StateDirectory`/
`LogsDirectory` for the SQLite store and audit log.

```bash
sudo useradd --system --home /opt/change-harness --shell /usr/sbin/nologin change-harness
sudo install -d -m 0750 /etc/change-harness
sudo cp deploy/control-plane/control-plane.env.example /etc/change-harness/control-plane.env
sudo chmod 0600 /etc/change-harness/control-plane.env
sudo cp deploy/systemd/change-harness-control-plane.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now change-harness-control-plane
curl -fsS http://127.0.0.1:8765/healthz
```

Install the core and service distributions into `/opt/change-harness/venv`,
keep the environment file root-only, and match `CHANGE_HARNESS_STORE` to
`/var/lib/change-harness/control-plane.sqlite3`. Put TLS at a reverse proxy in
front of the loopback bind.

## Image guarantees

- Non-root: the runtime user is `controlplane`, UID 10001.
- No secrets or private keys: nothing is copied from a key directory; all
  credentials are runtime inputs. See the control-plane
  [security model](../../services/control-plane/README.md#security-model).
- Read-only docs: `/opt/change-harness/docs` is root-owned and mode-restricted
  so the runtime user cannot rewrite the bundled installation guide.
- One image: `ch` and `control_plane` share `/opt/venv`; there is no separate
  control-plane image.

## Verification status

`tests/test_control_plane_packaging.py` stays in the root tree and checks the
Dockerfile statically (build context, both installs, non-root user, no key
copies, Makefile target, and documentation links).
`services/control-plane/tests/test_control_plane_helm.py` validates the chart
values, digest pinning, no-secret boundary, migration Job, one-chart layout,
and the migration entrypoint; it also runs `helm lint` and `helm template` when
Helm is installed. `.github/workflows/container-smoke.yml` builds the image on
every PR and main push, runs the CLI and `control_plane` import inside it,
rejects App/root/reviewer private-key material in the image, confirms a missing
binding fails closed, and probes `GET /healthz`.

`.github/workflows/release.yml` pushes the tagged image to GHCR, records the
manifest digest, packages the Helm chart with that digest in a release values
file, generates a Syft CycloneDX SBOM, fails on high/critical OSV findings,
signs the digest keylessly with cosign, verifies the signature, and attaches
the chart, digest/SBOM/OSV/signature bundle to the GitHub release.

Remaining work before calling the image supported:

1. Run the first tagged release and record the actual digest and evidence
   links in the release notes.
2. Record the image secret-scan report (`image.gitleaks.json`) with the digest
   and SBOM; OSV covers package CVEs, not embedded secrets.
3. Verify the evidence from a clean host with the documented `cosign verify`
   identity and issuer.

Manual `release.yml` dispatch is a dry run: it builds the wheels and native
artifacts but skips the image/registry, Helm packaging, signing, GitHub Release,
and PyPI jobs. Use it to exercise the build path; the image and chart evidence
still require a tagged release or a local dry run.

Installation context and the local/ECS alternatives are in
[docs/operations/start/install.md](../../docs/operations/start/install.md).
