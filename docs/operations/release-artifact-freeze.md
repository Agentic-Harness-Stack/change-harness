# Release artifact freeze (v0.2)

Status: current, **non-publishing** automation (2026-12-11). This page does not
authorize a tag, GitHub Release, registry push, Helm repository upload, or PyPI
publish. The release freeze in [release channels](release-channels.md) remains
in force.

The freeze answers one question for one commit: which v0.2 release artifacts
exist, what are their SHA-256 digests, and which expected artifacts are missing
or blocked? It never turns a missing artifact or unavailable tool into a
success.

## Entry points

| Entry point | Purpose |
|---|---|
| [`tools/artifact_freeze.py`](../../tools/artifact_freeze.py) | Build, collect, hash, inventory, and verify the freeze |
| [`artifact-freeze.yml`](../../.github/workflows/artifact-freeze.yml) | Manual GitHub Actions workflow that builds on native runners and uploads one freeze bundle |
| [`v0.2.md`](../releases/v0.2.md) | Release scope and gates the freeze supports |

## Expected artifacts

The freeze catalog covers:

- five Python wheels and five sdists: `change-harness`,
  `change-harness-control-plane`, `change-harness-signer`,
  `change-harness-publisher`, and `change-harness-merger`;
- the Windows portable ZIP and its `.sha256`;
- the Linux `.deb` and `.rpm`;
- `control-plane-image.tar` from `docker save` (local image, no registry push);
- the packaged control-plane Helm chart and the freeze values file;
- CycloneDX SBOMs for the image archive and the native artifacts when `syft`
  is available.

A complete freeze also contains:

| File | Meaning |
|---|---|
| `SHA256SUMS` | Sorted, relative-path SHA-256 entries for every file in the bundle |
| `freeze-manifest.json` | Schema, release label, commit, tool versions, artifact statuses, publishing flags |
| `freeze-manifest.json.sha256` | Digest of the manifest |
| `freeze-report.md` | Human-readable present/missing/blocked/skipped report |

`freeze-manifest.json` records `publishing.authorized`, `tag_created`,
`registry_pushed`, `pypi_published`, and `github_release_created` as `false`.
Those values are part of the evidence, not a substitute for review.

## Status semantics

| Status | Meaning |
|---|---|
| `present` | Exactly one file matched the expected artifact and its digest is in `SHA256SUMS` |
| `missing` | The expected artifact was not found |
| `blocked` | A required tool or input was unavailable, or the build command failed |
| `skipped` | The group was explicitly disabled for this run (`--skip-*`) |
| `ambiguous` | More than one file matched one expected artifact |

`summary.complete` is true only when every required artifact is `present`.
Missing, blocked, and ambiguous entries make it false. Explicitly skipped groups
are not required for that run, but remain visible in the report so a partial
freeze cannot be mistaken for a full one.

## Run in GitHub Actions

The workflow is manual only and has `contents: read`. It never receives a write
token, creates no tag, and uploads only a workflow artifact.

```bash
gh workflow run artifact-freeze.yml -f release=v0.2
gh run list --workflow artifact-freeze.yml --limit 3
gh run watch <run-id> --interval 20
gh run download <run-id> -n v0.2-artifact-freeze -D /tmp/change-harness-v0.2-freeze
```

Optional input `commit` freezes a specific full or short SHA; omit it to freeze
the dispatched ref. Every job checks out that same commit, and the final collect
job rejects a checkout that does not match the requested commit.

The workflow has six bounded jobs, including `preflight`:

1. `preflight` asserts the checkout is the requested commit and compiles the
   freeze tool.
2. `python-dist` builds the five distributions.
3. `native-linux` builds the `.deb` and `.rpm`.
4. `native-windows` builds the portable ZIP.
5. `container-helm` builds the image tar and packages the chart.
6. `freeze` collects all four outputs, generates SBOMs with pinned `syft`,
   writes the unified checksums/manifest/report, and fails closed with
   `--fail-on-incomplete`.

If Docker, Helm, or syft is absent, the corresponding manifest entry is
`blocked` with the reason. If a native runner fails, that artifact is `missing`
from the collected bundle instead of being invented.

## Run locally

```bash
python3 tools/artifact_freeze.py build \
  --release v0.2 --output dist/freeze/v0.2

# After collecting native artifacts into dist/freeze/v0.2/native:
python3 tools/artifact_freeze.py collect \
  --release v0.2 --output dist/freeze/v0.2 --fail-on-incomplete

sha256sum -c dist/freeze/v0.2/SHA256SUMS
python3 tools/artifact_freeze.py verify \
  --release v0.2 --output dist/freeze/v0.2 --require-complete
```

`make artifact-freeze` is the same local build with the default output. It
builds what the host supports; it does not fetch or fabricate native artifacts.

Useful options:

- `--skip-python`, `--skip-native`, `--skip-image`, `--skip-helm`,
  `--skip-sbom` narrow a local run and record the skipped groups.
- `--commit <sha>` requires the checkout to match and records the commit.
- `--allow-dirty` records a dirty worktree instead of refusing; CI never uses it.
- `--force` replaces a non-empty output directory.
- `--timeout <seconds>` bounds every build or scan command (default 900).
- `--syft <path>` names a specific syft binary.

## Non-publishing guarantees

The tool and workflow do not:

- create, move, or push a git tag;
- create or upload a GitHub Release;
- upload to PyPI or run a trusted-publishing action;
- log in to a container registry or push an image;
- push a Helm chart;
- sign an image, chart, or checksum for publication.

The image is built with a local tag and saved with `docker save`. The Helm chart
records that local tag in `chart/values.freeze.yaml`. Signing and registry
digests remain tag-time release steps and must be produced by the publishing
workflow after the freeze is accepted.

## Limitations

- The container image archive is a local `docker save` tar, not a registry
  digest. The freeze cannot prove what a registry would serve; that requires a
  pinned digest and the publishing workflow.
- The Windows ZIP and Linux packages must be produced on their native runners.
  A Linux-only machine reports them as missing unless they are collected under
  `native/`.
- `syft` records a dependency inventory, not a vulnerability verdict. OSV,
  gitleaks, and cosign jobs remain part of the public release workflow.
- SBOM content can differ between syft versions; record the version from
  `freeze-manifest.json` with the evidence.
- Artifact builds are not bit-for-bit reproducible across hosts. The freeze
  binds hashes to one build of one commit, not to a reproducible-build claim.
- macOS is covered by `platform-smoke.yml`, not by this freeze.
- GitHub keeps the workflow artifact for the repository's artifact/log
  retention window (currently 90 days); copy it to the release evidence store
  if it must outlive that window.
- A green freeze does not lift the release freeze, prove the v0.2 gates, or
  authorize a tag.

## Related

- [Release channels](release-channels.md)
- [Release setup and next-tag runbook](release-setup.md)
- [v0.2 release scope](../releases/v0.2.md)
- [Native packaging](../../deploy/native/README.md)
- [Offline bundle](../../deploy/offline/README.md)
