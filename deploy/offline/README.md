# Offline bundle

Build once on a connected host, verify and install on a disconnected host. The
bundle carries the core, control-plane, signer, publisher, and merger
wheels, their server extras, policy/spec data, host templates, and the
deploy assets. It carries no secrets and no root
keys.

## Build on a connected host

```bash
./deploy/offline/build-bundle.sh /tmp/change-harness-bundle
# optionally include a loadable image:
WITH_IMAGE=1 ./deploy/offline/build-bundle.sh /tmp/change-harness-bundle
```

The script requires Python 3.12+ and network access for the server extras. It
writes `wheelhouse/`, copied assets, `MANIFEST.sha256`, and optionally
`control-plane-image.tar`. Move the whole directory to the offline host over an
approved channel.

## Install on the offline host

```bash
cd /path/to/change-harness-bundle
sha256sum -c MANIFEST.sha256

python3.12 -m venv venv
venv/bin/python -m pip install --no-index --find-links wheelhouse \
  change-harness "change-harness-control-plane[server]" \
  change-harness-signer change-harness-publisher change-harness-merger
venv/bin/ch version
venv/bin/ch server --check   # still requires the deployment's own env
```

For the image path:

```bash
docker load -i control-plane-image.tar
docker run --rm change-harness-control-plane:offline ch version
docker run --rm change-harness-control-plane:offline ch server --check
```

## Verify isolation

Run the install and smoke commands on a host with no network (or inside
`unshare -n`). A successful `pip install --no-index` proves the wheelhouse is
complete; `ch version` and `ch server --check` prove the local CLI/service
path. The Remote UI still needs a reachable GitHub OAuth endpoint; a fully
air-gapped UI deployment needs an internal OAuth/identity plan, which this
bundle does not provide.

## Drill record

See [2026-12-09 offline bundle drill](../../docs/reports/audits/2026-12-09-offline-bundle-drill.md).

## Notes

- The bundle's manifest covers the wheelhouse and copied assets. It does not
  replace the release checksums or image signature.
- Do not copy `.env.control-plane`, OAuth client secrets, webhook secrets, or
  root/trustee private material into the bundle.
- The server extras are downloaded without a lockfile; record the versions in
  the install report and keep the bundle immutable.
