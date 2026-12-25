#!/bin/sh
# Skeleton for a protected private-Gerrit base-ref test job.
# Not an active pipeline. Inputs are explicit trusted SHAs from the CI job;
# do not pass deployment credentials to this script.
set -eu

: "${CHANGE_HARNESS_REPO:?set to the checked-out bare/clean repository}"
: "${BASE_SHA:?set to the protected target branch tip}"
: "${HEAD_SHA:?set to the exact patchset commit}"
: "${TEST_COMMAND:?set to the trusted base test command}"

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT INT TERM

git -C "$CHANGE_HARNESS_REPO" archive "$HEAD_SHA" | tar -x -C "$WORKDIR"

# Overlay base-owned harness material onto the patchset tree.
for path in tests profiles change-harness.yaml pytest.ini pyproject.toml; do
  if git -C "$CHANGE_HARNESS_REPO" cat-file -e "$BASE_SHA:$path" 2>/dev/null; then
    rm -rf "$WORKDIR/$path"
    git -C "$CHANGE_HARNESS_REPO" archive "$BASE_SHA" "$path" | tar -x -C "$WORKDIR"
  fi
done

cd "$WORKDIR"
# The caller must ensure TEST_COMMAND runs only trusted base-owned tests and
# has no secret environment variables available.
sh -c "$TEST_COMMAND"
