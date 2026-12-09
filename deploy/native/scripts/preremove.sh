#!/bin/sh
# Stop the service before its payload disappears, but never fail an uninstall
# just because systemd is absent (containers, chroots).
set -eu

if command -v systemctl >/dev/null 2>&1; then
    systemctl stop change-harness.service >/dev/null 2>&1 || true
    systemctl disable change-harness.service >/dev/null 2>&1 || true
fi

exit 0
