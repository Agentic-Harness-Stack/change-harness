# Launch gates

This page turns the target-state [README](../../../README.md) into an executable
launch checklist. A README claim is not a promise until its gate is verified.

Last updated: 2026-12-09.

Status values: `verified` · `partial` · `in progress` · `open` · `blocked`.
Owner is a role, not a person. Current implementation narrative stays in
[program status](../../program-status.md); this page owns the launch decision.

## How to use

- Every material target-state claim in [README](../../../README.md) and
  [README.zh-CN](../../../README.zh-CN.md) maps to a gate below; known coverage
  gaps are listed at the end.
- `open`, `partial`, or `in progress` means the repository does not open yet.
- At launch, every **P0** gate must be `verified`. Every **P1** gate must be
  `verified` or explicitly removed from the README in the launch review.
- Add evidence links when a gate closes. Do not edit `program-status.md` from
  this page; link to it.

## A. Trust substrate (P0)

| ID | README claim | Gate | Evidence | Owner | Status |
| --- | --- | --- | --- | --- | --- |
| **G-01** | Gate code, policy material, and declared build inputs are pinned; executable hooks and lockfiles are a known gap | `root/gates.lock` parses; `check_trust_policy.py` returns `ok: true`; `ch doctor` FAILs on a broken anchor | CI log + command output | Gate owner | partial — 2026-12-09: lock parses and trust check is `ok: true`; `ch doctor` fail-closed test still open |
| **G-02** | The gate computes the class from the real diff and policy | `policies/*.policy.json` and `root/authority.yaml` agree on autonomy/ceiling, or a documented precedence exists; `ch observe` matches the deployment mode | test + operator note | Policy/root | open — R3-unrestricted vs R0-only |
| **G-03** | C0: only the root can authorize | A real consumer deployment completes a C0 change through RootApproval; approval bundle + ledger replay | decision bundle | Root custodian | open — implemented, not exercised |
| **G-04** | Adjudicator cannot merge; merger cannot issue a verdict | Author cannot review/merge; fixer cannot review own fix; verifier/adjudicator/merger are distinct | policy + tests | Admission | open — `authority.yaml` says NOT ENFORCED |
| **G-05** | R1–R3 with reviewer quorum | Live root-signed seat registry + per-agent keys; quorum consumes it | registry + tests | Gate/security | open — D-02 |
| **G-06** | Permit binds base, head, result tree, evidence, policy, expiry | Candidate-tree queue, atomic pre-merge check, post-merge mismatch handling, auto-revert | gate tests + queue drill | Gate | open — D-06 |
| **G-07** | Signed, hash-chained ledger | Report signing key, signed ledger events, issued-time `ledger_seq`, chain verification | signed event + verifier | Security/gate | open — D-07 |
| **G-08** | Revocation, freeze, budget stay under deployment-owner control | C0 grant/approval/revocation/freeze execution; runbook drills | drill report | Root/security | open — D-08 |
| **G-09** | Root/adjudicator/merger/evidence/permit keys live outside the agent environment | Custody attestation; rotation, recovery, and revocation drills | custody report | Security/ops | open — D-13 |
| **G-10** | Explicit threat boundary | Published threat model: assets, trust boundaries, attacker capabilities, out-of-scope items, test mapping | doc + external review | Security | partial — RFC control table only |

## B. Day-one product (P0)

| ID | README claim | Gate | Evidence | Owner | Status |
| --- | --- | --- | --- | --- | --- |
| **G-12** | GitHub is supported from day one | R0 auto-merge; R1–R3 rejection; C0 root path; App-owned required check; conformance suite | CI + decision bundle | Forge/GitHub | partial — R0 verified; C0 unexercised |
| **G-13** | GitLab is supported from day one | MR webhook → verdict → protected branch/merge train; external status check fallback; conformance suite | E2E test | Forge/GitLab | partial |
| **G-14** | Gerrit is supported from day one | Patchset event → `Verified`/submit requirement; authenticity model; conformance suite | E2E test | Forge/Gerrit | partial — 2026-12-21: private Gitweb/remote/.gitreview parsing, read-only preflight (`ch gerrit preflight` with checker UUID and local UI endpoint/button), read-only Forge, `/a` review and Checks paths, XSSI/CA handling, lifecycle events/store/reconciler, authenticated `GerritPollingWorker` gate/publish library for capability-proven Checks or Verified with write-after-read verification/topic/relation/stale-base guards, supervised signal-handled worker process entrypoint with strict SSH stream-events source, manual UI guidance, fail-closed mapping, gateway token, offline sandbox, and Jenkinsfile template exist (ADR 0055); live/private signed-evidence CI and Phase B merger remain |
| **G-15** | Self-hosted and managed are day-one | Multi-tenant auth, credential custody, host provisioning, observability, SLA, backup/restore, incident response | production runbook + drill | Control plane | open — single-tenant skeleton |
| **G-16** | See it work in 60 seconds | Zero-credential `ch demo`: allow, C0 block, tamper, replay; CI smoke | recording + CI | DevRel/CLI | open |
| **G-17** | `pipx install change-harness` | PyPI/pipx/uvx/Docker; signed wheel/sdist + SBOM; version/tag/changelog aligned | release artifacts | Release | open |
| **G-18** | `ch onboard` works across forges | Consumer checkout; adapter-specific setup; App/root ceremony; cross-platform root kit | E2E onboarding | DevRel/onboarding | partial |
| **G-19** | Public demo repository and replayable receipt | One allowed change + one C0 block + replay refusal; linked from README | public repo + links | DevRel | open |

