# Install Change Harness

Status: native packages plus developer install (2026-12-09). Scope: install
the `ch` command from a native artifact for end users, or from Python for
developers and CI.

## Native install (no Python, pip, or Docker)

The native artifacts are the end-user install path. They bundle their own
Python runtime, so the host does not need Python, pip, or Docker. The native
build and package layout are documented in
[deploy/native/README.md](../../../deploy/native/README.md).

### Windows portable x64

1. Download `change-harness-<ver>-windows-x64.zip` and its `.sha256` file from
   the GitHub release.
2. Verify the checksum (`Get-FileHash -Algorithm SHA256 <zip>`), then expand
   the ZIP. No administrator rights are required.
3. Run `ch.exe` from the expanded folder:

```powershell
.\change-harness-<ver>-windows-x64\ch.exe --version
.\change-harness-<ver>-windows-x64\ch.exe server --check
.\change-harness-<ver>-windows-x64\ch.exe server
```

State and configuration live under `%LOCALAPPDATA%\change-harness`; nothing is
written beside `ch.exe`. `CHANGE_HARNESS_STATE`, `CHANGE_HARNESS_CONFIG`, and
`CHANGE_HARNESS_STORE` override the defaults.

### Linux deb/rpm x86_64

Install the package for the distribution family:

```bash
# Debian / Ubuntu
sudo dpkg -i change-harness_<ver>_amd64.deb
# Fedora / RHEL family
sudo rpm -i change-harness-<ver>-1.x86_64.rpm
```

The package places the runtime under `/usr/lib/change-harness`, a symlink at
`/usr/bin/ch`, an optional environment file under
`/etc/change-harness/control-plane.env`, state under `/var/lib/change-harness`,
and the hardened unit at `/lib/systemd/system/change-harness.service`:

```bash
ch --version
ch server --check
sudo systemctl enable --now change-harness
curl -fsS http://127.0.0.1:8765/healthz
```

The server binds loopback by default. Put TLS and authentication in front of it
for any non-loopback deployment. Upgrades keep `/var/lib/change-harness`;
uninstalling the package leaves that state in place.

## Developer install (Python 3.12+)

The Python distribution is for development, CI, and the internal build. Change
Harness requires **Python 3.12 or newer**; `pip` refuses the package on 3.11 and
older. Do not use the Python install as the end-user delivery path.

The test suite is standard-library `unittest`, but it is not dependency-free:
`tests/integration/gate/test_gh_aw_attest.py` imports PyNaCl behind `skipUnless(HAVE_NACL)`, so
26 cases silently turn into skips unless the `test` extra is installed. A
skipped suite is not a passing suite - the gate reads it as unevaluable, and CI
fails on it. Install the extra before running the suite:

```bash
python -m pip install -e ".[test]"
```

Measured on a clean venv from `origin/main` (2026-11-28): `pip install -e .`
alone leaves `import nacl` failing and the suite at `OK (skipped=26)`;
`pip install -e ".[test]"` makes `import nacl` succeed. The runtime package
still declares no dependencies - the signer stays optional.

## Local developer install

From the repository root:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
ch --help
ch version
```

On Windows PowerShell the activation command is:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
ch --help
ch version
```

`pip install -e ".[test]"` installs the editable package, the `ch` console script
declared in `pyproject.toml`. The script runs `change_harness.cli:main`; it is
the same entry point as `python -m change_harness.cli`.

