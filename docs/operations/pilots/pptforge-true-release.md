# PPTForge True-Release Gate

Status: **not live / evidence checklist only**. `v0.3.1` is a pre-release.
This page turns the matching issue into an executable owner checklist; it does
not create a release, tag, deployment, or true-release claim.

## Scope

Change Harness may be called a true release only when the published artifact is
installed in PPTForge, the per-deployment trust anchor exists, the three
reviewer seats and separate Apps are live, the ruleset is applied with root/C0
approval, and R0/R1/R2 canary plus rollback evidence is recorded.

Until every row below is linked to evidence, the release workflow must keep
publishing preview tags as pre-releases and `true_release` must remain false.

## Checklist

| # | Gate | Evidence to record | Owner |
|---|---|---|---|
| 1 | Install published artifact | `uv tool install change-harness==0.3.1` (or published wheel) and `ch version` = `0.3.1` | deployment operator |
| 2 | Generate/review candidates | `ch setup` / Local Console setup form produces a reviewed candidate diff | product owner |
| 3 | PPTForge root | root public material committed; root is the only trust anchor; signed registry/grant verify | root principal |
| 4 | Reviewer seats | three independent public keys/runners registered; 2-of-3 attestations verify | reviewer owners |
| 5 | Separate Apps | adjudicator (`checks: write`) and merger (`contents: write`) installed with separate credentials | App owner |
| 6 | Immutable caller | base-ref caller pinned to an audited 40-character harness SHA | consumer maintainer |
| 7 | Ruleset | exact observed check names; applied with root/C0 approval; required verdict/root checks | repository owner |
| 8 | Protection snapshot | `已受保护`, not merely no failure; freshness evidence is explicit | security owner |
| 9 | Positive canaries | R0 and R1/R2 canary PRs merge through the gate with signed evidence | deployment operator |
| 10 | Negative canaries | C0 rejection, forged/replayed decision, wrong tree and tenant isolation refused | security owner |
| 11 | Rollback | merge/ledger rollback and restore drill recorded; no stale permit remains | deployment operator |
| 12 | Release status | link all evidence here and in the issue; set `true_release: true` only in a reviewed follow-up | release owner |

## Commands and references

- Artifact/install: [install](../start/install.md)
- Root and C0 approval: [root ceremony](../root/root-ceremony.md),
  [C0 approval](../root/c0-approval-runbook.md)
- Reviewer onboarding: [reviewer runner](../r1/reviewer-runner.md)
- Pilot preconditions: [PPTForge pilot](pptforge-pilot.md)
- Ruleset audit: [required-check audit](../gate/required-check-audit.md)
- Canary/rollback: [R1 canary](../r1/r1-canary.md), [control-plane upgrade](../control-plane-upgrade.md)
- Release channels/status: [release channels](../release-channels.md)

## Non-claims

- The existence of this checklist is not live evidence.
- A green unit/acceptance suite is not a true-release proof.
- A pre-release tag, a draft release, or a simulation is not a true release.
- Do not set `true_release: true` without linked operator/root/App/ruleset/canary/rollback evidence.
