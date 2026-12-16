# R1 repo onboarding runbook

Status: **target runbook**, 2026-12-14. It prepares a design-partner repo for
path B; it does not authorize a live merge or contain secret values.

R1 pilot scope is **tests-only + docs/non-runtime**; same-operator/self-review is
a recorded residual risk. R2+ is not enabled.

Related: [R1 plan](r1-design-partner-plan.md),
[R1 checklist](r1-execution-checklist.md),
[Phase 0 spec](../../design/verification/phase0-implementation-spec.md),
[live decision](../../design/adoption/live-enablement-decision.md),
[public profile](../../../spec/public/profile.md).

## 1. Fill-in inputs

| Input | Value |
|---|---|
| Repo | `<owner/repo>` |
| Default/protected branch | `<branch>` |
| Operator | `<name>` |
| Reviewer seat | `<seat/key>` |
| Evidence producers | `<CI workflow / security workflow / verifier>` |
| Rollback owner | `<name>` |
| App installation | `<app id / installation id>` |

No private key, passphrase, token, or secret value is recorded here.

## 2. Prerequisites

- Phase 0 code gates passed (link the transcript from the R1 checklist).
- Standard 2-of-3 root ceremony completed; public root keys/checkpoint
  published; freeze/rotation/revocation tested.
- C0 drill passed; no production C0 claim.
- Repo has a protected branch and a real reviewer.
- Operator can disable the required check and return to observe.

## 3. GitHub App and permissions

Minimum app permissions (target):

- contents: read (write only if the merger app must land);
- checks: write;
- pull requests: read;
- metadata: read;
- actions: read (workflow/run identity);
- merge queue: use only if the target branch uses it.

Do not grant admin bypass. Regulated deployments should use a BYO App or a
consumer-controlled merger; the Managed App is a separate vendor trust domain.

## 4. Secrets and configuration

Use names only; values live in GitHub/environment secrets or an HSM/KMS:

CLI local ledger:
- `ch consume --ledger-key-file <path>`; passphrase env
  `CHANGE_HARNESS_LEDGER_PASSPHRASE`.

Gate/merger event signing:
- `GH_LEDGER_SIGNING_KEY` / `GH_LEDGER_KEY_ID`.

Other:
- evidence/permit signing keys already used by the deployment;
- root public key/trust anchor: public material only;
- OIDC audience/issuer: no long-lived token.

Root/C0 private keys never enter CI/repo/agent. The CLI ledger key and
gate/merger ledger key are separate and must be identified in the custody
matrix; the signer public key is root-pinned before enforce. Partial key
configuration refuses.

## 5. Evidence producers

Register at least:

- CI test report (claimed/observed until the verifier re-executes in isolation);
- security/dependency scan (verified functionary);
- independent verifier provenance + isolated test result;
- policy decision;
- reviewer attestation from the registered R1 seat.

A required type must be `verified`; claimed/raw never satisfies it.

## 6. Rollout

### Observe

- install the check as non-required;
- produce evidence/permit/ledger for every PR;
- never publish a success status as authority;
- no merge block.

### Shadow

- keep the check non-required;
- compare Change Harness verdict with the existing gate;
- record false allow/deny/INCOMPLETE candidates;
- run a freeze/disable drill with no merge impact;
- go/no-go.

### Enforce

- require `change-harness/verdict` on the protected branch;
- block merges without a valid R1 permit;
- bind candidate tree, signed evidence, one registered seat;
- monitor false deny, INCOMPLETE, latency, receipt replay;
- R2/R3 remain target.

## 7. Rollback

- disable the required check; return to evidence-only observe;
- freeze permit issuance/consumption/merge authority; keep ledger/receipts;
- do not delete or rewrite audit evidence;
- root-signed unfreeze/reissue only after incident review;
- record the rollback event and evidence.

## 8. Acceptance

- one real R1 landing with a replayable receipt;
- one blocked adversarial case (wrong tree/replay/forged signer/missing seat);
- required check blocks a non-authorized merge; ruleset evidence shows no
  always/admin bypass, strict/up-to-date, merge-queue binding;
- freeze/disable/rollback drill passes;
- no root/C0 private key in repo, CI, or agent context; delegated ledger keys
  only in the approved secret store/HSM, never in logs or agent context;
- R2/R3/C0 not enabled.
