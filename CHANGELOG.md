# Changelog

All notable changes to Change Harness are recorded here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and release tags follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) with preview suffixes.

## [Unreleased]

### Added

- Contributor Covenant 2.1 code of conduct with a private enforcement path.
- `GOVERNANCE.md` describing the solo-maintainer model, C0 decisions, releases,
  succession, and amendments.
- `MAINTAINERS.md` listing the current maintainer, root principal, and contact
  paths.
- GitHub issue forms for bug reports and feature requests that ask for expected
  behavior, actual behavior, reproduction, version/commit, and logs.
- Dependabot configuration for weekly Python (`pip`) and GitHub Actions updates.

### Security

- Issue forms warn reporters not to publish vulnerability details and direct
  security-sensitive reports to the private process in `SECURITY.md`.

## [0.1.0-preview.5] - 2026-11-23

Latest preview of the v0.1 trusted-verifier series (`v0.1.0-preview.1` through
`v0.1.0-preview.5`). Scope, verification evidence, and red-mode warnings are in
[docs/releases/v0.1.md](docs/releases/v0.1.md).

### Added

- GitHub App-owned required `change-harness/verdict` check.
- Split trusted verifier with exact-head binding.
- Cosign-signed evidence and permit, plus a signed verdict report verified before
  merge.
- Separate merger identity with write access and no check authority.
- C0 fail-closed handling with a solo offline root break-glass path.
- Policy shadow report artifact for advisory risk classification.
- Schema, verifier, report, ledger, and runtime tests with CI.

### Security

- C0 changes fail closed; an agent, model, label, or check name is not approval.
- Evidence and permits are bound to the exact tree and consumed once.

[Unreleased]: https://github.com/Agentic-Harness-Stack/change-harness/compare/v0.1.0-preview.5...HEAD
[0.1.0-preview.5]: https://github.com/Agentic-Harness-Stack/change-harness/compare/v0.1.0-preview.4...v0.1.0-preview.5