## C. Proof and distribution (P0/P1)

| ID | README claim | Gate | Evidence | Owner | Status |
| --- | --- | --- | --- | --- | --- |
| **G-20** | Trustworthy trust product | External security review or pen test; remediation + retest | report | Security | open |
| **G-21** | Ship at agent speed | p50/p95 decision latency, cost per change, false allow/deny, C0 incidence | benchmark page | Perf/analytics | open |
| **G-22** | Built with design partners | 2–3 named design partners; case study; quotes | adopter page | DevRel | open |
| **G-23** | README proof assets | Demo GIF, UI screenshots, architecture SVG, social card/OG, CI/release badges | assets | DevRel | partial — Mermaid only |
| **G-24** | Community | Discussions, SUPPORT, labels, 10 good first issues, contributor ladder, co-maintainers, security response SLA | public links | Maintainers | partial — core files exist |
| **G-25** | First-run experience | 3–5 external teams run README/quickstart; time-to-demo and objections recorded | rehearsal report | DevRel | open |

## D. P1 hardening, truth, and process (P1)

| ID | README claim | Gate | Evidence | Owner | Status |
| --- | --- | --- | --- | --- | --- |
| **G-11** | Hidden tests are trusted | Hidden tests run outside the head Python process | test harness | Gate/security | open — D-15 (P1) |
| **G-26** | Program status is authoritative | Current HEAD, test count, open findings, launch readiness; one source of truth | doc | Docs | in progress — branch `docs/consistency-sweep` |
| **G-27** | README structure is stable | `tests/contract/docs/test_readme_contract.py` green | CI | Docs | verified — merged in #702 (bdb7d18) |
| **G-28** | Docs match the target state | `role-contract`, `roadmap`, `authority.yaml`, `CHANGELOG` agree; no stale claims | docs review | Docs | open |
| **G-29** | Enforced contribution process | PR + required checks, or documented owner bypass; no direct `main` pushes | ruleset | Maintainers | open — README pushes bypassed |
| **G-30** | Repeatable releases | Release workflow, two-week cadence, co-maintainers, signed artifacts | release page | Release | open |

## Known coverage gaps

These README promises do not yet have a dedicated gate. Add a gate or remove the
claim before launch:

- Read-only command guarantees (`ch doctor`, `ch observe`, `ch why`, `ch ui`).
- Cross-forge parity of permit, ledger, and root semantics.
- Effective C0 map: `PYTHONPATH=src python3 tests/contract/authority/c0_effective_map.py --check` (read-only; hidden C0 and pin gaps are visible).
- Current C0-by-composition for pinned gate/policy/scripts/tools inputs. The canonical target treats pins as integrity and separates C0-Critical from C0-Scoped; `services/`, `deploy/`, `templates/`, and `examples/` are explicitly tiered R3/R2 and removed from the service/template pin set.
- Admission import closure: `evidence/__init__.py`, `evidence/intoto.py`,
  `evidence/junit.py`, and the review/hosts closure reached by
  `check_admission_inputs.py` are R2 and outside the pin set; the closure test
  misses parent package initializers and aliases.
- Self-referential pin check: the required PR job runs the checker from the PR
  tree; the live ruleset does not require the App-owned verdict or root approval.
- Executable hooks (`conftest.py`, `.pth`, `setup.py`, `sitecustomize`/`usercustomize`) and dependency lockfiles are R2 and not currently pinned; pin or explicitly tier them before launch.
- “PR code cannot sign evidence” adversarial test.
- Ledger retention, restore, and replay drills.
- Author-agnostic admission / no-lock-in.
- Managed tenant isolation and the managed threat model.
- Quorum independence (distinct vendor/model/framework).
- API and remote console.

## Verification commands

```bash
# Trust anchors (must pass at launch)
python3 scripts/check_trust_policy.py --root-dir . \
  --policy root/trust-policy.json \
  --gates root/gates.lock \
  --evidence-pub root/trusted-evidence.pub \
  --permit-pub root/trusted-permit.pub \
  --trustees root/trustees.yaml

# README contract
PYTHONPATH=src python -m unittest tests.contract.docs.test_readme_contract -v

# Local read-only checks
ch doctor
ch observe --repo .

# Target-state demo
ch demo
```

**Baseline note (2026-12-09):** `root/gates.lock` conflict markers and the
stale `gate-scripts` pin were fixed by the gate owner; the trust check now
returns `ok: true`. `ch doctor` still passes on the healthy tree; a dedicated
broken-anchor test is still required to prove fail-closed behavior. Re-run
before every launch review.

## Launch rule

1. All P0 gates are `verified`.
2. Every P1 gate is `verified` or explicitly scoped out in the README and the
   launch review.
3. The root custodian signs the launch review.
4. Any README claim without a verified gate is removed or moved to a roadmap
   note before the repository opens.

CI runner policy (2026-12-11): heavy PR/main test and promotion jobs use the self-hosted ECS label explicitly; the full root suite runs on main/merge queue, while PRs run the unit+contract fast gate. Lightweight network-sensitive jobs stay GitHub-hosted. Do not route generic heavy jobs through `CI_RUNNER_LABELS`.
