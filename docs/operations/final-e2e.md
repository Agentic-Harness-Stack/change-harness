# Final-state local end-to-end harness

> **Current-state gap (2026-12-11):** the ruleset stage can copy desired into current, making the weakening check vacuous. Do not claim the no-weakening guarantee until the diff uses real current state.


Status: local fake evidence. It is not a live GitHub, GitLab, root, or GitHub
App run, it is not a merge authority, and it is not part of the enforced merge
path.

`tools/final_state_e2e.py` runs the final-state chain once, locally, using
fakes:

| Stage | What runs | What it produces |
|---|---|---|
| `base-ref` | A temporary base/head fixture through `tools/base_ref_sandbox.py` | Trusted-base overlay result and the six sandbox digests |
| `reviewers` | Three fake reviewer seats through `change_harness.review.reviewers.orchestrate_review`, then `verify_quorum` with a fake signature port and the trusted seat registry | Attestation digest, quorum digest, accepted seats, and authority-set hash |
| `publisher` | A deterministic evidence bundle and merge permit through `change_harness.verification.publisher.verify_publisher_input` with a fake public-key verifier | Permit, evidence-bundle, gate-signature, and idempotency digests; `signature_verification: verified` from the fake port |
| `verdict` | The host-neutral `change-harness/verdict` `Decision` contract | Trusted verdict digest bound to the base-ref, quorum, and publisher evidence digests |
| `ruleset` | `tools/ruleset_plan.py` plus the offline `scripts/ops/ruleset_apply.py` check/audit/diff path | Current, desired, audit, diff, and update-request digests |
| `activation` | `scripts/ops/pptforge_activate.py` build, validate, and preview | Activation candidate digest, config/profile digests, target risk, and PPTForge readiness |

The combined report is `ok: true` only when every stage passes. Each stage
carries its own `status`, `ok`, `reasons`, `evidence`, `digests`, and a stage
`digest`; the report carries the per-stage digests plus a final `result` digest.
A failure in one stage is not averaged away: the dependent stages fail and the
combined result is `failed`.

## What this local E2E proves

For the fixed local inputs, a passing report shows that:

- the base-owned test overlay ran a trusted command against a head fixture,
  exited `0`, and produced bound base, head, test, environment, output, and
  result digests;
- three distinct fake reviewer seats produced attestations that the quorum and
  seat registry accepted with a fake signature port;
- a deterministic evidence bundle and permit agree with the event repository,
  base, head, result tree, and policy digest, and the fake verifier accepts the
  exact gate payload;
- the `change-harness/verdict` decision is built only after the base-ref,
  reviewer, and publisher evidence all passed, and it binds their digests;
- the desired ruleset keeps the mandatory verdict and root-approval checks,
  strict checks, the merge queue, and no bypass actors, and the diff/audit
  path sees no weakening;
- the PPTForge activation candidate is ready, remains an unsigned candidate,
  keeps the required observed base-ref, verdict, root-approval, and quality
  checks, targets the plan's R2 or R3 profile path, and the preview writes
  nothing. The activation stage supports the R3 track and an explicit R2
  target; the Phase B R2 track can use this target-aware activation or the
  separate Phase B kit and its own consumers.

The report is deterministic for the fixed inputs: the same run produces
byte-identical JSON and the same result digest.

## What this local E2E does not prove

- **Not a live GitHub run.** No webhook is delivered, no check run is created,
  no ruleset is exported or updated, and no pull request or merge queue exists.
  The `change-harness/verdict` stage is the host-neutral decision contract, not
  a published check.
- **Not a live GitLab run.** No GitLab webhook, runner, commit status, project,
  or merge request is contacted.
- **Not a live root operation.** No root key is read, held, used, or rotated.
  The root-signed registry in the activation plan is an unsigned fixture
  candidate whose signature value comes from a deterministic fake signer. Root
  review and the real root signature remain external steps.
- **Not a live GitHub App.** No App, installation, token, OAuth exchange,
  session, store, or Remote UI is started. The control-plane `app`, `web`,
  `auth`, and `store` code is not exercised here.
- **Not real cryptography.** Reviewer and gate signatures are fake strings
  checked by injected fake ports. `signature_verification: verified` in this
  report means the fake port accepted the exact payload, not that a real
  Ed25519 or cosign signature was verified.
- **Not OS isolation.** The base-ref sandbox runs a trusted local command in a
  temporary workspace; it does not prove a container, namespace, seccomp
  filter, or VM.
- **Not merge authority.** The report is local evidence only. It is not a
  permit, ledger record, required check, root approval, or authorization to
  merge, and it changes no policy, pin, workflow, or ruleset.
- **Not PPTForge activation.** The activation stage is readiness and preview
  only. The live consumer files, root documents, keys, workflows, policies,
  App installation, auto-merge, and the first live R2 or R3 pull request for
  the selected target remain live gates. The Phase B R2 track has its own
  B1-B5 gates and makes no R3 claim.

## Exact command

```bash
PYTHONPATH=src .venv/bin/python tools/final_state_e2e.py --json --require-pass
```

Exit codes:

- `0`: the inspection completed; read `ok`, `result`, `reasons`, and `stages`;
- `1`: `--require-pass` was supplied and at least one stage failed;
- `2`: the harness could not complete (for example, an unexpected local
  workspace failure).

Run the focused tests with:

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.e2e.admission.test_final_state_e2e -q
```

## Safety properties

- No network access: the harness makes no network call and starts no host API
  client.
- No secrets and no live or root keys: the fixtures use fixed fake signature
  strings and a fake public-key verifier; no private key, token, password, or
  credential is read or written.
- No live writes: the only files written are the base/head fixture and the
  base-ref workspace below a temporary directory, which is removed before the
  harness returns. The activation stage previews candidate files and writes
  none of them.
- No absolute paths in the report: stage evidence carries repository-relative
  names, identifiers, and digests only; unsafe reasons are redacted.
- No timestamps or durations in the report: the fixed evaluation time is an
  input, not a clock read.

## Relationship to the other local evidence

The [final sandbox](pilots/final-sandbox.md) combines already-built base-ref and
GitLab reports. The [base-ref sandbox](pilots/base-ref-sandbox.md) defines the local
overlay behavior used by this harness. The [private GitLab runbook](providers/gitlab-self-hosted.md)
and the [PPTForge pilot](pilots/pptforge-pilot.md) define the live paths this harness
does not replace.

Keep the passing report with the activation evidence, but do not treat it as a
substitute for the live gates:

- a real root review and root signature over the seat registry and verification
  document;
- real reviewer key generation, public-key publication, and `agent_key_check`
  evidence;
- separate adjudicator and merger GitHub Apps with installations and
  permissions;
- a reviewed live ruleset export/update through the reviewed apply path, with
  C0 root approval where required;
- the first live R2 or R3 pull request for the activation target, with the
  quality matrix, observed `base-ref` check, `change-harness/verdict`,
  `change-harness/root-approval`, merge queue, and the ledger
  `CONSUMED`/`MERGED` sequence. An R2 Phase B canary is a separate consumer
  deployment: it makes no R3 claim and does not lift the release freeze.

If the local E2E report is not ok, stop and fix the failing stage; do not enable
the required checks or write activation files to work around it.

The tool lives under `tools/`, so the reviewed change that lands it must also
classify it in the gate script set (pinned or an explicit development utility)
through the normal root-owned pin path. The tool itself edits no policy, pin,
workflow, or trusted-test file.
