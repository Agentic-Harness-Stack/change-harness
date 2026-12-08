# Upstream registry

This directory is the machine-validated registry of third-party components the
repository consumes. It exists so an upstream version is a checked fact, not a
wish: a pin that CI cannot validate is not a pin.

| File | Purpose |
|---|---|
| `pins.yaml` | One entry per upstream: identity, seam, channel, status, version, provenance, owner, review dates. |
| `compatibility.json` | Tested version tuple per profile. Active pins must have a matching entry. |
| `upstream_check.py` | Fail-closed validator for both files. |

The contract is `spec/upstream.schema.json` (JSON Schema draft 2020-12). The
schema and the checker are kept in sync by
`tests/test_upstream_check.py::test_schema_contract_matches_checker`.

## Run it

```bash
make upstream-check
# or
python upstream/upstream_check.py
```

`--today YYYY-MM-DD` makes expiry and `last_verified` checks deterministic for
tests. The command exits `1` on any validation error and `2` when a file cannot
be read or parsed.

The checker lives under `upstream/` rather than `scripts/` on purpose:
`scripts/**` is a pinned C0 gate path (`GATE_SCRIPT_FILES` in
`scripts/check_trust_policy.py` plus `root/gates.lock`). Adding a new file there
requires a root-approved gate-lock regeneration, which is outside this
registry's scope. `upstream/` is already the C0 home of these documents.

## Channels, statuses, and required fields

* `channel`: `production`, `canary`, `experimental`.
* `status`: `active`, `pending`, `deprecated`, `experimental`.
* `production` requires `status: active`. A production `pending` pin fails.
* `canary` and `experimental` are explicit non-production states. They are
  allowed, but the checker reports the production fields they do not satisfy.
  Do not use them to hide a component that is actually in the trusted path
  without recording why in `notes`.

A production active pin requires:

| Field | `kind: binary` / `kind: git` | `kind: api` |
|---|---|---|
| `version`, `ref`, `license`, `owner`, `last_verified`, `expires` | required | required |
| `commit` (40 lowercase hex) | required | not applicable |
| `digest` (`sha256:` + 64 hex) | required | not applicable |

`kind: api` exists for date-based API versions such as
`X-GitHub-Api-Version: 2022-11-28`, which have no commit SHA or artifact
digest. The checker rejects `commit`/`digest` on an API pin, so the old fake
`commit: api-version` / `digest: api-version` values cannot return.

The checker also rejects placeholder or fake values (`pending`, `tbd`, `todo`,
`unknown`, `latest`, `main`, `api-version`, angle-bracket templates), duplicate
`id`s, unknown fields, malformed dates, expired pins, future `last_verified`
dates, and active pins with no matching compatibility entry.

`compatibility.json` is keyed by profile (`v0.1`). Each pin names a
`compatibility_key` (and optionally `compatibility_profile`); an active pin's
`version` must equal the compatibility value exactly. `not-yet-in-gate` is
allowed only as an explicit statement that a component is not wired, and it can
never satisfy an active pin.

## Current v0.1 registry

| Upstream | Seam | Channel | Version | Notes |
|---|---|---|---|---|
| `sigstore-cosign` | DSSE/bundle verification | `production` | `3.1.6` | Release tag, verified tag commit, and linux-amd64 SHA-256 are pinned. `v3.1.6` fixes GHSA-m887-h3mp-ww97, GHSA-vv3j-mww7-7h5p, GHSA-2x42-5f92-cm4x, GHSA-8984-84r5-8mvx; `v3.1.4` was affected (<=3.1.5). |
| `github-rest-api` | Merge/check API version | `production` | `2022-11-28` | Date-based `X-GitHub-Api-Version` sent by `scripts/bootstrap.py`. API versions are immutable identifiers, so `kind: api` applies. |
| `open-policy-agent-opa` | Policy-engine shadow | `experimental` | `1.23.0` | Shadow only: `tools/opa_shadow.py` runs the parity corpus. The Python classifier remains the authority; promote only with a signed bundle, rollback, and the authority switch. |
| `anchore-syft` | SBOM generation | `experimental` | `1.57.2` | Evidence only: `tools/supply_chain_audit.py` writes a CycloneDX SBOM in CI. |
| `google-osv-scanner` | Vulnerability scan | `experimental` | `2.7.1` | Evidence only: consumes the Syft SBOM and gates high/critical CVEs in CI. |
| `open-policy-agent-conftest` | Policy test harness | `experimental` | `0.71.1` | CI smoke: C0 fixture must deny, R0 fixture must pass. |
| `in-toto-statement` | Statement format | `experimental` | `3.1.0` | Format reference; the in-tree wrapper remains our code. |
| `in-toto-attestation` | Predicate format | `experimental` | `1.2.0` | Format reference; the in-tree wrapper remains our code. |
| `rhysd-actionlint` | Workflow lint | `experimental` | `1.7.12` | CI review-security only. |
| `gitleaks-gitleaks` | Secret scan | `experimental` | `8.30.1` | CI review-security only. |
| `zizmorcore-zizmor` | Workflow security | `experimental` | `1.33.1` | CI advisory via zizmor-action. |
| `github-attest-build-provenance` | GitHub-native attestation | `experimental` | `4.2.2` | Flag-gated SBOM provenance (`vars.ENABLE_ATTESTATIONS`); not the admission authority. |
| `ossf-scorecard-action` | Supply-chain posture | `experimental` | `2.6.0` | Weekly private-repo SARIF artifact; `publish_results: false`, not an authority. |
| `step-security-harden-runner` | Runner egress audit | `experimental` | `2.24.0` | `review-security` audit mode only; not an authority. |
| `ctrf-spec` | Test report format | `experimental` | `0.3.0` | Format helper: validate CTRF and convert JUnit XML; not a gate authority. |

Unused upstreams from the earlier draft (`gh-aw`, `in-toto/attestation`,
`github/docs` merge queue) are not v0.1 gate pins. `open-policy-agent/opa` now
has an experimental shadow pin; add the others only when the corresponding seam
is wired, and never re-add a `pending` placeholder.

## Updating a pin

1. Change `version`/`ref` and the provenance fields in `pins.yaml`.
2. Update the matching key in `compatibility.json`.
3. Run `make upstream-check`.
4. Keep `notes` honest about what is verified and what is not.
5. Request root review. `upstream/**`, `spec/**`, and `.github/workflows/ci.yml`
   are C0 paths. This change wires `upstream-check` into CI, which is a C0 edit
   and needs the documented root approval path; the checker itself adds no
   secrets and performs no network access.
