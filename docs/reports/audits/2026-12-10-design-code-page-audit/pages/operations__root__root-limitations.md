# Page audit: docs/operations/root/root-limitations.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current
Audit state: code-verified
Doc reader: kilo (batch3-doc-3)
Code verifier: Kilo (batch3-verify-6, independent)

## Verification basis

- Read: `docs/operations/root/root-limitations.md`, `docs/adr/0010-managed-root-and-reviewer-connectors.md`, `docs/adr/0028-root-recovery.md`, `docs/adr/0037-no-root-reference-bootstrap.md`, `docs/adr/0040-v0-1-authority-decisions.md`, `docs/adr/0042-final-state-authority-and-rollout.md`, `docs/adr/README.md`, `docs/adr/status.json`, `docs/operations/root/root-adoption.md`, `src/change_harness/root/establishment_records.py`, `src/change_harness/root/pin_lines.py`, `src/change_harness/root/root_custody.py`, `src/change_harness/root/root_establishment.py`, `root/trustees.yaml`, `root/trustees.public.pem`, `root/self-hosted.json`, `pyproject.toml`, `scripts/check_trust_policy.py`.
- Live checks (read-only, 2026-12-10): `git ls-files 'root/*.pem'` returns only `root/trustees.public.pem`; `git ls-files` finds no tracked `.key`, `.enc`, `.p12`, `.pfx`, or path containing `private`; `establishments/` does not exist. Relevant files are unchanged between base and HEAD (`c632d80`).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: current v0.1 limitation; owner-only recovery." L3 | status/authority | current | `docs/adr/0037-no-root-reference-bootstrap.md:3-6,20-24` records the owner-only no-root bootstrap; `docs/adr/0040-v0-1-authority-decisions.md:53-67` keeps the no-root preview and the owner-only decisions; `root/self-hosted.json` marks this tree as the self-hosted deployment root. | verified | "Owner-only" is the bootstrap/owner exception in ADR 0037, not an automatic recovery path. |
| C2 | "The reference repository has no active root key." L5 | status | current | `docs/adr/0037...:11-13` says the reference repo "currently has no active root private key"; no private key is tracked (`git ls-files` above). The public trustee key, trust policy/bundle, and gates lock exist; "active root key" here means the private signing key, not the public artifacts. | verified | Public root artifacts exist; the private signing was never provisioned for this repository. |
| C3 | "Lost-root recovery, genesis, and establishment are deferred/withdrawn in v0.1." L6 | behavior/status | current | `docs/adr/0040...:60-67` defers/withdraws ADR 0010, 0028, 0029, 0031, 0033, 0034; `docs/adr/0028-root-recovery.md:3` is "Deferred/Experimental by ADR 0040"; the ADR index records 0010 Withdrawn and 0028-0034 Deferred (`docs/adr/README.md:40,54-61`). | verified | Deferred/withdrawn statuses match the ADR index. |
| C4 | "There is no managed root custody and no automatic recovery path." L7 | capability/status | current | ADR 0010 (the managed-root proposal) is Withdrawn (`docs/adr/README.md:40`); ADR 0042:55-59 says no managed root/service-held key/OS-keychain boundary and root loss is re-onboard. The local custody module exists but is local primitives (`src/change_harness/root/root_custody.py:1-11`: encrypted file, optional OS keychain, memory for tests), not a managed custody service. Recovery code is quarantined by empty audited sets (C6/C7). | verified | Local `ch root keygen` custody exists; "managed root custody" in the page means the withdrawn managed/hosted product, not local key generation. |
| C5 | "A lost root requires re-onboarding under a new deployment root; do not treat an establishment record as authority in v0.1." L8-9 | behavior/authority | current | `docs/adr/0042...:55-59`: "root loss is re-onboard, not auto-recovery"; `docs/adr/0040...:60-67` keeps establishment deferred; `docs/operations/root/root-adoption.md:1-3` says lost-root establishment is "Deferred and quarantined in v0.1: ... not an admitted authority path. No record is audited". | verified | Re-onboarding is the current authority; the establishment record is not. |
| C6 | "No establishment or pin-line record is audited in v0.1. The former LegacyPilot records were removed and the audited sets are empty" L10-11 | status/schema | current | `src/change_harness/root/establishment_records.py:87-90`: `AUDITED_ESTABLISHMENT_REFS = frozenset()`; "v0.1 quarantine (ADR 0040): no record is audited. The real LegacyPilot records were removed from establishments/ and this set was emptied with them". `src/change_harness/root/pin_lines.py:102-105` says the same for `AUDITED_PIN_LINES`. `establishments/` is absent. | verified | Both audited sets are empty and the record directory is gone. |
| C7 | "the rescue code remains shipped but is quarantined, not an accepted authority path." L11-12 | status/authority | current | The rescue/establishment modules remain in the tree and are pinned (`scripts/check_trust_policy.py:50-63,215,342-348`); the code comments call this the "v0.1 quarantine (ADR 0040)" and the empty audited sets grant no authority (`establishment_records.py:87-90`; `pin_lines.py:102-105`). Packaging includes `change_harness*` (`pyproject.toml:70-72`). | verified | The authority half is true; ADR 0040's "quarantine (no release, no root claim)" release half is not met — the modules still ship in the wheel and are pinned. See Findings. |
| C8 | "See ADR 0037, ADR 0040, and ADR 0042." L14 | path | current | `docs/adr/0037-no-root-reference-bootstrap.md`, `docs/adr/0040-v0-1-authority-decisions.md`, and `docs/adr/0042-final-state-authority-and-rollout.md` all exist. | verified | All three referenced ADRs exist. |

