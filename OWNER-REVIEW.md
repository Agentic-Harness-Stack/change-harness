# Owner review: C0 patch on top of PR #718

Status: **prepared, not approved.** Do not merge this branch until the repository
owner explicitly approves it. This note records the C0 work and the decisions the
owner must make; it is not an approval and does not claim one.

Branch `impl/owner-c0` is rebased onto `main` at commit `1b94970`
(`refactor: final-state layout foundation (part 1)`, the squash merge of PR #718)
so the C0 patch applies to the current base. The only conflict was
`root/gates.lock`; both pins were recomputed on this rebased tree, not copied
from the pre-rebase side.

## C0 changes in this patch

- `root/self-hosted.json`: onboarding pointer fixed to
  `docs/operations/start/consumer-root.md`.
- `root/trustees.yaml`: ceremony pointer fixed to
  `docs/operations/root/root-ceremony.md`.
- `.github/workflows/change-harness-enforce.yml` and
  `.github/workflows/verdict.yml`: pinned R1 canary references fixed to
  `docs/operations/r1/r1-canary.md`.
- `src/change_harness/root/establishment_records.py` and
  `src/change_harness/root/pin_lines.py`: `AUDITED_ESTABLISHMENT_REFS` and
  `AUDITED_PIN_LINES` emptied; the rescue/establishment code is retained.
- `establishments/Agentic-Harness-Stack__Zeren.json` and
  `establishments/Agentic-Harness-Stack__Zeren.pin.json`: deleted (v0.1
  quarantine).
- `establishments/README.md`, `docs/operations/root/root-limitations.md`,
  `docs/operations/root/root-adoption.md`, and `docs/operations/README.md`:
  quarantine and v0.1 limitation banners.
- `root/gates.lock`: `gate_scripts_digest` and `gate_workflows_digest`
  recomputed on this tree.

## Required owner decisions

- **Explicit owner approval is required.** The changes touch `root/**` and
  `.github/workflows/**`, and the pinned files are C0 by composition because
  `root/gates.lock` moves with them.
- **#672 is not applied.** The required verdict/root-approval check is absent
  from the `main protection` ruleset; #672 was closed without applying it, so
  C0 enforcement here is advisory.
- **Root status: no active root key.** ADR 0037's no-root bootstrap is current.
  No root approval signature accompanies this patch, and none can be produced
  by this repository today.
- **Establishments quarantine.** Deleting the Zeren records and emptying both
  audited sets is the ADR 0040 quarantine action. The code stays shipped but is
  not a v0.1 authority path.

## Focused validation run for this patch

- `python3 -m unittest tests.test_doctor` (includes real-tree doctor/path checks)
- focused trust, pin, and establishment tests
- `python3 tools/live_pins.py --root . --json`
- `python3 tools/check_trust_policy.py --root-dir . --policy root/trust-policy.json --gates root/gates.lock --trustees root/trustees.yaml --evidence-pub root/trusted-evidence.pub --permit-pub root/trusted-permit.pub`
- `git diff --check`

Passing these checks is evidence that the patch is prepared, not owner approval.
