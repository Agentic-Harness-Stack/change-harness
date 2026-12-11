# Page audit: docs/adr/0012-cli-c0-boundary.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (superseded)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the supersession label against `docs/adr/README.md`, `docs/adr/status.json`, and ADR 0036.
- Checked the referenced policy and script paths at base.
- Did not audit the historical C0/R2 implementation against the 2026-11-28 tree.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: Superseded by ADR 0036 (2026-12-08). The CLI boundary analysis below remains historical context" (L3-L5) | lifecycle/status | historical | `docs/adr/status.json` marks 0012 `Superseded`, `superseded_by: ["0036"]`; `docs/adr/README.md` says Superseded by ADR 0036; ADR 0036 is Accepted. | verified | Banner explicitly prevents current-guidance reading. |
| C2 | "C0 is now the minimal trust base, and the enforcement modules are R2 but pinned in `GATE_SCRIPT_FILES`." (L4-L5) | classification/current-at-supersession | historical | `policies/change-harness.policy.json` has `c0` only for `.github/workflows/**`, `root/**`, `spec/**`; `verification/verify.py`, `verification/signature.py`, and `policy/policy.py` are in `r2`; `scripts/check_trust_policy.py` pins them in `GATE_SCRIPT_FILES`. | verified | Accurate current context at the supersession point. |
| C3 | "Related: ADR 0004 ..., `policies/change-harness.policy.json`, `scripts/check_trust_policy.py`" (L7) | dependency | historical | ADR 0004 exists; both paths exist at base. The ADR reference is plain text rather than a Markdown link. | verified | Link hygiene only; no broken path. |
| C4 | "The policy file does not currently describe that split. Its `c0` list contains **every** module under `src/change_harness/` ..." (L17-L20) | current-at-writing | historical | At base the policy has a three-glob `c0` tier and a 154-entry `r2` tier, so this is not current. The page banner identifies the body as historical context from 2026-11-28. | verified | Present-tense "currently" is stale if read outside the banner; the banner controls interpretation. |
| C5 | "**`default_risk` stays `C0`.** An unrouted path still fails closed. This ADR narrows what counts as a known-ordinary file; it does not claim autonomy." (L53-L54) | authority/process | historical decision | `policies/change-harness.policy.json` still has `default_risk: C0`; ADR 0040 retains the default-C0 backstop. | verified | Decision intent remains visible in the current policy. |
| C6 | "The policy fix must land as a C0 change with root approval. Until then, a branch that adds a module keeps failing `gate-scripts-extra` ..." (L67-L69) | process/timing | historical | This describes the pre-supersession transition; ADR 0019 is the later registration decision and is itself superseded. | not-applicable | Historical consequence, not current guidance. |

## Findings

- `C1`: supersession is explicit in the page, the ADR index, and `status.json`; no reader can mistake this for current authority.
- `C2`: the short "now" statement in the banner is accurate for the current policy shape, even though the body below is about the earlier two-allowlist problem.
- `C4`: the body uses present tense for a 2026-11-28 state. The explicit historical banner is sufficient, but a dated "historical text" marker at the Context heading would remove the remaining ambiguity.
- `C3`: no broken dependencies. ADR 0004 and ADR 0036 exist; the related ADRs are not clickable, which is a navigation gap only.
- No target claim is presented as implemented. The page retains decision value as the record of why the CLI boundary was reclassified.

## Proposed disposition

- `drift_type`: none (historical/superseded record; only present-tense aging).
- `design_disposition`: keep-labeled
- `repair_target`: none
- `owner_decision`: no
- Next action: none. If the page is revised, add an explicit "body as of 2026-11-28" line and link ADR 0004/0036; do not rewrite the historical analysis.
