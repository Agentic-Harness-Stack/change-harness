Change Harness @VERSION@ - Windows portable

This folder contains `ch.exe` and its `_internal` runtime. No Python, pip,
Docker, or administrator rights are required for CLI and local loopback use.

Quick check (open PowerShell or Command Prompt in this folder):

    .\ch.exe --version
    .\ch.exe --help
    .\ch.exe server --check

Start the local control plane on loopback:

    .\ch.exe server

The Remote UI and local state are written under
`%LOCALAPPDATA%\change-harness`; nothing is written beside this executable.
An explicit `CHANGE_HARNESS_STORE` / `CHANGE_HARNESS_STATE` overrides the
default. Do not run `ch.exe` from a protected system directory.

See the native distribution runbook:
https://github.com/Agentic-Harness-Stack/change-harness/blob/main/deploy/native/README.md
