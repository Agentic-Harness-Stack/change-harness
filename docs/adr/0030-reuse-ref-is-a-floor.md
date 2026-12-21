# ADR 0030: `reuse.ref` is a floor, not a pin

> **Current-state note (2026-12-11):** path-like `extends` can still raise the effective policy floor; an audited-ref scenario test is absent. Treat the floor as target, not a closed invariant.

Status: Accepted by ADR 0040 (2026-12-09); implemented #628.
Date: 2026-12-06
Implemented: #628 (`3019a423585ea7930f81ca133ca410d0585dfb54`)
Amends: ADR 0014 (`docs/adr/0014-consumer-risk-policy-ownership.md`), the gap note at lines 453-460

## Context

A consumer's `root/lightweight-policy.json` carries `reuse.ref`, the harness
commit its caller pins with `uses: .../change-harness-enforce.yml@<sha>`. The
trust check compared the two with **hard equality**
(`scripts/check_lightweight_trust.py:302` before this ADR):

```python
checks["reuse-sha"] = document.get("reuse", {}).get("ref") == workflow_sha
```

`job.workflow_sha` is filled by GitHub from the caller's `uses:` line. No
consumer-side document can influence it. Therefore an exact pin means:

* to change which harness code executes, the consumer must edit `.github/**`;
* `.github/**` is C0;
* C0 requires a root approval;
* a deployment whose root was never held has no key that can produce one
  (ADR 0029).

