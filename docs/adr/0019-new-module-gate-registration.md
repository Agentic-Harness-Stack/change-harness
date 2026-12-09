# ADR 0019: Registering a new `src/change_harness/*.py` module in the gate lists

- **Status:** Superseded by ADR 0036/0040 (2026-12-09); the static allowlist is authoritative.
- **Classification of this change:** R0 (`docs/**`, `**/*.md`). This ADR changes no
  file under `src/`, `scripts/`, `policies/`, or `root/`. It decides a rule and
  specifies the assertions that enforce it; the code change it calls for is a
  separate C0 PR (§6).
- **Baseline:** every claim below was measured against `main` at `c15d24b`
  (`test(trusted): align the child-env tests with the deps-dir contract (#443)`),
  synced 2026-11-30. Line numbers refer to that tree.
- **Related:** ADR 0004 (C0 minimization), ADR 0012 (the CLI is C0 only where it
  carries gate authority), ADR 0013 (the C0 approval path), `#446` (onboard.py),
  `#448`/`#451` (receipt.py, onboard.py follow-ups), `#443` (CI dependency fix).

## The question

When a PR adds a new module under `src/change_harness/`, where does it have to be
registered so that `scripts/check_trust_policy.py` accepts it, and how do we
guarantee that *forgetting* to register it is a visible failure rather than a
silent pass?

Two lists look like they answer this:

- `GATE_SCRIPT_FILES` (`scripts/check_trust_policy.py:22`), the pinned set whose
  contents are hashed into `gate_scripts_digest` inside `root/gates.lock`.
- `GATE_R2_ALLOWLIST` (`scripts/check_trust_policy.py:117`), described in its own
  comment as "ordinary product modules ... tracked source but not gate-critical".

Both are consulted by `extra_gate_files`, and the intersection is empty by test
(`tests/test_check_trust_policy.py:341`). That single fact is the source of the
confusion this ADR resolves.

## Fact section — measured, not inferred

All commands were run from the worktree named, with the pins the CI step at
`.github/workflows/ci.yml:32-33` uses.

### Fact 1 — an unregistered new module fails closed, identically, in both PRs

`#446` head `b7d80a6`, worktree `D:\project\wt-t5-onboard-r30`:

```
$ python scripts/check_trust_policy.py --root-dir . --policy root/trust-policy.json \
    --gates root/gates.lock --trustees root/trustees.yaml \
    --evidence-pub root/trusted-evidence.pub --permit-pub root/trusted-permit.pub
{
  "ok": false,
  "failed": [
    "gate-scripts-extra"
  ],
  "missing": [],
  "extra": [
    "src/change_harness/onboard.py"
  ],
  "r2_allowlist_c0": []
}
```

`#451`, worktree `D:\project\wt-449-rebase`, head `55b6f7d` — byte-identical
payload, same single `extra` entry `src/change_harness/onboard.py`.

`#448` at its feature head `d66f11f`, worktree `D:\project\wt-448` — same shape,
`extra: ["src/change_harness/receipt.py"]`.

The failure is `gate-scripts-extra` and nothing else. That is the whole bug.

### Fact 2 — `onboard.py` is **not** in `GATE_R2_ALLOWLIST`

