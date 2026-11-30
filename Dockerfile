# syntax=docker/dockerfile:1
#
# A container that can run `ch` without a local checkout.
#
# This exists so a consumer can adopt change-harness without first assembling a Python
# environment, and so the gate can be run identically on a laptop and on a runner. The
# image installs the package; it does not bundle any key material, and it must not -
# keys are mounted at run time or not present at all.
#
# STATUS: NOT BUILT. Neither host available when this was written has Docker, so this
# file has been checked against the tree (every COPY source exists, the CMD matches the
# console script in pyproject.toml, no key directory is copied) but it has never been
# built or run. Do not treat it as a working install path until someone runs:
#
#     docker build -t change-harness . && docker run --rm change-harness ch --version
#
# and records the result. A Dockerfile that has never been built is a proposal, not a
# feature, and this repository's own rule is that a claim without an observation is not
# a claim.

FROM python:3.12-slim AS base

# `git` is a runtime dependency, not build tooling: ledger anchors and evidence both
# read commits, and `ci_evidence.py` shells out to it.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/change-harness

# Copy only what the build needs, so editing docs does not invalidate the layer that
# installs dependencies.
COPY pyproject.toml README.md ./
COPY src ./src

# Install into a virtualenv rather than the system interpreter: Debian's Python is
# externally managed (PEP 668), so `pip install` to system site-packages fails.
RUN python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/python -m pip install --no-cache-dir .

ENV PATH="/opt/venv/bin:${PATH}"

# The remaining repository content is needed at run time - policies, profiles, scripts
# and the gate - so it is copied after the package install.
COPY scripts ./scripts
COPY policies ./policies
COPY profiles ./profiles
COPY spec ./spec
COPY gate ./gate
COPY tools ./tools
COPY tests ./tests

# A non-root user with a writable home: `ch` writes reports and temporary extraction
# trees, and running as root hides that requirement until deployment.
RUN useradd --create-home --uid 10001 runner \
    && chown -R runner:runner /opt/change-harness
USER runner

# No ENTRYPOINT: the image is used as `docker run ... ch <command>` or as a base for a
# job that needs to run several commands. Setting `ch` as the entrypoint would make
# `docker run image --help` ambiguous about which `--help` is meant.
CMD ["ch", "--version"]
