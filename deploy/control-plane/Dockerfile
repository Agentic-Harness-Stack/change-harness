# syntax=docker/dockerfile:1
#
# Unified image for the Change Harness core CLI (`ch`), the public consumer
# tool bundle (`/change-harness`), the deployment role services, and the optional
# control-plane service (`control_plane`).
#
# Build from the repository root so both local packages resolve without a
# package index:
#
#   docker build -f deploy/control-plane/Dockerfile \
#     -t change-harness:0.3.2 .
#
# The image installs the core `change-harness` wheel and the separate
# `change-harness-control-plane` distribution (with its `server` extra) into
# one virtual environment. The core wheel does not contain `control_plane`.
# The default command starts the service entrypoint on 0.0.0.0:8765; CLI
# commands remain available by overriding the command.
# No key material or secret is copied into the image; mount credentials at
# run time instead.

FROM python:3.12-slim

ARG SOURCE_COMMIT=0000000000000000000000000000000000000000
ARG AUDITED_REUSE_REFS=""

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:${PATH}"

LABEL org.opencontainers.image.title="change-harness" \
      org.opencontainers.image.description="Change Harness CLI, public consumer tool bundle, deployment role services, and optional control-plane service in one image" \
      org.opencontainers.image.source="https://github.com/Agentic-Harness-Stack/change-harness" \
      org.opencontainers.image.url="https://github.com/Agentic-Harness-Stack/change-harness" \
      org.opencontainers.image.version="0.3.2" \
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
COPY services/signer/pyproject.toml ./services/signer/pyproject.toml
COPY services/signer/README.md ./services/signer/README.md
COPY services/signer/src/signer ./services/signer/src/signer
COPY services/publisher/pyproject.toml ./services/publisher/pyproject.toml
COPY services/publisher/README.md ./services/publisher/README.md
COPY services/publisher/src/publisher ./services/publisher/src/publisher
COPY services/merger/pyproject.toml ./services/merger/pyproject.toml
COPY services/merger/README.md ./services/merger/README.md
COPY services/merger/src/merger ./services/merger/src/merger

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
    && /opt/venv/bin/python -m pip install --no-cache-dir ./services/signer ./services/publisher ./services/merger \
    && /opt/venv/bin/python -m pip uninstall -y pip \
    && /usr/local/bin/python -m pip uninstall -y pip

# Documentation is bundled read-only. It is a separate layer from the installed
# packages and stays owned by root so the runtime user cannot rewrite it.
COPY docs ./docs
COPY deploy/README.md ./DEPLOY.md
COPY deploy/README.md ./deploy/README.md
COPY deploy/control-plane/README.md ./deploy/control-plane/README.md
COPY deploy/signer/README.md ./deploy/signer/README.md
COPY deploy/native/README.md ./deploy/native/README.md
COPY deploy/offline/README.md ./deploy/offline/README.md

# Public consumer bundle used by GitHub Actions workflows: `docker cp
# <image>:/change-harness/. .change-harness` yields the same public tree as
# `scripts/ops/build_action_bundle.py`.
COPY pyproject.toml README.md LICENSE SECURITY.md /change-harness/
COPY .github/workflows/base-ref.yml \
     .github/workflows/change-harness-enforce.yml \
     .github/workflows/change-harness-merge-group.yml \
     .github/workflows/change-harness-pr.yml \
     .github/workflows/change-harness-verdict.yml \
     .github/workflows/change-harness-verify.yml \
     /change-harness/.github/workflows/
COPY gate /change-harness/gate
COPY policies /change-harness/policies
COPY profiles /change-harness/profiles
COPY root/apps.example.yaml \
     root/authority.example.yaml \
     root/gates.example.yaml \
     root/lightweight-policy.example.json \
     root/seat-registry.example.json \
     root/seat-roster.example.json \
     root/standing-grants.example.json \
     root/trustees.example.yaml \
     root/trust-policy.example.json \
     /change-harness/root/
COPY scripts /change-harness/scripts
COPY spec /change-harness/spec
COPY src /change-harness/src
RUN rm -f /change-harness/src/README.md
COPY deploy/README.md /change-harness/DEPLOY.md
RUN /opt/venv/bin/python /opt/change-harness/scripts/ops/write_bundle_manifest.py \
    --bundle /change-harness \
    --source-commit "${SOURCE_COMMIT}" \
    --audited-reuse-refs "${AUDITED_REUSE_REFS}" \
    --source-dirty false

# Non-root runtime user. The checkout directory stays writable for reports and
# temporary extraction trees, while bundled docs are root-owned and read-only.
RUN useradd --create-home --uid 10001 controlplane \
    && chown -R controlplane:controlplane /opt/change-harness \
    && chown -R root:root /opt/change-harness/docs /opt/change-harness/deploy \
    && chmod -R a-w /opt/change-harness/docs /opt/change-harness/deploy \
    && chown root:root /opt/change-harness/README.md /opt/change-harness/DEPLOY.md \
    && chmod a-w /opt/change-harness/README.md /opt/change-harness/DEPLOY.md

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
