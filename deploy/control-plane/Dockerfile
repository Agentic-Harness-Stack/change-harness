# syntax=docker/dockerfile:1
#
# One image for the Change Harness core CLI (`ch`) and the optional
# control-plane service (`control_plane`).
#
# Build from the repository root so both local packages resolve without a
# package index:
#
#   docker build -f deploy/control-plane/Dockerfile \
#     -t change-harness-control-plane:0.1.0.dev0 .
#
# The image installs the core `change-harness` wheel and the separate
# `change-harness-control-plane` distribution (with its `server` extra) into
# one virtual environment. The core wheel does not contain `control_plane`.
# The default command starts the service entrypoint on 0.0.0.0:8765; CLI
# commands remain available by overriding the command.
# No key material or secret is copied into the image; mount credentials at
# run time instead.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:${PATH}"

LABEL org.opencontainers.image.title="change-harness-core-control-plane" \
      org.opencontainers.image.description="Change Harness CLI and optional control-plane service in one image" \
      org.opencontainers.image.version="0.1.0.dev0" \
      org.opencontainers.image.licenses="Apache-2.0"

# Git is a runtime dependency for the CLI's ledger and evidence commands.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/change-harness

# Only the files the two local packages need are copied, so unrelated edits do
# not invalidate the install layer. Paths are relative to the repository root.
COPY pyproject.toml README.md ./
COPY src ./src
COPY services/control-plane/pyproject.toml ./services/control-plane/pyproject.toml
COPY services/control-plane/README.md ./services/control-plane/README.md
COPY services/control-plane/src/control_plane ./services/control-plane/src/control_plane

# The root package ships these paths as data files, and setuptools fails when a
# declared data-file is absent. They also give the installed CLI its reference
# policies, profiles, schemas, scripts, and root templates.
COPY policies ./policies
COPY profiles ./profiles
COPY spec ./spec
COPY scripts ./scripts
COPY root ./root

# One install provides the `ch` console script, the `control_plane` package, and
# the optional server dependencies. This is the one-tool/one-artifact path.
RUN python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/python -m pip install --no-cache-dir . \
    && /opt/venv/bin/python -m pip install --no-cache-dir "./services/control-plane[server]" \
    && /opt/venv/bin/python -m pip uninstall -y pip \
    && /usr/local/bin/python -m pip uninstall -y pip

# Documentation is bundled read-only. It is a separate layer from the installed
# packages and stays owned by root so the runtime user cannot rewrite it.
COPY docs ./docs

# Non-root runtime user. The checkout directory stays writable for reports and
# temporary extraction trees, while bundled docs are root-owned and read-only.
RUN useradd --create-home --uid 10001 controlplane \
    && chown -R controlplane:controlplane /opt/change-harness \
    && chown -R root:root /opt/change-harness/docs \
    && chmod -R a-w /opt/change-harness/docs \
    && chmod a-w /opt/change-harness/README.md

USER controlplane

EXPOSE 8765

# The image runs the service entrypoint by default, so the probe is meaningful
# for a running control plane. A CLI-only invocation exits before this probe
# matters.
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=2)"]

# `ch` and the service entrypoint share the image but remain separate
# processes. The default is the service; run `ch <command>` to use the CLI.
CMD ["change-harness-control-plane"]
