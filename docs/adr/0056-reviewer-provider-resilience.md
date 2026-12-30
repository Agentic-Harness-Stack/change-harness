# 0056 — Reviewer provider failures are an explicit, bounded failure domain

- Status: Proposed
- Implementation: partial
- Scope: current
- Date: 2026-12-30
- Relates to: #1343, #1341, #1314, #1245

## Context

A reviewer seat can fail because the provider is unavailable (HTTP 5xx/429,
network error), slow (attempt or total timeout), or emits malformed output.
The runtime must fail closed, but a provider outage is not a code-review
rejection: it must not consume quorum as a reviewer finding, must not look to
the author like a `REJECT`, and must not silently burn the full retry budget
without an operator-visible diagnosis.

A seat's identity (principal, vendor, model family, framework, context and
signing key) is part of the attestation contract. Provider/model selection is
execution plumbing and must not silently change that identity or collapse the
independence between two seats.

## Decision

1. **Separate review outcome from provider failure.** Signed reviewer evidence
   remains the only admission input. Failures are classified in attempt
   telemetry as `output_invalid`, `provider_unavailable` (retryable transport /
   HTTP 5xx / 429), `provider_error` (non-retryable provider failure),
   `timeout`, `config`, `binding`, `key`, or `runner_error`. Existing stable
   `REV-*` exit codes remain compatible; consumers must treat a failed runner
   as "review unavailable/blocked", not as an automatic `REJECT`.
2. **Bounded retries and time are mandatory.** Each attempt has a timeout, the
   seat has a total deadline, retries are bounded with exponential backoff and
   jitter (capped by the remaining deadline), and the workflow job has a hard
   `timeout-minutes` ceiling. Configuration errors fast-fail.
3. **Fallback model is explicit and same-provider in this slice.** A seat may
   configure one fallback model for the `kilo-cloud` provider, used only after
   the first failed attempt. It preserves seat vendor/framework/context and
   signing identity; owners choosing it must ensure it still satisfies the
   seat's declared model-family and independence constraints. Cross-provider
   fallback requires a later policy that validates vendor/model independence
   and records actual provider provenance in the attestation.
4. **Attempt telemetry is always emitted.** Every run writes
   `attempts.json` (schema `change-harness/reviewer-attempts/v0.1`) beside the
   findings/attestation in the output directory, including on failure. It
   records seat, provider, per-attempt model, outcome, failure class/code,
   elapsed time, limit, and redacted detail. The reviewer workflow uploads it
   with `if: always()` so operators can diagnose without reading raw secrets.
5. **Cross-run circuit breaking is outside the workflow.** A stateless GitHub
   Actions job cannot safely hold shared breaker state. In-run bounds stop a
   single run; provider health dashboards, cooldowns, and alerting belong to
   the operator/external monitoring plane.

## Consequences

- Provider failure classes and fallback use are observable in artifacts and
  final error messages; final failure prioritizes actionable non-timeout
  classifications while retaining all attempts.
- The workflow template exposes per-seat timeout, retry, model, and fallback
  model variables and a 15-minute job ceiling.
- Existing consumers remain compatible: no new required attestation fields,
  no change to `REV-*` exit codes, and legacy signed evidence still verifies.
- Cross-provider fallback, failure-specific check-run presentation, and
  cross-run provider health are explicit follow-ups.
