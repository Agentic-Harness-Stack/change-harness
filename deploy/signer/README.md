# Signer deployment

The signer is the only service that holds the GitHub App private key. The
control plane asks it for short-lived App JWTs and installation tokens through
`CHANGE_HARNESS_SIGNER_URL`; the key is never mounted into the control-plane
image or chart.

This directory adds container and systemd assets to the existing
`change-harness-signer` wheel. It does not make the signer part of the
control-plane image.

## Custody scope

This is a **self-hosted/private experimental** deployment. The mounted PEM is
not the Managed App HSM/KMS path required by ADR 0044: that path needs an
HSM/KMS-backed signer that never exposes the private key, and it is not
implemented here. Do not use this file-mounted asset for the public Managed App
production trust domain. Managed App production credentials wait for the HSM/KMS
custody, rotation/revocation, and break-glass review.

## Container

```bash
cd deploy/signer
install -d -m 0700 secrets
install -m 0600 /secure/path/github-app-key.pem secrets/app-key.pem
cp signer.env.example .env.signer
# edit .env.signer: app id and a 16+ character service token
docker compose up -d --build
docker compose run --rm signer change-harness-signer --check
curl -fsS http://127.0.0.1:8770/healthz
```

The container runs read-only, non-root UID 10002, drops all capabilities, and
mounts only the private key plus a tmpfs. The key must remain `0600` and owned
by the deployment operator; the container receives it read-only.

The signer is loopback-bound by default in compose. Put it on an internal
network shared with the control plane, or run the control plane on the same
host and point `CHANGE_HARNESS_SIGNER_URL` at `http://127.0.0.1:8770`.

For the control-plane compose profile, set:

```text
CHANGE_HARNESS_SIGNER_URL=http://signer:8770
CHANGE_HARNESS_SIGNER_SERVICE_TOKEN=<the same token>
```

in the control-plane environment file, copy the signer env/key into
`deploy/signer/`, then run:

```bash
cd deploy/control-plane
docker compose --profile signer up -d --build
```

## systemd

```bash
sudo useradd --system --home /opt/change-harness-signer \
  --shell /usr/sbin/nologin change-harness-signer
sudo install -d -m 0750 /etc/change-harness
sudo install -m 0400 -o change-harness-signer -g change-harness-signer \
  /secure/path/github-app-key.pem /etc/change-harness/app-key.pem
sudo cp signer.env.example /etc/change-harness/signer.env
sudo chmod 0600 /etc/change-harness/signer.env
# set CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY_FILE=/etc/change-harness/app-key.pem
sudo cp deploy/systemd/change-harness-signer.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now change-harness-signer
curl -fsS http://127.0.0.1:8770/healthz
```

Install the wheel into `/opt/change-harness-signer/venv` and keep the key
root-owned/readable only by the signer user. The unit restricts the system,
home, devices, capabilities, and address families; it has no writable state
directory.

## Verification

- `change-harness-signer --check` prints app id/host/port and exits 0.
- `GET /healthz` returns 200.
- The control plane can mint an installation token with the configured
  `CHANGE_HARNESS_SIGNER_SERVICE_TOKEN`.
- The key file is not present in the control-plane image or chart values.
- Rotating the key means replacing the mounted file and restarting the signer;
  sessions/tokens are short-lived and need no database migration.

## Boundary

The signer does not merge, publish status, approve, or decide admission. It
serves App JWTs and installation tokens only. Root/reviewer/model keys stay
outside this service.
