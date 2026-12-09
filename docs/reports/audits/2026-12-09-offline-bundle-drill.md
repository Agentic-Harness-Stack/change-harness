# Offline bundle drill — 2026-12-09

Status: **pass for build + `--no-index` install** on the same Linux x86_64
host. A true disconnected host and the optional image tar were not exercised.

Base commit: `fc9f6cb` (control-plane readiness/metrics) plus the offline
bundle from `deploy/offline`.

## Build (connected)

```bash
PYTHON=.venv/bin/python deploy/offline/build-bundle.sh /tmp/kilo/offline-bundle
```

Result: exit 0. The wheelhouse contained the core/service wheels and the
server extras (FastAPI, uvicorn, httpx, githubkit, python-gitlab, PyJWT,
cryptography, and transitive dependencies). `MANIFEST.sha256` was written.

## Verify and install (no index)

```bash
cd /tmp/kilo/offline-bundle
sha256sum -c MANIFEST.sha256          # exit 0
python3.12 -m venv /tmp/kilo/offline-venv
/tmp/kilo/offline-venv/bin/python -m pip install --no-index \
  --find-links wheelhouse \
  change-harness "change-harness-control-plane[server]"
/tmp/kilo/offline-venv/bin/ch version
CHANGE_HARNESS_PROVIDERS=github \
CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET=offline-smoke \
CHANGE_HARNESS_EXPECTED_REPO=owner/repo \
  /tmp/kilo/offline-venv/bin/ch server --check
```

Result:

- `sha256sum -c MANIFEST.sha256`: all files OK.
- `ch version`: `0.1.0.dev0`.
- `ch server --check`: `ok: true`, `providers: ["github"]`,
  `publish_enabled: false`.

## Limits and follow-ups

- Build and install ran on the same host; the install used `--no-index`, which
  proves the wheelhouse is complete for these extras, not that an air-gapped
  network path works.
- The image tar path (`WITH_IMAGE=1`) was not built; Docker was unavailable.
- No OAuth login was attempted; the bundle does not solve an air-gapped OAuth
  provider.
- Re-run on a disconnected VM, include the image tar, and record the exact
  package versions and digests in the next drill.
