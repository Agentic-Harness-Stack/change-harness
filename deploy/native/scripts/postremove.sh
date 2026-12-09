#!/bin/sh
# State under /var/lib/change-harness is deliberately kept across upgrades and
# uninstalls; only the unit cache needs refreshing.
set -eu

if command -v systemctl >/dev/null 2>&1; then
    systemctl daemon-reload >/dev/null 2>&1 || true
fi

exit 0
