#!/bin/sh
# Shared by the deb and rpm maintainer scripts (nfpm runs it as root).
set -eu

if ! getent group change-harness >/dev/null 2>&1; then
    groupadd --system change-harness
fi
if ! getent passwd change-harness >/dev/null 2>&1; then
    useradd --system --gid change-harness --home-dir /var/lib/change-harness \
        --shell /usr/sbin/nologin change-harness
fi

install -d -o root -g root -m 0755 /etc/change-harness
install -d -o change-harness -g change-harness -m 0750 /var/lib/change-harness

if command -v systemctl >/dev/null 2>&1; then
    systemctl daemon-reload >/dev/null 2>&1 || true
fi

exit 0
