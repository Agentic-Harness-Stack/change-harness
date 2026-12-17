# CI bindings observe provider check-runs without implying protection

Status: Accepted, 2026-12-16.

## Context

The local console can detect local workflow jobs and candidate CI check names,
but a detected candidate is not evidence that a provider check exists, belongs
to the expected App, or ran for the head commit under review. Treating a
context name or a local workflow as passing would blur detection into
protection and verdict claims.

Existing provider CI must be bindable without copying GitHub App private keys
or tokens into the browser, local UI state, or logs. GitLab and Gerrit do not
expose GitHub check-runs; they must say so instead of fabricating observations.

## Decision

1. **Host-neutral binding model.** `change_harness.hosts.ci_binding` defines
   `CiBindingTarget`, `CheckRunRecord`, `CheckRunObservationResult`,
   `STATUSES = unbound | awaiting_auth | bound | observed | mismatch | error`,
   and `EVIDENCE_OBS_STATES = unobserved | observed | mismatch | error`. A
   binding records the exact repository, protected branch, workflow, job,
   expected check names, and optional expected App/installation identity.
   Candidate check names remain a separate local-detection array from observed
   check names.
2. **Read-only GitHub observation.** `GitHubCheckRunObserver` accepts an
   injected transport and token provider and issues only
   `GET /repos/{owner}/{name}/commits/{sha}/check-runs`. It verifies the exact
   repository, requested head SHA, expected check name, authoring App identity
   (the configured adjudicator App for `change-harness/verdict` when
   applicable), any configured installation binding, completion, and
   `success` conclusion. A check run without an App identity is rejected;
   context-name-only is never proof. Check-run output text is not retained.
3. **No secret leakage.** Tokens come only from the injected provider, stay in
   the request header path, and are never serialized, logged, returned to the
   browser, or stored in binding state. Observer failures return fixed safe
   reasons instead of raw exception or upstream payload text.
4. **Honest host support.** GitHub is `implemented_unverified` with an
   injected transport; GitLab is `contract_only` (commit statuses/pipelines are
   not check-runs); Gerrit is `unsupported` (labels/comments are not
   check-runs). Neither host returns fake check-run evidence.
5. **Local API and wait-for-evidence semantics.** `GET
   /api/v1/repos/{id}/ci-binding` returns the host-neutral document and optional
   specific `?head_sha=`. `POST /api/v1/repos/{id}/actions/ci-binding` previews
   an exact non-secret target and requires the short-lived HMAC `preview_token`
   to confirm it into local state outside the repository (`0600`). A confirmed
   binding starts as `bound`/`awaiting_auth`, not `observed`; `evidence_obs`
   becomes `observed` only for a matching successful check-run. Every document
   keeps `protected`, `passing`, `authorizes_merge`, `claims_protection`, and
   `claims_passing_verdict` false.

## Alternatives

| Alternative | Why rejected |
|---|---|
| Treat a local workflow job name as an observed check | Name detection is not proof; an attacker or unrelated App can publish the same context name. |
| Accept a context name when `app` is absent | Violates App-bound provenance and the no-context-name-only rule. |
| Read `GITHUB_TOKEN` inside the local console | Secret material would enter the local process path; observation requires explicit injected transport/token providers. |
| Reuse commit status or label data as check-runs on GitLab/Gerrit | Different surface and trust model; faking it would claim unverified evidence. |
| Mark a bound target as protected or passing | Binding is intent; protection comes from rulesets and passing comes from a verdict, not a CI binding. |

## Consequences

- The local UI can move from "detected candidate CI checks" to exact binding
  and observed evidence without merging or releasing.
- GitHub observation is offline-tested with fake transports and is not
  live-verified at this tree; the local console still needs an operator or host
  integration to inject a read-only token provider before `awaiting_auth`
  advances.
- GitLab/Gerrit consumers see an explicit contract-only/unsupported reason
  until equivalent identity-bound observation exists.
- No frontend assets are changed by this decision; the API is ready for a later
  UI consumer.
