# Deploy assets

`deploy/` holds deployment assets, not gate authority.

The single published container package is
`ghcr.io/agentic-harness-stack/change-harness`. It is the consumer tool image
and the optional control-plane/role image at the same version and digest; the
image bundles this file as `DEPLOY.md` and the profile READMEs under
`/opt/change-harness/deploy/` plus the public consumer tree at
`/change-harness`.

## Deployment profiles

| Profile | Who | Artifact | Infrastructure | Verify | Rollback |
|---|---|---|---|---|---|
| Windows portable | end user | `change-harness-<ver>-windows-x64.zip` with `ch.exe` and `_internal/`; [native README](native/README.md) | Windows x64; no Python, pip, Docker, or administrator rights; state under `%LOCALAPPDATA%\change-harness` | SHA256; `ch --version`; `ch server --check`; loopback `/healthz` | delete the expanded folder; remove `%LOCALAPPDATA%\change-harness` |
| Linux package | end user / platform team | `.deb` and `.rpm` with `/usr/bin/ch`, `/usr/lib/change-harness`, hardened systemd unit; [native README](native/README.md) | Debian/Ubuntu or Fedora/RHEL x86_64; no system Python; server runs as `change-harness` | SHA256; `ch --version`; `ch server --check`; `systemctl start`; `/healthz` | install the previous package version; state under `/var/lib/change-harness` is kept |
| Local console | adopter / operator | `ch` and `ch ui` from the installed wheel | workstation with a checkout; loopback only | `ch version`; `ch ui`; `ch doctor` | stop the process; remove the local workspace registry |
| GitHub Action (default) | repository owner | reusable workflow pinned to a SHA plus the GitHub App | none; GitHub-hosted runners | required check plus a canary PR | remove the caller workflow; revoke the App |
| Self-hosted runner | platform team | `deploy/systemd/github-actions-runner.service` plus `scripts/install_ecs_runner.py` | Linux systemd host; keyless, ephemeral | dry-run with a pinned archive digest; `systemctl status`; label smoke | stop/disable the unit; remove the runner |
| Control plane (unified published image) | platform team | `ghcr.io/agentic-harness-stack/change-harness` (built from `deploy/control-plane/Dockerfile`, containing `ch`, `/change-harness` consumer bundle, role services and optional control plane) plus `compose.yaml` or `deploy/systemd/change-harness-control-plane.service` | Linux container or systemd host behind TLS ingress; one instance until shared state exists | `ch server --check`; `/healthz`; Remote UI login drill | redeploy the previous image digest; restore the SQLite/audit backup |
| Signer | platform team | [deploy/signer](signer/README.md): image, compose profile, systemd unit | Linux; mounted App private key; self-hosted/private experimental only (Managed HSM/KMS not implemented) | `change-harness-signer --check`; `/healthz`; control-plane installation-token fetch | stop the service; remove the mounted key; no state to restore |
| Offline / air-gapped | regulated organization | [offline bundle](offline/README.md): wheels, server extras, policies, host templates, optional image tar | internal registry; no internet access | `sha256sum -c MANIFEST.sha256`; `pip install --no-index`; `ch server --check` | rebuild the bundle from the previous signed release |

The native Windows ZIP and Linux packages are the end-user install path;
Python and pip remain developer/CI entry points. `.github/workflows/native-build.yml`
builds the frozen one-folder payload and smokes it with no system Python on
Windows and in clean Ubuntu/Fedora containers. `.github/workflows/artifact-freeze.yml`
is the manual, non-publishing freeze: it builds or collects the same artifacts
from one commit, writes SHA-256 manifests, records SBOMs where supported, and
reports missing or blocked artifacts without creating a tag. `release.yml`
attaches the native artifacts, checksums, SBOM, and signatures to a tagged
release.

The default GitHub deployment needs no control-plane service. The control plane
is a single-tenant, experimental service; the Remote UI stays non-production
until its live OAuth exchange, durable store wiring, and deployment guide land.
The image starts `ch server` on `0.0.0.0:8765`; override the command for CLI
use. The self-hosted runner is for heavy or private jobs only and holds no
admission keys.

No profile is supported until its verify commands pass on a clean host and the
release records the artifact digest. `container-smoke.yml` builds and probes the
control-plane image on PRs and main; `native-build.yml` does the same for the
native artifacts. The signed release manifest and recorded digests are the
remaining evidence gate; see [native/README.md](native/README.md) and
[control-plane/README.md](control-plane/README.md) for the remaining steps.