The brief for this ADR stated the opposite ("`onboard.py` 就在
`GATE_R2_ALLOWLIST` 里"). Measured:

```
$ python -c "import check_trust_policy as c; \
  print('src/change_harness/onboard.py' in c.GATE_R2_ALLOWLIST)"
False
```

`GATE_R2_ALLOWLIST` is exactly seven entries (`:117-127`): `__init__`, `audit`,
`cli`, `forge`, `github_forge`, `gitlab_forge`, `report`. `onboard.py` and
`receipt.py` are in neither list. So "#451 登记了也还得进 GATE_SCRIPT_FILES" did
not describe a registration that existed; it described an absence.

### Fact 3 — the policy, not the allowlist, is what makes a new module acceptable

`extra_gate_files` (`:238-267`) subtracts the allowlist, then filters the
remainder by `policy_is_c0(path, change_policy)` and returns only paths the
policy still calls C0. `policy_is_c0` (`:230-235`) is: explicit `c0` match →
True; else any `r3`/`r2`/`r1`/`r0` match → False; else
`default_risk == "C0"`. `policies/change-harness.policy.json` has
`default_risk = "C0"`, and `src/change_harness/onboard.py` and
`.../receipt.py` match no tier — so both are C0 by the backstop.

Measured on the same tree, isolating the two lists:

| Installation | `extra_gate_files(...)` | `gates.lock` re-sign | Verdict |
|---|---|---|---|
| new module, unregistered | `['.../newmod.py']` | none | **fail** |
| new module in **policy `r2`** only | `[]` | none | **pass** |
| new module in **policy `c0`** only, not `GATE_SCRIPT_FILES` | `['.../newmod.py']` | none | **fail** |
| new module in `GATE_R2_ALLOWLIST` only | (accepted) | none | **pass** |
| no policy file present | every non-allowlisted C0 src file | none | **fail** |

Run twice against real trees, not a synthetic unit:

- `#446` head with exactly one line appended to the policy's `r2` list returns
  `"ok": true`, `gate_scripts_digest` still `sha256:fa620969…`, no re-sign.
- `#448` final fix `fff550a` returns `"ok": true` on the untouched pin.

### Fact 4 — the digest check is blind to new modules, by construction

`gate-scripts` (`:385-386`) compares `gate_scripts_digest` against
`directory_digest(repo, GATE_SCRIPT_FILES)`. Because the digest is computed over
**the list's own members**, adding a file that is in neither list cannot change
the digest — the digest is a function of the list, not of the directory. Measured:
`directory_digest` before and after adding `newmod.py` to the tree is identical.
So "the digest still matches" is not evidence that a new module was considered.

Consequence: `GATE_SCRIPT_FILES` **cannot function as a registration gate for new
modules**. It pins the *content* of files already known to be gate-critical; it
has no statement about files that are absent from it. `extra_gate_files` is the
only mechanism that notices a new file, and it resolves the notice through the
**policy**, with `GATE_R2_ALLOWLIST` as a static, hand-maintained shortcut.

### Fact 5 — `#448` shows both halves of the rule, in order

`#448`'s commit chain on `feat/receipt-verifier`:

- `c1047c8` — "pin receipt.py and reclassify it as R2": adds `receipt.py` to
  `GATE_SCRIPT_FILES`, regenerates `gate_scripts_digest`, and **also** adds it to
  the policy's `r2`. That combination passes, but it is incoherent: a file pinned
  in `GATE_SCRIPT_FILES` is gate-critical by definition, and calling it R2 in the
  policy contradicts ADR 0004's rule that verification/evidence authority must be
  explicitly C0.
- `fff550a` — "classify receipt.py as C0 in the policy": moves `receipt.py` from
  `r2` to `c0`. Gates green (`ok: true`, measured at `fff550a`).

So `#448` was fixed by **two** coordinated edits — a pin and a policy change —
and the second edit exists only because the first implied the tier. The
"receipt.py and onboard.py are different bugs" framing is wrong. They are one
bug: *a new module arrives C0-by-backstop, and there is no single place that says
which of the two legitimate answers applies.*

### Fact 6 — the gate never ran in CI on these PRs

`ci.yml` runs `check_trust_policy.py` as the **last** step of the `test` job
(`:32-33`), after checkout, the boundary guard, `compileall`, unittest, runtime
smoke, upstream check, and plan check (`:19-31`). `verdict.yml` runs it inside
"Verify root trust policy" after a cosign install (`:347-355`).

The .pre-commit config (`.pre-commit-config.yaml`) installs `ruff-check` and
`compileall` only. It does **not** run `check_trust_policy.py`. No local hook
runs the gate. The first place the failure can surface is a fully-provisioned CI
job — which, on 2026-11-29, never completed: every job failed at provisioning in
2-3 s with `steps: []`, so the constraint was evaluated nowhere.

This is the load-bearing part of the story: the bug is not "people forgot to run
the gate". It is "the only place the gate runs is CI, and CI was down, and nothing
in the PR diff or the local toolchain said a new module had to be registered."

## Decision

**Adopt route C, single source of truth = the policy.** Reject A and B as
stated.

The rule:

1. **The risk tier of a new `src/change_harness/*.py` module is decided by
   `policies/change-harness.policy.json` and nowhere else.** The policy's `c0`
   and `r2` lists are the authority; `GATE_R2_ALLOWLIST` must stop being an
   independent authority.
2. **If the module carries gate/verification/evidence authority** (it computes what
   the verifier trusts, mints or checks an artifact the verifier reads, or is
   invoked by a gate script): list it in the policy's `c0` **and** in
   `GATE_SCRIPT_FILES`, and regenerate `gate_scripts_digest`. That is a C0 change
   and takes the C0 review path from ADR 0004 / ADR 0012 / ADR 0013.
3. **If the module is ordinary product code** (no gate authority): list it in the
   policy's `r2`. Do **not** add it to `GATE_SCRIPT_FILES`; do not re-sign. The
   `extra_gate_files` check accepts it because the policy says non-C0.
4. **`GATE_R2_ALLOWLIST` is reduced to a compatibility shim, then removed.** It
   currently holds seven paths that are all already in the policy's `r2`
   (measured). Keeping it as a second list is the "policy 判 C0、清单说 R2" two-headed
   problem this ADR exists to end. Concretely:
   - short term: derive it from the policy at import time —
     `GATE_R2_ALLOWLIST = tuple(p for p in policy["r2"] if p.startswith("src/change_harness/"))`
     — so the two cannot diverge;
   - the code PR (§6) does this; this ADR does not touch `scripts/`.
5. **`GATE_SCRIPT_FILES` keeps its current meaning**: the *content-pinned* gate
   files, whose hash goes into `gate_scripts_digest`. It is not, and must not be
   documented as, the registry of "all legitimate modules". Its comment at
   `:130-148` already says new C0 paths join it; that stays correct. What must
   change is the **perception** that membership is required for *any* new module
   — it is required only for C0 ones.

Why not A: "everything goes into `GATE_SCRIPT_FILES`" forces a root re-sign for
every ordinary helper module and makes `gate_scripts_digest` a tripwire on routine
work. It also contradicts ADR 0004's minimization: the pin list is meant to be
small and meaningful.

Why not B alone: "only the allowlist" leaves the list hand-maintained and allows
it to drift from the policy, which is precisely how a file can be R2 in the policy
and R2-in-name-only in the script. Deriving it from the policy (route C) is B's
acceptance behavior with A's fail-closed single-source discipline.

## Fail-closed assertions

"Forgot to register" must be a **visible, named failure**. The following are the
specific assertions the code PR (§6) must add. They are stated here as the
contract; none of them ship in this docs-only ADR.

- **A1 — every tracked `src/change_harness/*.py` is classified.** For each path
  matched by `src/change_harness/*.py` in the git index:
  `path in GATE_SCRIPT_FILES` **or** `path in policy["r2"]` **or**
  `path in policy["c0"]`. Violation message must name the file and print the two
  legal remedies. This turns `default_risk: C0` from a silent backstop into a
  loud one for `src/change_harness/`.
- **A2 — pin implies tier.** `GATE_SCRIPT_FILES ∩ src/change_harness/*` must all be
  `policy_is_c0 == True`. This is the `#448 c1047c8` bug (pinned while R2) caught
  by assertion instead of by review.
- **A3 — tier r2 implies not pinned.** The inverse: no path in the policy's `r2`
  that is under `src/change_harness/` may appear in `GATE_SCRIPT_FILES`. Together
  A2+A3 make the two sets a partition, so "which one?" has exactly one answer.
- **A4 — the allowlist is derived, not pasted.** A test asserts
  `set(GATE_R2_ALLOWLIST) == {p for p in policy["r2"] if p.startswith("src/change_harness/")}`.
  Any manual edit to the tuple that the policy does not match fails here.
- **A5 — new file is in the diff's awareness.** When a PR adds a file matching
  `src/change_harness/*.py`, at least one of the policy or `GATE_SCRIPT_FILES`
  must change in the **same** diff. This is the assertion that catches "the file
  arrived, nobody decided its tier" — the exact state of `#446` and `#451`.
- **A6 — the gate runs somewhere a human/agent will see it before a merge.** Add
  `check_trust_policy.py` (with the same args as `ci.yml:33`) to
  `.pre-commit-config.yaml`, `always_run: true`, `pass_filenames: false`, so a
  clone with `pre-commit install` fails at commit time on a new unregistered
  module. This is the "local can run the gate but nobody ran it" fix; it is a
  one-line hook, not a workflow change.

A1–A5 are fail-closed because each is a positive existential over the tree; a
missing entry makes the assertion false. A6 is fail-closed in practice because it
runs on every commit regardless of what changed.

## What happens to tonight's PRs

- **`#448` (receipt.py)** — fixed at `fff550a`, gates green (`ok: true`,
  measured). Under this ADR the final state is correct: `receipt.py` is `c0` in
  the policy and pinned in `GATE_SCRIPT_FILES`, which is rule §2. Nothing further.
  The intermediate `c1047c8` (pinned + R2) was the incoherent state; A2 now
  rejects it. No action beyond landing `fff550a`.
- **`#446` (onboard.py, `b7d80a6`)** — `onboard.py` is a CLI-facing helper that
  orchestrates onboarding steps; it does not compute what the verifier trusts and
  is not read by a gate script. Under §3 it is **ordinary product code**: its
  remedy is **one line** — add `src/change_harness/onboard.py` to the policy's
  `r2` list. No `GATE_SCRIPT_FILES` edit, no `gates.lock` re-sign. Measured on
  `b7d80a6`: that single edit flips the gate to `"ok": true` with
  `gate_scripts_digest` unchanged. If maintainers judge it C0 instead, the rule
  then requires both a pin and a `c0` entry — but the gate's own words ("R2
  module", not "verifier") point to `r2`. **Recommended: r2 + one line, separate
  C1-ish fix PR, not folded into #446.** `#446` stays the T5 delivery; the
  registration fix rides with it or lands immediately after.
- **`#451`** — same file, same fix; whichever of `#446`/`#451` lands first carries
  the policy line, the other rebases to no diff.

## Why this was missed — and the detection to add

The sequence was: `#446`/`#451` opened with a new module; `check_trust_policy`
would have failed `gate-scripts-extra` as the **last** step of the CI `test` job;
but the `test` job never ran a step, because provisioning failed in 2-3 s
(`steps: []` on every job). The `fix(check...)` commits for `#448` were written by
hand, not forced by a red check. So:

- The only place the constraint existed was CI, which was down.
- The local toolchain (`.pre-commit-config.yaml`) checked syntax and lint, not
  trust policy, so a commit that added an unregistered module looked clean.
- The failure string `gate-scripts-extra` is accurate but opaque; a red sea of
  jobs gave no signal that *this specific* gate was the reason.

Detection to add, in priority order:

1. **A6** — run `check_trust_policy.py` in pre-commit. Single highest-value item;
   converts "CI is down, nobody knows" into "commit refused, message says why".
2. A small `scripts/check_gate_registration.py` (or the assertions A1–A5 inside
   `check_trust_policy.py`) that emits, for an offending file,
   `"src/change_harness/X.py is new and unclassified: add it to policy r2, or to
   GATE_SCRIPT_FILES + policy c0 and re-sign gate_scripts_digest"`. The remedy in
   the message is the fix; today the message only says "extra".
3. A CI job that asserts the gate **ran to completion** (not merely "the workflow
   exists"): a status step that fails if the provisioning step produced no `steps`.
   This would have made last night's outage itself red with a distinguishable
   cause, instead of masking two real gate failures.

## Consequences

- One decision point (the policy) for a new module's tier; one consequence
  (either a pin+re-sign, or nothing).
- Routine helper modules need no root signature — preserves ADR 0004's intent.
- `GATE_R2_ALLOWLIST` stops being a drift source; A4 makes divergence a test
  failure.
- Cost: the policy gains a line per new module. That is the price of a single
  source of truth, and it is one line.
- Follow-up PR (§6, C0/R3 depending on whether `scripts/` is touched): implement
  A1–A5 in `check_trust_policy.py` + its tests, derive `GATE_R2_ALLOWLIST` from
  the policy, and add the pre-commit hook (A6).
