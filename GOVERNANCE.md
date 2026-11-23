# Governance

Change Harness is pre-1.0 and experimental. This document describes how
decisions are made today, not an aspirational multi-maintainer structure.

## Current model

The project has a single maintainer, listed in [MAINTAINERS.md](MAINTAINERS.md).
The maintainer holds repository administration and the offline root principal
used for C0 trust decisions. This is a deliberate simplification for the preview
phase and a known bus-factor risk; see [Continuity](#continuity).

## Roles

- **Contributor**: anyone who reports an issue, proposes a change, or reviews
  work. Contributors follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and
  [CONTRIBUTING.md](CONTRIBUTING.md).
- **Maintainer**: merges changes, cuts releases, handles security reports and
  conduct enforcement, and approves C0/root decisions. The current maintainer is
  also the repository administrator and release manager.

## Decision making

- **Routine changes** use lazy consensus on the issue or pull request. If
  consensus is not reached, the maintainer decides and records the rationale in
  the pull request.
- **C0 changes** (gate code, workflows, policy, schemas, root material, agent
  permissions, and other paths named in `.github/CODEOWNERS`) require the root
  principal. They fail closed by default and are not approved by an agent, an
  LLM review, a label, or a check name alone.
- **Security reports** are handled privately under [SECURITY.md](SECURITY.md).
  Do not put vulnerability details in a public issue or pull request.
- **Conduct reports** are handled privately under
  [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- **Changes to this document or to `MAINTAINERS.md`** require approval from the
  current maintainer.

## Review and merge

Changes land through pull requests with CI passing and DCO sign-off. The
maintainer may merge small documentation and community files after CI; C0
changes follow the documented root path. The root bypass is break-glass, not a
routine review shortcut.

## Releases

The maintainer tags releases as `vMAJOR.MINOR.PATCH` with optional `-preview.N`
suffixes, updates [CHANGELOG.md](CHANGELOG.md), and records significant preview
scope in `docs/releases/`. The Python package version may lag the preview tag
until the first non-preview release; the tag and changelog entry are the release
record.

## Becoming a maintainer

There is no fixed contribution count. A contributor may be invited after
sustained, high-quality work and demonstrated judgment around the security
boundary, including reviews, triage, and release work. Adding a maintainer
requires the current maintainer's explicit approval and a pull request that
updates `MAINTAINERS.md` and, when ownership changes, `.github/CODEOWNERS`.

## Inactive maintainers and removal

- A maintainer inactive for six months may be moved to emeritus after contact.
- A maintainer may step down at any time.
- Access may be removed immediately for a Code of Conduct violation, secret or
  PII exposure, repeated bypass of the C0 process, or other loss of trust.
- Removal is recorded by pull request; repository and root credentials are
  revoked or rotated separately.

## Continuity

The project currently has no automatic succession. If the maintainer becomes
unavailable, the repository remains as published, but no C0 change should merge
until a successor is recorded in `MAINTAINERS.md` and, for C0 ownership, in
`.github/CODEOWNERS` and the root trust policy. The successor must be able to
hold or rotate the root key; a successor without that capability cannot approve
C0 changes.

## Amendments

Amendments are proposed by pull request. The current maintainer approves them,
and material changes are noted in `CHANGELOG.md`.
