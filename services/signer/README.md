# Change Harness signer

`change-harness-signer` is the only package in this repository that is allowed
to hold a GitHub App private key. The control plane never receives the key and
never signs an App JWT in-process; it asks this service for an installation
token.

- `signer.AppKeySigner` - loads one RSA App private key from a file and signs
  short-lived RS256 App JWTs (`iat = now - 60`, `exp = iat + 600`).
- `signer.InstallationTokenMinter` - exchanges an App JWT for an installation
  access token through an injected HTTPS transport.
- `signer.SignerService` - a small authenticated JSON service:
  - `GET /healthz`
  - `POST /v1/app-jwt` -> `{"jwt": ..., "expires_at": ...}`
  - `POST /v1/installation-token` -> `{"token": ..., "expires_at": ...}`
- `change-harness-signer` - the standalone entrypoint. `--check` validates the
  configuration without binding a socket.

## Configuration

| Variable | Required | Meaning |
|---|---|---|
| `CHANGE_HARNESS_SIGNER_APP_ID` | yes | GitHub App id |
| `CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY_FILE` | yes | mounted RSA PEM file, not an inline secret |
| `CHANGE_HARNESS_SIGNER_SERVICE_TOKEN` | yes | bearer token the control plane presents |
| `CHANGE_HARNESS_SIGNER_GITHUB_API_BASE` | no | default `https://api.github.com` |
| `CHANGE_HARNESS_SIGNER_HOST` | no | default `127.0.0.1` |
| `CHANGE_HARNESS_SIGNER_PORT` | no | default `8770` |

The private-key file must not be group/world readable on POSIX. Inline private
key values are refused; mount the key read-only into the signer process. The
signer never accepts root, reviewer, or model keys, and installation tokens are
returned only to the authenticated control plane.

```sh
change-harness-signer --check
change-harness-signer
```

For the container, compose profile, and hardened systemd unit, see
[deploy/signer](../../deploy/signer/README.md).

Tests use generated keys and fake transports; no test opens a socket or uses a
committed private key.