The optional `bootstrap` extra is needed only for a live secret upload, which is
operator-only (see [Privileged bootstrap](#privileged-bootstrap-is-not-ch-bootstrap)):

```bash
python -m pip install -e ".[bootstrap]"
```

The `test` extra pins PyNaCl, PyYAML, ruff, and mypy: without them
`pip install -e ".[test]"` is not a zero-skip run, because
`tests/integration/gate/test_gh_aw_attest.py` skips without PyNaCl and the lint/type guards in
`tests/contract/tooling/test_tooling_baseline.py` skip when `ruff` or `mypy` is missing.
The `dev` extra is intentionally empty; install additional developer tooling
separately if you want it.

## ECS developer install

A Python 3.12 interpreter must exist in the task image. Many Linux images still
ship Python 3.10 or 3.11 as `python3`, which is below the package minimum.
Install 3.12 explicitly, create a dedicated virtual environment, and install
from the pinned checkout:

```bash
# Ubuntu 22.04 example; use the package source approved for your image.
sudo apt-get update
sudo apt-get install -y python3.12 python3.12-venv
python3.12 -m venv /opt/change-harness/venv
/opt/change-harness/venv/bin/python -m pip install --upgrade pip
/opt/change-harness/venv/bin/python -m pip install -e /opt/change-harness
/opt/change-harness/venv/bin/ch --help
/opt/change-harness/venv/bin/ch version
```

Use the absolute `ch` path in a runner job when the virtual environment is not
activated. If the image already has Python 3.12 and `venv`, skip the OS package
step. Do not install into the system interpreter; use the virtual environment.

The ECS runner remains untrusted, ephemeral compute. Do not put
`CHANGE_HARNESS_*` values, GitHub App keys, signing keys, or any secret in the
image, the job environment, or the virtual environment. See the
[ECS runner runbook](../gate/ecs-runner.md) for the trust boundary and labels.

An installed distribution also gets a read-only copy of the reference material
under `<install-prefix>/share/change-harness/`. The prefix is the one pip wrote
for this module: `~/.local` for `pip install --user`, the venv root for a venv
install, `/usr` or `/usr/local` for a system install. `ch` derives it from the
module's own location, so a `--user` install finds its data even when the
interpreter reports a different default scheme:

```text
share/change-harness/policies/   reference policies
share/change-harness/profiles/   verification profiles
share/change-harness/spec/       schemas and conformance fixtures
```

The repository checkout remains the source of truth. Use the installed copy for
an installed CLI or a runner without a checkout; do not edit it. The package
itself also ships `change_harness/py.typed` for type checkers.

Verify the package data from Python:

```bash
python -c "import importlib.resources as r; print(r.files('change_harness').joinpath('py.typed').is_file())"
python -m pip show -f change-harness
```

The first command prints `True`; the second lists the installed files, including
the `share/change-harness` data.

## Try the local demo

After installing, create a secret-free local demo of the v0.2 onboarding path:

```bash
ch demo
```

It writes a reviewable R2 policy overlay, a three-seat reviewer plan, and a
README into a new temporary directory. It creates no root/reviewer keys, App
IDs, registry signature, or live enforcement. Use `ch demo --root DIR` to keep
the demo in a chosen directory.

## Zero-flag bootstrap

After install, from the target repository root:

```bash
ch bootstrap
```

With no flags, `ch bootstrap` is the zero-required-parameter consumer
onboarding path. It infers the GitHub `owner/name` repository from the git
remote, defaults to `mode: shadow` and `autonomy: R0`, and writes the thin
workflow callers, `change-harness.yaml`, a verification-profile skeleton,
`change-harness.ownership.yaml`, and ownership candidates. It does not call the
network, change GitHub settings, or handle key material.

Preview without writing, then review the generated files:

```bash
ch bootstrap --dry-run
```

Raise the mode only after the adoption review:

```bash
ch bootstrap --mode enforce --autonomy R1 --reviewers reviewer-a,reviewer-b
```

`--mode enforce` and `--autonomy R1` require reviewers. Existing custom files
and profiles are preserved unless `--force` is passed. The exact writes and
refusals are the `scripts/consumer_init.py` contract; at a source-checkout HEAD
that does not yet expose the `ch bootstrap` subcommand, run
`python3 scripts/consumer_init.py` with the same flags.

For the public Action distribution, pin the public repository and ref and omit
the private-source token from the generated callers:

```bash
ch bootstrap --distribution-repo public-org/change-harness \
  --distribution-ref <audited-sha> --public-action
```

`--public-action` changes only the generated caller secrets; the reusable
workflows keep the optional private-source fallback for self-hosted harnesses.

### Privileged bootstrap is not `ch bootstrap`

`ch bootstrap` onboards a consumer repository. It is unrelated to
`scripts/bootstrap.py`, the operator-only script that creates the GitHub
`admission` environment and uploads environment secrets. That script requires a
GitHub token, a secret source, and PyNaCl; it must run from a separate trusted
operator session, never from a local agent session. See
[bootstrap.md](bootstrap.md).

## Makefile targets

The Makefile uses `$(PYTHON)` (default `python3`) and installs the package
instead of setting `PYTHONPATH`:

```bash
make install    # python3 -m pip install -e ".[test]"
make test       # install, then run the full stdlib unittest suite
make runtime    # install, then run tests.e2e.test_runtime
make validate   # install, then run tests.contract.schemas.test_schemas
make check      # dependency-free compileall over src tests scripts gate tools
make lint       # ruff over src/change_harness (requires: python -m pip install ruff)
make type       # mypy --config-file mypy.ini (requires: python -m pip install mypy;
                #   reports the errors recorded in that baseline, so it can exit non-zero)
```

On Windows or when only `python` is on `PATH`, override the interpreter:

```powershell
make test PYTHON=python
```

For an offline install, install `setuptools` and `wheel` into the environment
first and run pip with `--no-build-isolation`:

```bash
python -m pip install setuptools wheel
make install INSTALL_ARGS=--no-build-isolation
```

## Troubleshooting

- **`ModuleNotFoundError: change_harness`**: the package is not installed in the
  interpreter that runs the command. Activate the virtual environment, or run
  `python -m pip install -e .` with the same interpreter as `ch`.
- **`ch` is not found**: the virtual environment is not active. Use the absolute
  `<venv>/bin/ch` path, or run `python -m change_harness.cli --help`. That last
  command only works if the package is importable in the running interpreter, so
  check it first: `python -c "import change_harness"`; if that fails, run
  `python -m pip install -e .` with the same interpreter.
- **`requires-python` error**: `python3` is older than 3.12. Check
  `python3 --version`, install 3.12, and recreate the virtual environment.
- **`pip` installs elsewhere**: run `python -m pip` rather than a bare `pip` so
  the install lands in the interpreter you intend to use.
- **A data file is missing after install**: run
  `python -m pip show -f change-harness` and confirm the
  `share/change-harness/...` entries. A source checkout still has the
  authoritative files under `policies/`, `profiles/`, and `spec/`.
## First end-to-end run: an empty repository

Everything below is measured from a clean tree on `main`, in the order a new
adopter runs it. Commands that need the harness sources say so; nothing here
needs a GitHub token.

1. **Install and wire the consumer repository.** From the *target* repository
   root (it only needs `git init` and a remote, no commits):

   ```bash
   ch bootstrap --ref <audited-commit-sha>
   ```

   `ch bootstrap` writes the two thin workflow callers, `change-harness.yaml`,
   the profile skeleton, the policy overlay, and the ownership files. It prints
   `next_commands` (stage, commit, push) and `next_steps` (what a human still
   owns). `--ref` is what the callers `uses:`; pin it before enforcing, the
   default (`main`) is a moving target.

2. **Scaffold the root.** The harness does **not** copy `root/` into the
   consumer, so this step runs from a change-harness checkout and names the
   consumer tree as its target:

   ```bash
   CH=/path/to/change-harness
   python "$CH/scripts/init_consumer_root.py" --out /path/to/consumer --mode lightweight
   ```

   This writes `root/trustees.yaml`, `root/apps.yaml`, `root/authority.yaml`,
   `root/lightweight-policy.json`, and the `.example.*` templates. Every value
   the adopter must supply is a `REPLACE_WITH_...` marker, on purpose: the
   scaffold produces no key and no signature.

3. **Ask the doctor what remains.** `doctor` is read-only and works offline;
   without a token it checks the local tree and reports the remote layer as
   SKIP, not PASS:

   ```bash
   PYTHONPATH="$CH/src" python "$CH/scripts/doctor.py" \
     --repo <owner>/<name> --root-dir /path/to/consumer
   ```

   On the tree from step 2 the expected result is `RESULT: FAIL` with one
   line naming exactly what is unfilled — every `REPLACE_WITH_...` above, plus
   `lightweight-policy.json` digests. That list *is* the remaining work: fill
   the yaml identities, compute the digests, sign the policy, then re-run the
   doctor until it passes. The ADR-level choices behind those fields are in
   [consumer-root.md](consumer-root.md); the enforcement behaviour is in
   [../design/lightweight-enforce.md](../../design/history/lightweight-enforce.md).

Order matters: run 1, then 2, then 3. `ch bootstrap` deliberately writes no
`root/`, so a directory where `ch onboard --apply` and the scaffold are merged
into one step does not exist yet; treating the two as one command leaves the
tree half-wired.

## Next

`ch --help` confirms the package works; it does not yet wire anything into a
repository. The next step scaffolds that wiring:

- **[bootstrap.md](bootstrap.md)** — `ch bootstrap` writes the consumer files
  (workflows, profile, ownership) without calling GitHub or touching keys.
- **[../operations/README.md](../README.md)** — the full adopter
  order, starting with the install you just finished.

If you only want to see what the tool does before changing a repository, run
`ch bootstrap --dry-run` in a scratch checkout first.

## One-image build: core CLI plus control plane

`deploy/control-plane/Dockerfile` builds the single published image that contains the `ch` CLI from the core wheel, the public consumer bundle at `/change-harness`, the deployment role services, and the optional `control_plane` service from the separate `change-harness-control-plane` distribution. The image installs the packages into one virtual environment; the core wheel stays CLI-only. All distributions share one version and one image manifest. The published package is `ghcr.io/agentic-harness-stack/change-harness`, pinned by digest. Build it from the repository root with an explicit tag:

```bash
make control-plane-image
# Equivalent direct build:
docker build -f deploy/control-plane/Dockerfile \
  -t change-harness:0.3.2 .
```

Override the tag with `make control-plane-image CONTROL_PLANE_IMAGE=<tag>`.
The image starts the standalone `change-harness-control-plane` entrypoint on
`0.0.0.0:8765` by default; run a CLI command by overriding the command:

```bash
docker run --rm change-harness:0.3.2 ch --help
docker run --rm -p 8765:8765 \
  -e CHANGE_HARNESS_PROVIDERS=github \
  -e CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET \
  -e CHANGE_HARNESS_EXPECTED_REPO=owner/repo \
  change-harness:0.3.2
```

The image runs as non-root UID 10001, copies no secret or private key, and keeps
its bundled docs read-only. Pass credentials at run time only.
`.github/workflows/container-smoke.yml` builds and probes the image on PRs and
main; tag releases attach the digest, SBOM, vulnerability scan, and signature evidence. See
[deploy/control-plane/README.md](../../../deploy/control-plane/README.md) for the
remaining steps.

## Start the control plane with `ch server`

When the core package and the separate `change-harness-control-plane` service
are installed, the same `ch` entry point can start the control plane. The
service dependencies are optional and are imported only when this command runs;
every other `ch` command works without them.

```bash
python -m pip install change-harness "change-harness-control-plane[server]"
# from a source checkout:
python -m pip install -e . -e "services/control-plane[server]"

ch server                        # http://127.0.0.1:8765
ch server --host 0.0.0.0         # same port, non-loopback
ch server --check                # validate configuration, do not start
ch server --reload               # development only
```

`ch server --check` reads the same environment, validates the enabled providers
and bindings, and when the Remote UI is enabled it also validates the
OAuth/tenant settings and the store path without opening or creating the store.
It prints a JSON summary and exits 0 or 2 without binding a socket or importing
FastAPI/uvicorn. Use it in CI or a deployment preflight.

`--host` defaults to `127.0.0.1` and `--port` defaults to `8765`. The webhook
routes are unauthenticated at the HTTP layer and rely on provider signatures;
the optional Remote UI adds GitHub OAuth. There is no multi-tenant
authorization, so keep the default loopback bind or put a non-loopback bind
behind an authenticated ingress. `--reload` restarts on source changes and is a
development convenience only; do not use it in a deployed service.

The server reads its required webhook secrets and repository/project bindings
from the documented `CHANGE_HARNESS_*` environment variables and validates
them at startup. It fails closed when they are missing and never prints secret
values or filesystem paths. If `control_plane`, FastAPI, or uvicorn is missing,
`ch server` exits 2 with an install hint instead of starting.

The `server` extra is declared by `change-harness-control-plane`; the core
wheel stays CLI-only and does not contain `control_plane`. The service
distribution depends on the core package and tracks its version.
