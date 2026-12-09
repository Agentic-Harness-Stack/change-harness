# Core CLI + control plane image

`deploy/control-plane/Dockerfile` builds one image that contains the Change
Harness core CLI (`ch`) and the optional `control_plane` service. The core wheel
stays CLI-only; the image installs the separate
`change-harness-control-plane` distribution (with its `server` extra) into the
same virtual environment. Both packages share one product version and one
image manifest.

This is a packaging target only. It does not grant the control plane authority.
The image starts `ch server` on `0.0.0.0:8765` by default; run `ch <command>`
to use the CLI instead.

## Build

Build from the repository root so the local packages resolve without a package
index:

```bash
make control-plane-image
```

The Makefile target uses the explicit `CONTROL_PLANE_IMAGE` tag, which defaults
to `change-harness-control-plane:0.1.0.dev0`. Override it when needed:

```bash
make control-plane-image CONTROL_PLANE_IMAGE=registry.example/change-harness-control-plane:2026-12-09
```

The equivalent direct build is:

```bash
docker build -f deploy/control-plane/Dockerfile \
  -t change-harness-control-plane:0.1.0.dev0 .
```

A service-only build context is not supported: the image needs the root
`pyproject.toml` and `src/change_harness` to satisfy the control-plane
dependency from local source.

## Run the CLI

The image's default command is the control plane. Run a CLI command by
overriding it:

```bash
docker run --rm change-harness-control-plane:0.1.0.dev0 ch --help
docker run --rm change-harness-control-plane:0.1.0.dev0 ch version
```

## Preflight

Validate the environment without binding a socket:

```bash
docker run --rm \
  -e CHANGE_HARNESS_PROVIDERS=github \
  -e CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET \
  -e CHANGE_HARNESS_EXPECTED_REPO=owner/repo \
  change-harness-control-plane:0.1.0.dev0 ch server --check
```

The command prints a JSON summary (`providers`, `check_name`,
`publish_enabled`) and exits 0; invalid configuration exits 2. It does not
import FastAPI or uvicorn, so it also works as a CLI-only check.

## Run the server

The image starts `ch server --host 0.0.0.0` (port `8765`) by default. The
service requires its bindings from the environment and fails closed when they
are missing. A GitHub-only deployment needs only the GitHub secret and expected
repository; `CHANGE_HARNESS_PROVIDERS=github` makes that selection explicit:

```bash
docker run --rm -p 8765:8765 \
  -e CHANGE_HARNESS_PROVIDERS=github \
  -e CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET \
  -e CHANGE_HARNESS_EXPECTED_REPO=owner/repo \
  change-harness-control-plane:0.1.0.dev0
```

Without `CHANGE_HARNESS_PROVIDERS`, GitHub and GitLab are enabled from their
inbound webhook credentials. Gerrit has no inbound secret, so it must be named
explicitly in the provider list.

Pass secret values by reference (environment file, secret manager, or mounted
file) rather than baking them into a derived image. The `HEALTHCHECK` probes
`http://127.0.0.1:8765/healthz`.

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

The Dockerfile is checked statically by
`tests/test_control_plane_packaging.py` (build context, both installs, non-root
user, no key copies, Makefile target, and documentation links). Those tests
need no Docker daemon and do not prove the image builds. This image has not
been built in this checkout.

Remaining work before calling the image supported:

1. Run the build on a host with Docker or BuildKit and record the image digest.
2. Run `ch --version` and `ch --help` inside the image.
3. Start the server with test bindings, confirm `GET /healthz` passes, and
   confirm a missing binding fails closed.
4. Generate and attach an SBOM (for example with BuildKit
   `--sbom=true`) and record it with the image digest.
5. Scan the image for vulnerabilities and confirm it contains no secret or
   private-key material.

Installation context and the local/ECS alternatives are in
[docs/operations/install.md](../../docs/operations/install.md).
