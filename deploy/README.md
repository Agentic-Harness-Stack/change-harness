# Deploy assets

`deploy/` holds deployment assets, not gate authority.

## Deployment profiles

| Profile | Who | Artifact | Infrastructure | Verify | Rollback |
|---|---|---|---|---|---|
| Local console | adopter / operator | `ch` and `ch ui` from the installed wheel | workstation with a checkout; loopback only | `ch version`; `ch ui`; `ch doctor` | stop the process; remove the local workspace registry |
| GitHub Action (default) | repository owner | reusable workflow pinned to a SHA plus the GitHub App | none; GitHub-hosted runners | required check plus a canary PR | remove the caller workflow; revoke the App |
| Self-hosted runner | platform team | `deploy/systemd/github-actions-runner.service` plus `scripts/install_ecs_runner.py` | Linux systemd host; keyless, ephemeral | dry-run with a pinned archive digest; `systemctl status`; label smoke | stop/disable the unit; remove the runner |
| Control plane | platform team | `deploy/control-plane/Dockerfile` image plus `compose.yaml` or `deploy/systemd/change-harness-control-plane.service` | Linux container or systemd host behind TLS ingress; one instance until shared state exists | `ch server --check`; `/healthz`; Remote UI login drill | redeploy the previous image digest; restore the SQLite/audit backup |
| Offline / air-gapped | regulated organization | [offline bundle](offline/README.md): wheels, server extras, policies, adapters, optional image tar | internal registry; no internet access | `sha256sum -c MANIFEST.sha256`; `pip install --no-index`; `ch server --check` | rebuild the bundle from the previous signed release |

The default GitHub deployment needs no control-plane service. The control plane
is a single-tenant, experimental service; the Remote UI stays non-production
until its live OAuth exchange, durable store wiring, and deployment guide land.
The image starts `ch server` on `0.0.0.0:8765`; override the command for CLI
use. The self-hosted runner is for heavy or private jobs only and holds no
admission keys.

No profile is supported until its verify commands pass on a clean host and the
release records the artifact digest. `.github/workflows/container-smoke.yml`
builds and probes the control-plane image on PRs and main; the digest, SBOM,
vulnerability scan, and signature remain open. See
[control-plane/README.md](control-plane/README.md) for the remaining steps.
