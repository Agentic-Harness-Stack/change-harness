#!/usr/bin/env bash
# Shared "Prepare Python dependencies" step for every workflow that runs the
# trusted test suite.
#
# Why this exists (#295, and the drift fixed here): the enforce workflow installed
# the consumer's optional extras before running the trusted tests, while the
# factory verdict workflow did not. The suite's PyNaCl-gated attestation tests
# therefore skipped under verdict (27 skips), the zero-skip rule turned the tests
# phase red, and `change-harness/verdict` — a required status check on this
# repository's ruleset — failed on every pull request. Two copies of the install
# logic is what allowed that drift, so both workflows now call this file.
#
# Contract:
#   * installs into an isolated prefix ($RUNNER_TEMP/ch-deps), never into the
#     runner's system site-packages, so PEP 668 / EACCES cannot bite;
#   * exports DEPS_DIR into $GITHUB_ENV for the later `--deps-dir` flag;
#   * fails closed: a manifest that exists but installs nothing is an error, not
#     a silent "no deps" (that would resurface as a skip, not a failure).
#
# Inputs (environment):
#   PYTHON_EXTRAS  comma-separated optional extras, e.g. "dev,tools"; empty = none
#   UV_VERSION     uv version used when uv.lock is present
set -euo pipefail

DEPS_DIR=""
extras=()
if [ -n "${PYTHON_EXTRAS:-}" ]; then
  IFS=',' read -ra raw_extras <<< "$PYTHON_EXTRAS"
  for item in "${raw_extras[@]}"; do
    item="${item#"${item%%[![:space:]]*}"}"
    item="${item%"${item##*[![:space:]]}"}"
    if [ -n "$item" ]; then extras+=("--extra" "$item"); fi
  done
fi

if [ -f uv.lock ]; then
  # Install into an isolated prefix, never into the runner's system
  # site-packages. The hosted runner user does not own
  # /usr/local/lib/python*/dist-packages, so `--system` +
  # `--break-system-packages` fails closed with EACCES no matter
  # which interpreter setup-python provides (#295, round 3).
  # `--target` does not trip PEP 668 either, so neither root nor a
  # bypass flag is needed.
  DEPS_DIR="$RUNNER_TEMP/ch-deps"
  rm -rf "$DEPS_DIR" "$RUNNER_TEMP/uv-tool"
  mkdir -p "$DEPS_DIR"
  python3 -m pip install --disable-pip-version-check --no-input \
    --quiet --target "$RUNNER_TEMP/uv-tool" "uv==${UV_VERSION:-0.12.17}"
  UV="$(command -v uv || true)"
  if [ -z "$UV" ]; then UV="$RUNNER_TEMP/uv-tool/bin/uv"; fi
  "$UV" export --locked --no-emit-project "${extras[@]}" \
    -o "$RUNNER_TEMP/test-deps.txt"
  "$UV" pip install --target "$DEPS_DIR" --no-progress \
    -r "$RUNNER_TEMP/test-deps.txt"
elif compgen -G "requirements*.txt" > /dev/null; then
  DEPS_DIR="$RUNNER_TEMP/ch-deps"
  rm -rf "$DEPS_DIR"
  mkdir -p "$DEPS_DIR"
  python3 -m pip install --disable-pip-version-check --no-input \
    --target "$DEPS_DIR" -r requirements.txt
elif [ -f pyproject.toml ]; then
  DEPS_DIR="$RUNNER_TEMP/ch-deps"
  rm -rf "$DEPS_DIR"
  mkdir -p "$DEPS_DIR"
  if [ -n "${PYTHON_EXTRAS:-}" ]; then
    python3 -m pip install --disable-pip-version-check --no-input \
      --target "$DEPS_DIR" ".[${PYTHON_EXTRAS//[[:space:]]/}]"
  else
    python3 -m pip install --disable-pip-version-check --no-input \
      --target "$DEPS_DIR" .
  fi
else
  # No manifest is a normal state (a JSON-only consumer), but the caller still
  # forwards DEPS_DIR as --deps-dir. Leaving it unset made the caller pass an
  # empty string, which the consumer of this variable reads as "a path" and
  # fails closed on. Declare the absence explicitly instead of relying on the
  # caller to guess which of two meanings an empty value has.
  echo "No Python dependency manifest found; declaring an empty dependency dir."
  DEPS_DIR="${DEPS_DIR:-}"
  if [ -n "${GITHUB_ENV:-}" ]; then
    echo "DEPS_DIR=" >> "$GITHUB_ENV"
  fi
  echo "DEPS_DIR="
fi

# Fail closed, never skip silently: if a manifest exists but the
# installer left nothing behind, the job must fail here instead of
# letting the trusted step report import errors as a bad PR (#295).
if [ -f uv.lock ] || compgen -G "requirements*.txt" > /dev/null || [ -f pyproject.toml ]; then
  if [ ! -d "$DEPS_DIR" ] || [ -z "$(ls -A "$DEPS_DIR" 2>/dev/null)" ]; then
    echo "dependency install left $DEPS_DIR missing or empty" >&2
    exit 1
  fi
  if [ -n "${GITHUB_ENV:-}" ]; then
    echo "DEPS_DIR=$DEPS_DIR" >> "$GITHUB_ENV"
  fi
  echo "DEPS_DIR=$DEPS_DIR"
fi
