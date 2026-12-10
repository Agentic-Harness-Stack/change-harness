#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
out=${1:?usage: build-bundle.sh OUT_DIR}
python=${PYTHON:-python3}
wheelhouse="$out/wheelhouse"

if ! "$python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "build-bundle: Python 3.12+ is required" >&2
  exit 2
fi

mkdir -p "$wheelhouse"
for package in \
  "$root" \
  "$root/services/control-plane" \
  "$root/services/signer" \
  "$root/services/publisher" \
  "$root/services/merger"; do
  "$python" -m pip wheel --no-deps --wheel-dir "$wheelhouse" "$package"
done

# Build-host-only step: vendor the server extras so the offline host can
# install these wheels with --no-index. This is the only network use.
"$python" -m pip download --dest "$wheelhouse" \
  "fastapi>=0.110" \
  "uvicorn>=0.29" \
  "httpx>=0.27" \
  "githubkit>=0.11" \
  "python-gitlab>=4.4" \
  "PyJWT[crypto]>=2.8"

for path in policies profiles spec templates integrations examples deploy README.md; do
  if [ -e "$root/$path" ]; then
    cp -a "$root/$path" "$out/"
  fi
done

if [[ ${WITH_IMAGE:-0} == "1" ]]; then
  docker build -f "$root/deploy/control-plane/Dockerfile" \
    -t change-harness-control-plane:offline "$root"
  docker save change-harness-control-plane:offline > "$out/control-plane-image.tar"
fi

manifest_paths=(wheelhouse policies profiles spec templates integrations examples deploy README.md)
if [[ -f "$out/control-plane-image.tar" ]]; then
  manifest_paths+=(control-plane-image.tar)
fi
(
  cd "$out"
  find "${manifest_paths[@]}" \
    -type f ! -name MANIFEST.sha256 -print0 \
    | sort -z \
    | xargs -0 sha256sum > MANIFEST.sha256
)
echo "bundle written to $out"
