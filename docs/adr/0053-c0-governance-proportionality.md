# C0 controls must be proportional to a named threat model and real independence

Status: Accepted, 2026-12-20.

## Context

The C0 target model currently requires a 2-of-3 root, two C0-scoped seats with
one verified independent/security seat, a root-signed seat registry, root
signed C0-C/R2 locks, per-change root + seat approvals, and a root ceremony.
Those controls are defensible only under specific assumptions:

- at least three independent custodians hold the root keys outside one
  operator/agent account;
- an independent security seat exists and is not controlled by the author or
  the other seat;
- root public keys/fingerprints are published through an out-of-band channel;
- the protected merge path cannot be bypassed by the agent or repo admin;
- the protected workflow actually verifies the signed artifacts.

The reference repository currently has no active root (`root/trustees.yaml` is
solo 1-of-1), D-13 records local key custody under one Administrator account,
there is no independent security seat, `evidence`/`verdict` are disabled, and
the ruleset keeps an `always` bypass. Running a 2-of-3 ceremony in that state
would generate files locally and sign them with keys the same principal can
access. That is ceremony, not independence, and must not be presented as live
C0.

## Decision

Accepted by the owner on 2026-12-20:

1. **Name the threat model before choosing controls.** A deployment that claims
   C0 must state which adversary it addresses: an over-eager AI agent,
   a compromised agent/CI, a malicious repository admin/owner, or a supply-chain
   attacker. Controls are chosen against that named adversary, not accumulated
   by default.
2. **Minimum C0 enforcement for a single-owner repository.** Where the owner and
   agent share the repository administration and no independent custodians
   exist, the required controls are: protected main branch, required CI checks,
   required human review by a principal outside the agent's write/approval
   scope, a trusted `change-harness/verdict` check, and removal of bypass. No
   multi-party root ceremony is required to claim this minimal profile, and no
   claim of independent multi-party approval is made.
3. **Threshold governance requires real independence.** The 2-of-3 root,
   two-seat approval, root-signed seat registry, split C0-C/R2 locks, and root
   ceremony are valid only when the deployment has at least three independent
   custodians, a genuinely independent security/verification seat, out-of-band
   fingerprint publication, and an unbypassable protected merge path. If those
   do not exist, the threshold profile is experimental and must be labelled
   non-live.
4. **Do not run a production ceremony with shared custody.** Local/dev keys,
   keys readable by the agent or the same Administrator account, or three keys
   held by one person must not be used to claim a live 2-of-3 root. They may be
   used only for local drills clearly marked dev-only.
5. **No live C0 claim without enforcement evidence.** A deployment may claim
   live C0 only after the required check is enforced without bypass and a
   negative drill demonstrates that a C0 change without the required approval
   is blocked.
6. **Keep the existing threshold implementation as an optional profile.** The
   shipped C0 verification code and tests remain available as an
   experimental/reference profile for deployments that meet the independence
   conditions. They do not make the reference repository live C0 and do not
   override ADR 0040's no-root preview.

## Alternatives

| Alternative | Why rejected |
|---|---|
| Treat 2-of-3 root + seats as mandatory even when one owner controls all keys | Produces security theater and false independence claims. |
| Delete all threshold code immediately | Loses a useful optional profile for deployments that do have independent custodians. |
| Keep accumulating root/lock/ceremony PRs before choosing a threat model | Increases code surface, CI cost, and false assurance without changing real security. |
| Claim live C0 after policy activation alone | Policy is fail-closed without root artifacts, verdict enforcement, and bypass removal; activation is not enforcement. |

## Consequences

- Single-owner deployments can use a minimal, honest C0 profile based on
  protected branch, human approval, required verdict, and no bypass.
- Multi-party threshold governance remains available for deployments with real
  independent custody; it is not the default claim for this reference repo.
- Owner decision: the minimal single-owner profile is the current default for
  this reference deployment; the threshold profile remains optional and
  non-live until its independence prerequisites exist. The canonical C0 and
  root docs record this separation.
- Existing C0 code and tests stay; new live root/seat/lock implementation
  should pause until the profile and custody are chosen.
