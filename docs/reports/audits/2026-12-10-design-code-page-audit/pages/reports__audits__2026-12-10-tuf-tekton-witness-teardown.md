# Structural audit: docs/reports/audits/2026-12-10-tuf-tekton-witness-teardown.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research (point-in-time teardown report)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; ADR 0046-0048 statuses checked; external source
versions/commits/licenses treated as report-stated point-in-time evidence.

Labeling: **correct and explicit**. L3-4 says "Status: point-in-time research for
ADR 0046-0048. Sources were cloned and read; local trials are recorded below. No
product code changed." The report does not present its borrow/avoid conclusions
as approved dependencies or implemented capability.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Status: point-in-time research for ADR 0046-0048. Sources were cloned and read; local trials are recorded below. No product code changed." (L3-4) | lifecycle/status | research snapshot | ADR 0046/0047/0048 exist and are Proposed/none in the ADR registry. | verified | Correctly paired with target ADRs, not an approval. |
| C02 | Source table: TUF spec v1.0.37/`e2bc7d8`; python-tuf v7.0.1/`e7cfe11`; Tekton Chains v0.30.0/`e9cd81a1`; Witness v0.12.0/`1eaafd5`; licenses and trial depth (L6-16). | evidence/provenance | point-in-time | External repositories/commits; not reproducible from this repo. The report states the environment and trial limits. | report-stated | Acceptable for a research teardown; not current dependency claims. |
| C03 | TUF model: four top-level roles, thresholds, root metadata version/expiry/rotation, revocation by key removal, version/snapshot/timestamp freshness; local `basic_repo.py` confirms two-sided rotation (L18-65). | design/evidence | research | python-tuf trial recorded; freeze/rollback not exercised end to end (L63-65). | verified as report record | Limitation stated. |
| C04 | Borrow the root-metadata model; do not claim TUF snapshot/targets/consistent-snapshot protection; do not adopt TUF as a v0.1 runtime dependency; future adoption needs pin/license/conformance (L67-79). | recommendation/scope | target recommendation | Aligns with ADR 0046's "TUF is a model, not a dependency" and the external-design register's TUF BORROW_CONCEPT row. | verified | No runtime dependency approved. |
| C05 | Tekton Chains: observer model, SLSA v1 buildDefinition/runDetails, precise digests, signing/storage ports; code/CRD/docs read only; not deployed because Kubernetes/kind/kubectl were unavailable (L81-124). | design/evidence | research | Report's stated trial; no deployment. | verified as report record | Limitation stated. |
| C06 | Witness: attestation collection, DSSE, signed policy, functionary mapping, artifact consistency, Rego deny, expiry; local run/verify plus tamper and expired-policy negatives; keyless/SPIFFE/Archivista not exercised (L126-184). | design/evidence | research | Report's stated trial and limits. | verified as report record | Limitation stated. |
| C07 | Cross-cutting: root is a metadata lifecycle; verifier provenance is the missing self-proof; evidence collection needs a signed policy; none of the three is a merge-authorization layer (L186-198). | conclusion/scope | research | Recommendations align with ADR 0046-0048 target designs; no claim of implementation. | verified as research | Correctly not a merge-authority claim. |
| C08 | Limits: Tekton not deployed; TUF freeze/rollback and consistent-snapshot client behavior not exercised; Witness keyless/SPIFFE/timestamp/Archivista not exercised; no runtime dependency approved; future adoption needs pin/license/conformance/fallback (L200-208). | limitation/non-claim | explicit | Page's own limits; consistent with external-design register rules. | verified | Model limit statement. |

## Structural findings

- The point-in-time status is explicit and the report does not overclaim:
  unexercised paths are listed, Tekton was not deployed, and no runtime
  dependency is approved.
- The report is correctly scoped to ADR 0046-0048, all of which are Proposed
  target ADRs. It supports the designs as research input, not as accepted
  authority.
- External versions/commits and trials cannot be reproduced from this repository.
  That is expected for a teardown; the page states the method and limits rather
  than presenting them as repo status.
- No broken links or missing ADR dependencies.

## Dependencies

- ADR 0046, 0047, and 0048 exist and are Proposed/none.
- External sources (TUF, python-tuf, Tekton Chains, Witness) are not repository
  dependencies and are not claimed as such.
- No broken Markdown links.

## Disposition

**keep-labeled.** The report is correctly labeled point-in-time research and its
borrow/avoid conclusions are explicitly not an approval of a runtime dependency.
No label change is needed.
