# External design reference register

Status: **design-only**, 2026-12-10. This register records what Change Harness
takes from external projects/standards, what it explicitly does **not** take, and
when to revisit. It introduces no runtime dependency and changes no code.

Modes:

- **ADOPT_FORMAT** — use the standard/envelope/predicate as-is.
- **BORROW_CONCEPT** — borrow the design idea; no dependency or code copy.
- **REFERENCE_ONLY** — read for inspiration; no design commitment yet.
- **ADAPTER** — a future pinned CLI/JSON adapter, never a code copy; no current
  runtime dependency.
- **DEFER** — potentially valuable, but not v0.1.
- **REJECT** — do not adopt/import (license, scope, or no consumer).
- **REJECT_NOW** — rejected for v0.1; revisit only with a concrete consumer and
  a new ADR.
- **ALREADY_HAVE** — an equivalent primitive already exists; do not import.

## Register

| Source | Mode | What we take | What we do not take | Design location | Revisit condition |
|---|---|---|---|---|---|
| **C2SP checkpoint/witness** | BORROW_CONCEPT | signed checkpoint, external anchor, witness/gossip semantics | a hosted log service; Rekor/Trillian dependency | ADR 0046, [landing authority](../admission/landing-authority.md) | after signed checkpoint + anchor works |
| **Rekor / Trillian** | REFERENCE_ONLY / DEFER | inclusion proofs, log key rotation, tlog vocabulary | running a transparency log in v0.1 | ADR 0046/0047 | when an external anchor or multi-deployment log is required |
| **SCITT** | DEFER | signed statements + transparency architecture | IETF profile adoption before checkpoint | ADR 0046/0047 | after checkpoint/TSA is stable |
| **RFC 3161 TSA** | DEFER | trusted time for offline freshness | online TSA as a single point of failure | ADR 0046 | after checkpoint freshness is implemented |
| **SPIFFE / SPIRE** | REJECT_NOW | workload identity vocabulary (reference only) | full SPIFFE deployment, SVID issuance, SPIRE server | ADR 0047 | only if a multi-workload identity graph appears |
| **W3C VC / DID** | REJECT_NOW | delegation/credential vocabulary (reference only) | VC/DID stack, resolvers, wallets | ADR 0047 | only if external agent credentials require it |
| **OIDC / certificate constraints** | BORROW_CONCEPT | builder id from issuer/SAN/workflow; short-lived identity | a new IdP | ADR 0047, keyless signing mode | already the chosen path |
| **FROST / threshold signatures** | REJECT_NOW | threshold signing concept | FROST implementation/dependency | ADR 0046 | only if independent Ed25519 multi-signature is operationally insufficient |
| **Temporal / Restate / Cadence** | REFERENCE_ONLY | lease, idempotency, outbox, workflow replay semantics | a workflow platform dependency | ADR 0045, landing authority | if the landing state machine outgrows the ledger/queue primitives |
| **Cedar / OpenFGA / SpiceDB** | REJECT_NOW | relationship-authorization vocabulary (reference only) | a second authorization engine | role contract / policy bundle | only if seats/roles become a dynamic relationship graph |
| **GUAC / Archivista / OpenLineage** | REFERENCE_ONLY | artifact→attestation→decision lineage fields | graph database/evidence warehouse | ADR 0048 | when a real graph consumer exists |
| **Nix / Bazel** | REJECT_NOW | hermetic input closure/reproducibility idea | Nix/Bazel build system | ADR 0047 | only if reproducible verifier builds become a requirement |
| **TLA+ / Alloy** | DEFER | formal model of permit/ledger/queue/rotation | full formal specification of the product | ADR 0045/0046 | after the state machine stabilizes |
| **OpenTelemetry GenAI** | REFERENCE_ONLY | session/tool/model span fields | OTel collector/runtime dependency | ADR 0045/0047 | when agent trace ingestion is implemented |
| **MCP** | BORROW_CONCEPT | record server/version/tool-definition digests | MCP gateway, OAuth server, tool proxy | ADR 0047/0048 | when agent hooks capture MCP sessions |
| **A2A / AGNTCY** | REJECT_NOW | agent-card/capability vocabulary (reference only) | agent messaging/runtime/gateway | — | only if multi-agent delegation becomes in scope |
| **Notation / Notary v2** | REJECT_NOW | artifact-signature vocabulary (reference only) | a second signing stack | — | only if OCI artifact signing cannot use Sigstore |
| **Cordum** | REFERENCE_ONLY | budgeted contract, approval state machine, pointer evidence | **code (BUSL-1.1)**, full control plane | ADR 0045/0048 | design-only forever unless licensing changes |
| **TUF** | BORROW_CONCEPT | root metadata lifecycle, two-sided rotation, checkpoint/freshness | TUF runtime, targets/delegation/snapshot in v0.1 | [root lifecycle](../authority/root-manifest-lifecycle.md), ADR 0046 | only if a TUF-backed root is justified |
| **Tekton Chains** | BORROW_CONCEPT | observer-style SLSA v1 provenance, builder id, input/output binding | Kubernetes/Tekton dependency | [verifier provenance](../verification/verifier-provenance.md), ADR 0047 | if the verifier runs outside GitHub Actions |
| **in-toto Witness** | BORROW_CONCEPT | signed EvidencePolicy, functionary mapping, collection, Rego deny, expiry | Witness runtime, step graph/`artifactsFrom` in v0.1 | [evidence collection](../verification/evidence-collection.md), ADR 0048 | when a step-graph consumer exists |
| **Chainloop / Bernstein / Skylos / AGT / git-ai** | ADAPTER | local trace, policy loop, receipt UX, hooks, policy/identity/audit vocabulary, Git AI attribution | wholesale engines/control planes | competitor design adoption | via pinned CLI/JSON adapters |
| **NIST AI RMF / ISO 42001 / EU AI Act / OWASP ASI/LLM** | BORROW_CONCEPT | control crosswalk and claim vocabulary | “conforms” claims without evidence | standards claim register | when evidence mapping is externally reviewed |
| **AgentDojo / InjecAgent / PyRIT / Garak** | REFERENCE_ONLY | adversarial agent-security test fixtures | runtime dependency or a red-team platform | benchmark plan | when the adversarial benchmark exists |
| **Blockchain / “immutable ledger”** | REJECT | — | hash-chain hype without transparency anchor | — | never as a claim; use signed checkpoint + anchor |
| **Witness/TUF full runtime, MCP gateway, A2A runtime** | REJECT | — | duplicate platforms | — | only with a new ADR and a consumer |

## Rules

- No row grants a **current** runtime dependency. `ADAPTER` rows are future
  integration modes, not active dependencies; no adapter is live in v0.1. Any
  future adoption needs the upstream pin, license, manifest, conformance,
  fallback/exit, and C0 approval gates.
- A `BORROW_CONCEPT` row is not an implementation claim; it is a design input.
- A `REJECT_NOW` row can be revisited only with a concrete consumer and a new
  ADR; “it is popular” is not a reason.
- Source code is never copied from a `REFERENCE_ONLY`/`REJECT` row. Cordum is
  BUSL-1.1 and remains design-only.
- The register is about **not importing garbage**, not about rejecting good
  ideas: each row states what is useful and what is deliberately left out.

## Related

- [Competitor design adoption](competitor-design-adoption.md)
- [Prior art](prior-art.md)
- [Standards claim register](standards-claim-register.md)
- [Design decision register](design-decision-register.md)
- [Authority philosophy](authority-philosophy.md)
- [ADR 0045](../../adr/0045-local-first-evidence-observation.md)
- [ADR 0046](../../adr/0046-root-lifecycle.md)
- [ADR 0047](../../adr/0047-verifier-provenance.md)
- [ADR 0048](../../adr/0048-evidence-collection.md)
