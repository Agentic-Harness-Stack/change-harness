# R1 design-partner execution checklist

Status: **fill-in checklist**, 2026-12-14. It prepares path B; it is not an
authorization, key ceremony, or live-enforcement claim. Never write private keys,
passphrases, tokens, or secret values into this file.

Related: [R1 plan](r1-design-partner-plan.md),
[2-of-3 root](new-deployment-root.md),
[C0 approval runbook](c0-approval-runbook.md),
[live decision](../../design/adoption/live-enablement-decision.md),
[public profile](../../../spec/public/profile.md).

## 1. Named inputs

| Input | Value | Owner | Status |
|---|---|---|---|
| R1 repo | `<owner/repo>` | product | pending |
| Protected branch | `<branch>` | platform | pending |
| Implementation owner | `<name/agent>` | engineering | pending |
| Operator/rollback owner | `<name>` | platform | pending |
| Root trustee A | `<id/fingerprint>` | root | pending |
| Root trustee B | `<id/fingerprint>` | root | pending |
| Root trustee C | `<id/fingerprint>` | root | pending |
| C0 seat 1 (owner/domain) | `<seat/key>` | admission | pending |
| C0 seat 2 (independent/security) | `<seat/key/trust-domain>` — different operator/trust domain from author/root/other seat | admission | pending |
| R1 reviewer seat | `<seat/key>` | design partner | pending |
| Independent reviewer | `<name/org>` or explicit root defer | product | pending |

Root is **Standard 2-of-3**. A solo 1-of-1 root cannot process C0 and is not
valid for this checklist.

## 2. Phase 0 code gates

| Gate | Evidence required | Owner | Status |
|---|---|---|---|
| C0Approval v2 root threshold + two seats | test transcript | engineering | pending |
| `c0_delegation` removed | grep/test | engineering | pending |
| root-approval schema v2 + nonce replay store | schema + replay test | engineering | pending |
| persistent lease/fencing + takeover deadline | model/contract test | engineering | pending |
| post-forge reconciliation | crash/retry test | engineering | pending |
| isolated test result channel | bypass test | engineering | pending |
| base-controlled test/config inputs | mutation/bypass test | engineering | pending |
| root-pinned ledger key + default event signing | signature verification test | engineering | pending |
| Decision/Landing receipt DSSE wiring | receipt fixture test | engineering | pending |
| R1 routing + candidate-tree permit | R1 conformance test | engineering | pending |
| root-signed seat registry (R1 + C0 seats) | registry digest/version/epoch | root/admission | pending |
| freeze/unfreeze + disable/rollback | code-level test with test keys (runtime drill after Phase 1) | engineering | pending |

No ceremony starts while a Phase 0 gate is pending.

## 3. Phase 1 root ceremony

- [ ] three trustees named, separate custody and backup;
- [ ] three public keys/fingerprints collected; private keys never in repo/CI/agent;
- [ ] threshold 2-of-3 validated; distinct ids/keys/fingerprints;
- [ ] first 2-of-3 root established via ADR 0037 owner-bootstrap/out-of-band; old root cannot approve;
- [ ] after trust, later `root/trustees.yaml`/trust-policy changes use C0Approval v2;
- [ ] RootManifest/checkpoint published; freeze token and revocation/rotation documented;
- [ ] restore test on a second offline machine;
- [ ] external fingerprint pin, old-root retirement, consumer re-adoption recorded;
- [ ] ceremony transcript/digests/custody recorded outside the repo;
- [ ] root/C0 private keys never in repo/CI/agent; delegated ledger keys have a custody matrix;

## 4. Phase 2 C0 drill matrix

Run in staging/isolated repo, never against the production trust base.

| Case | Expected | Evidence |
|---|---|---|
| C0 without root/seats | DENY | verdict + reason |
| root-only/singleton approval | DENY | verdict + reason |
| one seat only | DENY/INCOMPLETE | verdict + reason |
| root + two distinct seats, one verified independent/security domain | ALLOW | permit/ledger/receipt |
| same operator/trust-domain seat | DENY/INCOMPLETE | verdict |
| wrong candidate tree/evidence | DENY/INCOMPLETE | verdict |
| C0-C kernel/expansion violation | DENY | verdict |
| replay/nonce reuse | DENY + incident | ledger/incident |
| freeze during C0 | FROZEN/DENY | freeze record |
| unfreeze + reissue | old invalid, new permit | ledger |
| rollback/disable | observe/shadow restored | incident/receipt |

Exit: signed drill transcript, no unresolved P0, no production C0 claim.

## 5. Phase 3 observe/shadow

- [ ] check installed as non-required;
- [ ] shadow window: `<start/end>`;
- [ ] evidence/permit/ledger produced for every PR;
- [ ] false allow/deny/INCOMPLETE review;
- [ ] reviewer seat and producers verified;
- [ ] freeze/disable drill without merge impact;
- [ ] go/no-go recorded.

## 6. Phase 4 R1 enforce

- [ ] required `change-harness/verdict` on protected branch;
- [ ] R1 permit + candidate tree + signed evidence + one registered seat;
- [ ] merge without valid permit is blocked;
- [ ] one real R1 landing with replayable receipt;
- [ ] full R1 fail-closed matrix: wrong tree, replay, forged signer, missing registry/signature/content signer, expiry, quorum shortfall, stale permit, hidden-test deletion;
- [ ] ruleset evidence: required check, no always/admin bypass, strict, merge-queue binding;
- [ ] false allow/deny, INCOMPLETE, latency, receipt/replay metrics recorded;
- [ ] independent review gate passed or explicit root defer recorded;
- [ ] rollback path tested.

Exit: R1 enforce report. R2/R3 remain target until a separate decision.

## 7. Rollback

- [ ] disable required check / return to evidence-only observe;
- [ ] freeze permit issuance/consumption/merge authority; preserve ledger/receipts;
- [ ] do not delete/rewrite audit evidence;
- [ ] root-signed unfreeze/reissue only after incident review;
- [ ] record rollback event and evidence.

## 8. Do not proceed if

- any root private key or passphrase is in the repo/CI/agent context;
- a solo 1-of-1 root is proposed for C0;
- Phase 0 code gates are incomplete;
- C0 drill has an unresolved P0;
- rollback/freeze has not been drilled;
- the R1 repo has no protected branch or real reviewer seat.
