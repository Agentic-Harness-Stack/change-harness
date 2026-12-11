# Promotion checklist

Run the local promotion gate before proposing an adopter rollout; CI runs the same target:

```bash
make promotion-check
```

It checks:

- OSS P0 integration gaps are zero (`tools/integration_readiness.py --fail-on-p0`);
- `root/gates.lock` is live/target-current (`tools/live_pins.py`); `upstream/pins.yaml` is upstream pin metadata, not the live pin source;
- the upstream registry schema/license/expiry is valid (`upstream/upstream_check.py`);
- workflow boundaries and privileged-trigger rules (`scripts/check_workflow_boundaries.py`);
- root trust policy, gate scripts, and gate workflows (`scripts/check_trust_policy.py`);
- docs layout/integrity, encoding baseline, and plan references.

It is **not** the full promotion proof:

- `make test` (Python 3.12, modern `git`, `jq`) is required separately.
- CI's `review-security` job covers actionlint, gitleaks, zizmor advisory, OPA shadow/tests/bundle parity, Regal, Conftest, and SBOM/CVE/license.
- Root-signed OPA bundle/seat registry, online transparency, merge-queue required-check/auto-revert, and private-repo attestation/dependency-review decisions remain external blockers.

See [`docs/reports/audits/2026-12-08-overnight-readiness.md`](../../reports/audits/2026-12-08-overnight-readiness.md) and
[`docs/operations/root/root-handoff.md`](../root/root-handoff.md).
