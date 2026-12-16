# D11 C0 authority design — pending

Status: **owner-deferred to the C0 design workstream (2026-12-13)**.

The latest C0 direction is `docs/design/authority/c0-definition.md` and
`c0-critical-manifest.md`: C0-C/C0-S need per-change root threshold + two
C0-scoped seat proofs; no standing grant; C0-C is a root-signed manifest.
The per-change approval verifier `src/change_harness/root/c0_approval.py` is merged,
but the live policy/wire remains off. The current `C0-SCOPED` standing-grant path
must not be marked complete; wait for the C0 workstream to finish the target
wiring before changing live policy.
