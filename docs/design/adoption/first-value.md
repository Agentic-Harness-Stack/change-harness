# First value: demo, observe, shadow

Status: **target design**, 2026-12-10. This page defines the Tier 0–2 consumer
path: what a new user sees in 60 seconds, 2 minutes, and 10 minutes, what is real
vs synthetic, and what does not carry into enforce mode. It is not a current
implementation claim and does not authorize a merge.

Related: [Adoption experience](adoption-experience.md),
[Adoption index](README.md), [Role contract](../admission/role-contract.md),
[Authority philosophy](../research/authority-philosophy.md),
[Design decision register](../research/design-decision-register.md).

## 1. Why this page exists

The trust model is only useful if a consumer can see it before handing over
credentials. The first-value path is therefore a **design contract**, not a
marketing page:

- Tier 0 must prove the decision chain with no account, App, root, or GitHub.
- Tier 1 must give a real local risk report without writes or credentials.
- Tier 2 must use a real PR without an App/root/enforcement.
- The upgrade to Tier 3 must be explicit: what is reused, what is re-created,
  and what can never be reused.

## 2. Tier 0: `ch demo` (60 seconds)

### Flow

1. Create a temporary workspace with a synthetic base/head/diff.
2. Run the production policy/verify/permit/ledger modules with a synthetic
   forge/clock/key adapter; never call a real forge.
3. Show, in order:
   - allow a clean change;
   - deny a PR that edits its own CI to fake a green check;
   - deny a rebased/stale tree whose permit no longer matches;
   - deny a replayed/consumed permit;
   - deny tampered evidence.
4. Print a `change-harness/demo/v0.1` report with `authorizes_merge: false` and
   explicit `real`/`synthetic` labels for every component.

### Demo report contract

```
schema: change-harness/demo/v0.1
scenario: clean | forge-check | rebase-stale | replay | tamper
verdict: PASS | BLOCKED | INCOMPLETE
checks: [{id, status, reason, real|synthetic}]
receipt: {schema, digest, signature: null}   # non-authoritative
authorizes_merge: false
elapsed_ms
```

### Acceptance

- Runs in ≤60 seconds on a clean machine with no GitHub/account/App/root/Docker.
- Every deny reason names the exact tree/permit/evidence mismatch.
- No network write, no real key, no real merge, no persistent state outside the
  temp directory.
- The report never says “approved” or “protected”; it says “demo evidence”.
- If a production module cannot be used, the demo reports `INCOMPLETE` rather
  than substituting a toy decision.

## 3. Tier 1: `ch observe` / `ch doctor` (2 minutes)

### Flow

1. Point at a local checkout; no GitHub call.
2. Recompute the local risk/policy summary and print the next action.
3. Show what evidence is missing for Tier 2/3 and why.

### Acceptance

- Read-only; no writes outside an explicit `--out`/temp path.
- No App/secret/root/GitHub permission.
- Clearly says “risk summary”, not “admission decision”.
- Reports `INCOMPLETE` when the repo/profile lacks required inputs.

## 4. Tier 2: shadow (10 minutes)

### Flow

1. Add a single shadow workflow; no App/root/signing key.
2. On a real PR, publish a risk report and the exact evidence that would be
   required to block/allow under a named policy.
3. Public upstream: zero secret. Private upstream: a read-only checkout token
   is required and disclosed; this is not “zero secret”.

### Acceptance

- Shadow never publishes `change-harness/verdict` success or a required check.
- The report names the candidate/base/head tree and the policy digest.
- No merge, no root, no reviewer authority, no secrets in the report.
- A missing evidence type is `INCOMPLETE`, not a pass.

## 5. Upgrade boundaries

| From → to | Reused | Re-created / required | Never reused |
|---|---|---|---|
| Demo → Observe | policy/verify modules, report vocabulary | real local repo/profile | synthetic forge/clock/key |
| Observe → Shadow | repo/profile, risk vocabulary | workflow, read token for private upstream | local-only summary as admission |
| Shadow → Enforce R0 | repo/profile, shadow findings | two Apps, environment/secrets, root, ruleset, canary | shadow report as permit/verdict |
| Enforce R0 → R1+ | exact-tree gate/ledger | seat registry, reviewer evidence, stronger quorum | R0 auto-merge assumptions |

## 6. Success metrics

Metrics are **local/opt-in** by default; no telemetry without consent.

| Metric | Target |
|---|---|
| Time to first deny (Tier 0) | ≤60s, p95 ≤90s |
| Tier 0 completion without credentials | 100% of demo runs |
| Tier 1 time to risk summary | ≤2 min |
| Tier 2 time to first PR report | ≤10 min |
| Step drop-off | identify the first missing command; reduce over releases |
| Demo → observe conversion | measured; no dark-pattern prompts |
| Observe → shadow conversion | measured; private-upstream token disclosure explicit |
| False “protected” claims | zero; target pages never presented as live |
| Support burden | every failure has an actionable command/owner |

## 7. Negative acceptance

- Demo must show at least one forged-check denial, one stale/rebase denial, one
  replay denial, and one tamper denial; a happy path alone fails.
- Observe must not claim admission; it is a summary.
- Shadow must not create a required check or a green verdict.
- No tier may require a root/App/secret below its stated tier.
- No tier may reuse a lower tier's synthetic/unsigned receipt as authority.

## 8. Non-goals

- Real merge or auto-merge in demo/observe/shadow.
- Hosted service/control plane in Tier 0–2.
- Root/App/secret creation in Tier 0–2.
- Telemetry, account creation, or marketing tracking by default.
- Treating “demo passed” as a release, protection, or compliance claim.

## 9. References

- [Adoption experience](adoption-experience.md)
- [Provisioning and onboarding](provisioning-and-onboarding.md)
- [Role contract](../admission/role-contract.md)
- [Design decision register](../research/design-decision-register.md)
- ADR 0045 (local evidence is observation)
