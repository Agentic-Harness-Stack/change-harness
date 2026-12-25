# Private Gerrit event authenticity, identity, and verdict provenance

Status: Accepted, 2026-12-21. Implementation: partial.

## Context

Private Gerrit deployments sit behind a corporate network and often use an
internal hostname, a custom CA, an older Gerrit version, or a gitweb summary
URL such as `https://gerrit.example.internal/gitweb?p=team%2Fproject.git;a=summary`.
The previous adapter returned `gerrit_unsupported` for identity, accepted only
shape-validated `patchset-created` HTTP bodies with no origin check, posted to
`/changes/...` without the authenticated `/a/` prefix, and had no read-only
capability probe for labels, Checks, or submit requirements.

Gerrit has no native webhook HMAC. A Gerrit `Verified` vote or revision check
is revision-scoped and is not inherently bound to the current target branch
HEAD. Treating those facts as equivalent to a GitHub App-bound verdict or an
exact-tree landing claim would overstate the guarantee. The merger service also
rejects every non-GitHub provider because verdict provenance is currently
App-bound.

## Decision

1. **Default to a verdict-only private Gerrit mode (Phase A).** Use
   authenticated read-only event collection, re-read the current change,
   patchset, and target branch HEAD, gate on trusted evidence, and publish a
   Checks result or `Verified` vote. Gerrit's native submit requirement or a
   human submit remains the landing authority. The control plane never submits.
2. **Use authenticated event channels only.** The default private deployment
   polls Gerrit over authenticated HTTPS and reconciles open changes/branch
   heads. SSH `stream-events` with pinned host keys is an optional low-latency
   source. A push route is accepted only when a trusted gateway injects
   `X-Change-Harness-Gateway-Token` (or carries mTLS); shape-validated raw
   payloads are not a trust boundary.
3. **Fail closed on enforcement proof.** Preflight probes the authenticated
   account, project labels, submit requirements, and Checks plugin without
   writing. Publishing is allowed only when a matching Checks or label submit
   requirement is proven. Unknown or missing capability yields
   `not_enforceable`; `unknown` verdicts always map to a blocking value.
4. **State the base-binding limit.** Phase A verdicts bind the observed
   revision and commit/tree evidence, not target-branch ancestry after the
   branch advances. Branch updates invalidate local decisions and trigger
   re-verification. Exact base binding requires Phase B or a server-side Gerrit
   submit rule, and no Phase A claim says otherwise.
5. **Separate service accounts and keep secrets out of configuration.** The
   adjudicator account that votes and the future merger account are distinct;
   credentials live in the deployment secret store/environment. Consumer
   configuration may name the project, base URL, event mode, label/check, and
   SSH endpoint but rejects credential fields.
6. **Phase B is separately gated.** A standalone merger worker with its own
   Gerrit account may submit only after host-neutral verdict provenance
   replaces the GitHub-App-only check, and only with exact target-HEAD
   revalidation plus landed-commit/tree observation. Topic and relation-chain
   groups are rejected until evaluated as one landing unit.

## Alternatives

| Alternative | Why rejected |
|---|---|
| Trust unauthenticated `/webhooks/gerrit` | Any host reaching the port could forge a vote event. |
| Claim `Verified` is equivalent to GitHub App binding | Gerrit account votes differ in scope and base binding; the guarantee is weaker. |
| Require Checks plugin immediately | Older/custom private Gerrit installs may only enforce `Verified`; preflight chooses the proven surface. |
| Put automatic Submit in Phase A | It needs permit consumption, a separate merger identity, and landed-result verification not yet implemented for Gerrit. |
| Infer Gerrit from a hostname substring | Private instances use arbitrary hostnames; explicit config, `.gitreview`, gitweb URLs, port 29418, or `/a/` paths are required signals. |

## Consequences

- Private Gerrit deployments can be onboarded and preflighted read-only before
  any write is authorized.
- Control planes keep no inbound requirement for polling mode and use the
  internal CA without disabling TLS verification.
- A PASS vote is not a claim that the change will merge cleanly after the
  target branch moves; Phase B or Gerrit server rules are required for that.
- ADR 0050/0051/0052 remain accurate about GitHub App binding and automatic
  identity creation; this decision adds the explicit private Gerrit boundary
  rather than silently broadening those claims.
