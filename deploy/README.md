# Deploy assets

`deploy/` holds deployment assets, not gate authority.

- `systemd/github-actions-runner.service` installs a self-hosted runner for the
  evidence/verdict workflows. It does not change gate semantics and must not be
  used to bypass admission.

Production design remains GitHub-hosted or self-hosted CI; this directory does
not contain a control-plane service.
