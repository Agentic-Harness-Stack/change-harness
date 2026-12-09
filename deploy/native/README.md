# Native `ch` distribution

This directory builds the frozen `ch` artifact and its platform packages. The
frozen payload is the same on Windows and Linux: one executable plus a
one-folder runtime, produced by `deploy/native/change-harness.spec`.

## Artifacts

| Platform | Artifact | Contents |
|---|---|---|
| Windows x64 | `change-harness-<ver>-windows-x64.zip` | `ch.exe`, `_internal/`, `README.txt`, `LICENSES/` |
| Debian/Ubuntu x86_64 | `change-harness_<ver>_amd64.deb` | `/usr/bin/ch`, `/usr/lib/change-harness/`, systemd unit, `/etc` + `/var/lib` directories |
| Fedora/RHEL x86_64 | `change-harness-<ver>-1.x86_64.rpm` | same layout |

The package installs a symlink at `/usr/bin/ch` to
`/usr/lib/change-harness/ch`; the runtime lives under `/usr/lib` so the CLI can
be invoked by any user without writing beside the binary. It has no system Python or pip dependency. The server unit runs as the dedicated `change-harness`
user with the hardening directives in `deploy/native/change-harness.service`.

## Build

The build environment needs Python 3.12, both distributions, the `server`
extra, and PyInstaller:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install . "./services/control-plane[server]" "pyinstaller==6.20.0"

python tools/build_native.py --dist dist/native --work build/native freeze
python tools/build_native.py --dist dist/native --out dist windows-zip
python tools/build_native.py --dist dist/native --out dist --nfpm /path/to/nfpm linux-packages
```

`tools/build_native.py windows-zip` can run on any host because the PyInstaller
payload is built on the target host; the CI job builds Windows on
`windows-latest` and Linux on `ubuntu-latest`. The version is read from
`pyproject.toml` and is the only version input.

## Run the server

Linux package install:

```bash
sudo dpkg -i change-harness_*.deb        # Debian/Ubuntu
sudo rpm -i change-harness-*.x86_64.rpm  # Fedora/RHEL
sudo install -d -m 0750 -o change-harness -g change-harness /var/lib/change-harness
sudo touch /etc/change-harness/control-plane.env
sudo chmod 0600 /etc/change-harness/control-plane.env
sudoedit /etc/change-harness/control-plane.env   # set providers and secrets
sudo systemctl enable --now change-harness
curl -fsS http://127.0.0.1:8765/healthz
```

`ch server --check` validates the environment without binding a socket and is
the preflight used by the CI smoke tests. The server binds loopback by default;
put TLS in front of it for any non-loopback deployment.

Windows portable:

```powershell
Expand-Archive change-harness-<ver>-windows-x64.zip .
.\change-harness-<ver>-windows-x64\ch.exe --version
.\change-harness-<ver>-windows-x64\ch.exe server
```

State and configuration live under `%LOCALAPPDATA%\change-harness` on Windows
and under the XDG state/config directories (or `/var/lib/change-harness`) on
Linux. Never write state beside the executable.

## Evidence boundaries

A successful zip/package build is not a release claim. The release gates
require clean Windows and Ubuntu/Fedora install smokes, SHA256 checksums, an
SBOM, signatures for the published artifacts, and a version equal to
`pyproject.toml`. `native-build.yml` runs the clean-runner and clean-container
smokes; `release.yml` attaches the signed artifacts and evidence.
