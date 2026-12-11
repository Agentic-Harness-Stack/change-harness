# D6 Target roadmap — owner decision

Status: **owner-approved (2026-12-11)**.

Decision: accept the 17 implement-later / 8 defer / 4 redesign recommendations
as a **gated backlog**, not funding approval. First slices are the landing
object and R1 port with named owners; remaining slices stay deferred until
dependencies and tests exist.

Affected: remaining target/implementation pages in `owner-queue.md`. Implementation
is separate and requires its own PRs.

Implementation: the non-C0 first slices are merged — LandingObject/LandingPort/reconciler/shadow
check in #879 and RootSigner/ReviewerConnector/QuorumSpec/local R1 fixtures in #874.
L3 authoritative landing and R2 live R1 remain blocked on root key, live ruleset, and owner sign-off.