The three conditions compose into a state with no in-rule exit. LegacyPilot reached
it: pinned at `4e1536c`, needing the establishment path that commit does not
carry (`root_establishment.py` first appears after it; `ROOT_NEVER_HELD` was
added by ADR 0029's implementation, #622).

Three narrower routes were measured and all failed:

| Route | Where it breaks |
| --- | --- |
| Edit the caller's `uses:` pin | `.github/**` = C0 = needs the missing root key |
| Manually upload a signed root-approval | The cosign verify step reads `root/trustees.public.pem` from the **base** checkout (`--root-dir .`), so a new key cannot be recognised by the old base. Line numbers are tree-specific: `enforce.yml:485` at `4e1536c` (the commit LegacyPilot's pin actually runs), `:541`/`:547` on current `main` |
| Execute from the head tree | The reviewed PR would choose its own reviewer. Red line. |

## Decision

`reuse.ref` becomes a **floor**: the consumer's signed document names a commit
that must be *at or below* the executing one, drawn from a set compiled into
the executing commit.

`scripts/check_lightweight_trust.py`:

```python
declared = document.get("reuse", {}).get("ref")
checks["reuse-sha"] = (
    isinstance(declared, str)
    and declared in AUDITED_REUSE_REFS
    and _git_ancestry(declared, workflow_sha, ...) == ANCESTRY_YES
)
```

* `AUDITED_REUSE_REFS` is a module-level `frozenset` literal. It is not a file,
  not consumer-supplied, and changes only through a C0 change to this
  repository. Every member must itself carry the universal floor: `default_risk`
  of `C0` and `.github/**` in `c0`. A test enforces this mechanically.
* `_git_ancestry` runs `git merge-base --is-ancestor` in a **full** clone. The
  workflow checkout at `.change-harness` is shallow and answers "not an
  ancestor" for a commit it simply has not downloaded. `--git-dir .` points at
  the tree-root `ref: main` + `fetch-depth: 0` checkout, the only clone with
  full history.

Consequences:

* A consumer behind an audited ref still verifies, so the establishment path in
  current `main` runs for it without touching `.github/**`.
* A consumer can only be *further behind* the executing commit. It cannot point
  the gate at a downgraded commit of its own choosing.
* The floor is whatever the executing commit compiles in, not whatever the
  checkout happens to contain.

### Ancestry is three-state, not two

`git merge-base --is-ancestor` exits 1 for "looked, unrelated" and 128 for
"could not answer" (shallow clone, missing object, no git). Folding both into
"not an ancestor" turns an unanswerable question into a silent denial that
looks like a real one. The check reports them differently and both fail closed:

```
exit 1   -> "reuse.ref X is not an ancestor of workflow sha Y"
exit 128 -> "cannot prove ancestry: git could not answer ... (pass --git-dir)"
```

## The floor must not move with the checkout

ADR 0014:453-460 warned that if the equality check is relaxed, "the floor is
whatever the mechanism checkout happens to contain." That note is correct, and
this ADR replaces the mechanism it relied on rather than deleting the concern.

`src/change_harness/policy.py` resolved `extends` by trying the overlay's own
directory **before** `BUILTIN_POLICY_DIR` (`policy.py:81-104`). A consumer
could ship a sibling `default.policy.json` with an empty `c0`, write
`extends: default`, and have `.github/**` classified `R1` — measured:

```
baseline                       -> risk=C0 c0=True  decision=ESCALATE
sibling default.policy.json    -> risk=R1 c0=False decision=ALLOW_POLICY_ONLY
```

Relaxing `reuse-sha` without fixing this would have let one PR classify itself.
A bare built-in name is now answered by the built-in policy first;
`_builtin_policy_name` refuses path-like values.

## Known gap (not fixed here)

> **Closed by ADR 0034 §4 (2026-12-07).** ADR 0034 makes the missing merge
> rule real: `policy.py` now rejects an overlay that lowers the base's
> `default_risk` or drops a `c0` entry the base declared - the merge is a
> monotone meet, not a replacement - and a test fails if any audited
> `policies/*.policy.json` rates either change-harness workflow below C0. The
> text below is kept as the record of why it had to be closed, not as an open
> gap.

`extends: ./default` still resolves through `current_dir / value`
(`policy.py:126`) and can shadow a built-in when the consumer ships a file with
that name. This predates this ADR; it is **not** introduced by relaxing
`reuse-sha`, but it is the same class of defect and the relaxation makes it
reachable. `default.policy.json` carries no `protected_paths`, so the
`[*protected, *truth]` fold at `policy.py:604` is an empty set and does not
hold the floor either.

Closing it requires a merge rule of the form "an overlay may not lower
`default_risk` and may not delete a `c0` entry its base declared". That changes
policy-merge semantics and belongs in its own ADR. Until it lands, a consumer
that can write its own overlay can still author a floor.

## What this ADR does NOT solve

An exact pin made the executing code and the declared version the same value.
Relaxing it to a floor lets a consumer that is *behind* advance — but only
while it already executes code that understands the floor rule.

A consumer whose **executing code predates this ADR** cannot use it. LegacyPilot is
that case: `4e1536c` contains the hard equality, has no `root_establishment.py`,
and no `recovery`/`never-held` handling. A `root/` PR from it fails at
`check_lightweight_trust.py:302` before any establishment logic is reachable.
Measured four-scenario matrix (the first three all red on `reuse-sha`, only the
new code green):

```
4e1536c code + 4e1536c ref  -> 14/14 green   (the status quo)
4e1536c code + 3019a42 ref  -> reuse-sha red
4e1536c code + new uses:    -> reuse-sha red after merge
new code     + 3019a42 ref  -> 14/14 green
```

This ADR is therefore **necessary but not sufficient** for a consumer in
LegacyPilot's position. The remaining question — whether a deployment in that state
has any in-rule first movement, or whether change-harness must define a
first-bootstrap entry point that old code can already reach — is left open
deliberately. It needs its own ADR, and it is the honest blocker rather than
something to route around.

## Alternatives rejected

* **Hand-edit the consumer's pin.** Rejected: it is `.github/**` = C0 requiring
  a key that does not exist; and it moves the same deadlock one commit forward.
* **`reuse.ref` = any commit in a bare allowlist.** Rejected: with `extends`
  shadowing present, the selected commit's floor becomes self-classification.
  The set must be compiled in and every member must carry the universal floor.
* **Execute from the head tree.** Rejected: the reviewed PR chooses its
  reviewer. Red line.
* **Relax `check_lightweight_trust` alone.** Rejected: leaves the overlay
  shadow open and turns one PR into a self-granted downgrade.
