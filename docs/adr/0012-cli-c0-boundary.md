# ADR 0012: The CLI is C0 only where it carries gate authority

- Status: Superseded by ADR 0036 (2026-12-08). The CLI boundary analysis below
  remains historical context; C0 is now the minimal trust base, and the
  enforcement modules are R2 but pinned in `GATE_SCRIPT_FILES`.
- Date: 2026-11-28
- Related: ADR 0004 (C0 minimization), `policies/change-harness.policy.json`, `scripts/check_trust_policy.py`

## Context

ADR 0004 split ordinary product modules (R2) from gate-critical modules (C0) and
left `default_risk: C0` as a backstop for anything unrouted. The C0 allowlist in
that ADR names `verification/verify.py`, `policy.py`, `verification/signature.py` and the rest of the
decision boundary, and lists the CLI (`cli.py`, now `cli/main.py`) as an
ordinary product module.

The policy file does not currently describe that split. Its `c0` list contains
**every** module under `src/change_harness/` except the fourteen names in `r2`,
so adding one new module — even one that only renders help text — makes the
whole tree `gate-scripts-extra` and fails `scripts/check_trust_policy.py::
gate-scripts-extra` in the `test` job. Two independent allowlists therefore
drift: `GATE_R2_ALLOWLIST` in `check_trust_policy.py` lists seven modules as
ordinary, and the policy's `r2` tier lists fourteen, most of which are in the
policy's `c0` tier and are therefore C0 because explicit C0 rules win.

The practical effect is that every new `src/` module must either be silently
promoted to C0 (a policy change nobody reviewed) or force a `root/gates.lock`
regeneration. Neither reflects the actual authority of the module.

## Decision

1. **C0 names gate authority, not directory membership.** A module is C0 when it
   can change how a change is classified, admitted, verified, signed, or
   recorded: `verification/verify.py`, `verification/permit.py`, `verification/signature.py`, `policy/policy.py`,
   `verification/admission.py`, `verification/attestation.py`, `verification/runtime.py`, `verification/verification.py`,
   `policy/roles.py`, `root/grants.py`, `evidence/artifact.py`, `verification/ledger.py`,
   `verification/verify_profile.py`, `evidence/intoto.py`, `evidence/dsse.py`,
   `policy/identity.py`, `custody/registry.py`, `evidence/test_manifest.py`,
   `evidence/junit.py`, `review/merge_queue.py`, `verification/keyless.py`.
2. **Help rendering and command dispatch are not gate authority.** The CLI
   (`cli/main.py`) and every module reachable only from it — a command that
   signs, verifies, or
   reports but is not imported by a gate path — classify as R2. A command that
   makes a gate decision must call a C0 module; that C0 module stays pinned.
3. **The policy file is the single source of truth.** `policies/**` is C0, so
   the C0/R2 split is itself a root-approved change. Removing an explicit C0
   rule requires root approval, exactly as ADR 0004 states. Changing the R2
   tier to add a module requires the same review because `default_risk` no
   longer catches it.
4. **The script allowlists follow the policy.** `GATE_R2_ALLOWLIST` must equal
   the policy's `r2` tier for `src/**`. A test asserts the two agree, so a
   policy edit without the matching script edit fails locally instead of in CI.
5. **`default_risk` stays `C0`.** An unrouted path still fails closed. This ADR
   narrows what counts as a known-ordinary file; it does not claim autonomy.

## Consequences

- Adding an ordinary product module is a policy change (§3), not a lock
  regeneration. The `test` job's trust-policy step stays meaningful without
  turning `root/gates.lock` into a file that changes weekly.
- Gate-critical work still needs a C0 policy edit and a lock update; that
  friction is intended.
- `custody/registry.py` and `test_manifest.py`, which are R2 in `GATE_R2_ALLOWLIST` but
  C0 in the policy, are resolved by §3 in the direction of whichever the root
  owner chooses; §4 forces that choice to be visible in one commit rather than
  two files silently disagreeing.
- Ordering: the policy fix must land as a C0 change with root approval. Until
  then, a branch that adds a module keeps failing `gate-scripts-extra`, which is
  the check working as designed, not a regression.