## Findings

- `C2`: "no active root key" is true for the private signing half, not for the public root material. `root/trustees.public.pem`, `root/trust-policy.json`, and `root/trust-policy.bundle` are present, and the self-hosted marker marks this tree as a deployment root (`root/self-hosted.json`). The sentence reads correctly only if "active root key" means the private key; a reader could mistake the public bundle for activity.
- `C4`: the phrase "no managed root custody" is correct for the withdrawn ADR 0010 managed/hosted product, but local custody primitives and the `ch root keygen` CLI do exist (`src/change_harness/root/root_custody.py:1-11`; ADR 0042:55-59 keeps "no OS-keychain-as-boundary"). The page should say "no managed root custody service" if that distinction is intended.
- `C7` (implementation gap, not a page contradiction): ADR 0040:60-63 says deferred code "must be quarantined (no release, no root claim) or deleted", and follow-up 4 at `:128-129` says "Rescue code: quarantine/delete ...". The code has no authority (`AUDITED_* = frozenset()`), but it is not release-quarantined: `pyproject.toml:70-72` includes `change_harness*`, so `root_establishment`, `establishment_records`, `pin_lines`, and `root_custody` ship in the wheel, and `scripts/check_trust_policy.py:53-63,215,342-348` pins them. The page's "remains shipped but is quarantined" is accurate for the authority path and inaccurate if "quarantined" is read with ADR 0040's "no release" definition.
- `C1`/`C5`: ADR 0037's owner bootstrap is the only current recovery-like path; it is a bootstrap exception, not an automatic recovery mechanism. No code path independently admits a lost-root recovery in v0.1.
- Target claims: none on this page; it is a current limitation record.
- No contradictions were found in the page's stated v0.1 limitations. The only implementation gap is the release-quarantine wording in C7.

## Proposed disposition

- `drift_type`: none
- `design_disposition`: keep-current
- `repair_target`: none
- `owner_decision`: no
- Next action: the owner may either complete ADR 0040's quarantine (stop shipping/pinning the rescue modules) or clarify that "quarantined" means no authority, not no release. Optionally tighten C2/C4 wording to say "private signing key" and "managed custody service".
