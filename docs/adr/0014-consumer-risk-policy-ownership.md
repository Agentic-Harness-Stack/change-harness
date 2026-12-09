# ADR 0014: The consumer owns its risk policy, and the root signs it

- **Status:** Proposed, 2026-11-28.
- **Classification of this change:** R3 (`docs/adr/**` plus `docs/adr/README.md`), **not C0**. No file under `root/`, `policies/`, `scripts/` or `src/` changes here.
- **Baseline:** every claim below was measured against `main` at `8862edf`
  (`tool(repo): make the worktree audit safe to actually run (#393)`), synced
  2026-11-28. Line numbers refer to that tree.
- **Related:** ADR 0004 (C0 minimization), ADR 0007 (root is per deployment),
  ADR 0012 (C0 names gate authority), ADR 0013 (the C0 approval path), issue
  #394.

## The question

ADR 0013 binds a C0 approval to `policy_digest`, and defines it as

```text
policy_digest = digest(json.load(base_tree/policies/change-harness.policy.json))
```

`root_approval.load_policy_from_tree()` (`src/change_harness/root_approval.py:85`)
reads exactly that one path and nothing else. `scripts/consumer_init.py:88`
lists `policies` in `ROOT_OWNED_PATHS`, and the bootstrap never writes a file
there. All seven consumer checkouts on this box have no
`policies/change-harness.policy.json`, and a real run on `final-consumer`
returns `{"ok":false,"error":"base-tree policy is missing: ..."}` (#394).

The builder hides the defect because `scripts/build_root_approval.py:129` falls
back to `--repo-dir` and every in-repo drill passes `--base-repo ../change-harness`.
So every rehearsal approved against the *harness's own* policy while the
consumer had none. The question the ADR has to settle:

**Whose file is the consumer's risk classification policy — the consumer's, or
the harness's — and who is allowed to write it?**

## What is actually true today (measured, not inferred)

| Fact | Where |
|---|---|
| The verifier reads `<base_tree>/policies/change-harness.policy.json` | `src/change_harness/root_approval.py:88-91`; `src/change_harness/verify.py:633` |
| The permit carries a `policy_digest`, already computed from the base tree | `src/change_harness/permit.py:186` (`policy["bundle_digest"]`), produced at `scripts/trusted_evidence.py:1592` from `digest(policy)` |
| The consumer gate classifies with its **own** classification policy | `.github/workflows/change-harness-enforce.yml:200` → `classify(paths, load_policy(policy_path))`, path from `inputs.risk_policy` or the mechanism's `policies/change-harness.policy.json` |
| `risk_policy` is already a first-class consumer input | `change-harness-pr.yml:44`, `change-harness-enforce.yml:63`, `consumer_init.py:1932` (`--risk-policy`), rendered into both caller workflows at `consumer_init.py:1262,1351` |
| Overlays are **add-only on safety**: `c0`, `protected_paths`, `truth_paths`, `r0`-`r3`, `source_paths`, `test_paths`, `dependency_paths` union; explicit C0 wins over any override | `src/change_harness/policy/policy.py:36-46`, `:145-175`, `:335-340` |
| But `default_risk` and `risk_overrides` are **last-writer-wins** | `src/change_harness/policy/policy.py:164-185` |
| The consumer's root authority already exists and is signed: `lightweight-policy.json` | `root/lightweight-policy.example.json`, checked by `scripts/check_lightweight_trust.py` in the consumer's `verify` job (`change-harness-enforce.yml:328-338`) |
| That document has no risk classification in it at all | `root/lightweight-policy.example.json` keys: `schema, epoch, root_fingerprint, valid_from, valid_until, reuse, apps, evidence, permit, constraints, external_tests, boundary_allowlist` |
| A stale ADR note says `zeren.policy.json` exists under `policies/` | `policies/README.md`; it is actually only `tests/fixtures/policies/zeren.policy.json` |

Two consequences follow immediately.

**First, ADR 0013's `policy_digest` is not the digest the permit carries, and
not the policy the consumer classifies with.** The approval digest is `digest()`
of the *harness's* policy; the permit's is `digest()` of the consumer's effective
policy. They can only ever agree if the consumer's effective policy is
byte-identical to `change-harness`'s. For any real consumer that is false, so a
correctly built and correctly signed approval fails with
`root-approval policy_digest does not match the base policy`. Today the earlier
error (`base-tree policy is missing`) hides this. Fix #394 by copying the
harness policy into the consumer and the next error appears; the C0 path is still
unusable.

**Second, a consumer policy can already lower the fail-closed default, and
nothing stops it.** Measured on `main@8862edf` with a consumer-shaped overlay
(`schema: policy-overlay/v0.1`, `extends: policies/change-harness.policy.json`):

```text
base default_risk: C0
merged default_risk: R0
src/change_harness/verify.py                  C0     <- unioned, safe
scripts/consumer_init.py                      C0     <- unioned, safe
policies/change-harness.policy.json           C0     <- unioned, safe
root/gates.lock                               C0     <- unioned, safe
.github/workflows/ci.yml                      C0     <- unioned, safe
src/product/feature.py                        R0     <- demoted
random/unknown.bin                            R0     <- fail-open
```

The explicit C0 union holds for named paths; the *unrouted* path no longer fails
closed, because `default_risk` is not in the additive set. That is the exact
hole a "consumer writes its own policy" answer has to close, and it is a
policy-engine bug (`policy.py`), independent of #394.

## Decision

**The consumer owns its risk classification policy. It is a file in the
consumer's own tree, its root principal signs it, and it is additive on the
safety direction. The harness keeps only the universal floor, and the approval
binds the file the consumer's own gate classified with.**

Five numbered parts.

### 1. Ownership: the consumer's file, the consumer's signature

- The classification policy for a consumer deployment is
  `policies/change-harness.policy.json` **in that consumer repository**, an
  overlay that `extends` the harness's shipped `default` policy. It is written
  by the consumer's root principal, under the consumer's own root ceremony
  (ADR 0007: the root is per deployment).
- `policies` therefore stays in `ROOT_OWNED_PATHS` (`consumer_init.py:88`).
  Root-owned here means *owned by that deployment's root principal*, not
  *owned by the harness*. The bootstrap refusing to write it is correct: an
  onboarding script must not author a constitutional file. The missing piece is
  that onboarding never tells the operator to create it, and no tool makes
  creating it possible.

### 2. The harness keeps the floor, not the answer

The harness ships two things and neither is a consumer's decision:

| Artifact | Role | Signed by |
|---|---|---|
| `policies/default.policy.json` | the universal floor: absolute C0 (`.github/**`, `root/**`, `.env`, keys, lockfiles, `conftest.py`, `.pth`, Dockerfile, …) | nobody; it is a template, and it is pinned in the mechanism checkout by `job.workflow_sha` |
| `root/lightweight-policy.example.json` | the consumer's authority document, already carrying `external_tests` and `boundary_allowlist` | the consumer's root, via `lightweight-policy.bundle` |

§2's floor is what makes §1 safe. A consumer overlay may name its own paths and
raise classes; it cannot demote anything in the floor, because the floor is
`c0` (additive) and `protected_paths`/`truth_paths` are folded into `c0`
(`policy.py:176-180`).

### 3. Binding: the approval binds the file the gate classified with

`policy_digest` becomes `digest()` of the **consumer's effective classification
policy**, resolved the same way the consumer gate resolves it — the overlay file
named by `risk_policy`, loaded through `load_policy()` so the merged document is
what gets hashed. That is the same object `trusted_evidence.py:1592` already puts
in the permit's `policy.bundle_digest` and `permit.py:186` copies into
`policy_digest`.

This is already true on the permit side. Only the approval side is wrong, and it
is wrong in two independent ways:

- `load_policy_from_tree(base_tree)` hardcodes `policies/change-harness.policy.json`
  and ignores `risk_policy`;
- it reads from `base_tree`, which for a consumer is either absent (#394) or the
  mechanism checkout (a third-party directory the consumer's gate never
  classified with).

The fix is one resolution function used by both the verifier and the builder:

```text
resolve_consumer_policy(repo_tree, risk_policy) -> (path, loaded_policy)
  path = risk_policy if set, else <repo_tree>/policies/change-harness.policy.json
  raise fail-closed if path is not a file
  loaded_policy = load_policy(path)
```

Then `policy_digest(approval) == digest(loaded_policy) == permit.policy_digest`
by construction, and the approval binds the exact document the risk class came
from. Which tree it is read from matters and is settled in §4.

### 4. Which tree: this is `policy_digest`'s `base_sha` problem

ADR 0013 §1 binds `base_sha` to the merge base, "so a PR that approves itself
against a tip that moved in the same second still fails closed". The same
argument applies to the policy file, and the answer must be the same:

- the policy is read from **the base tree** (`base_sha`), not from the PR head.
  A PR that edits the policy therefore does not classify itself, and the C0
  approval it would need is computed against the policy it cannot touch;
- in a consumer, `base_sha` is the merge base with that consumer's `main`, and
  the tree is the consumer's own checkout of it — the same tree the gate
  classifies from, because `change-harness-enforce.yml` checks out `ref: main`
  with `fetch-depth: 0` at `:311-315` and computes `EXPECTED_MERGE_BASE` before
  classifying. The two trees are one tree.

That removes `--base-repo` from the owner's flow entirely, which is the reason
the defect was invisible: `--base-repo ../change-harness` was how a rehearsal
plugged in a policy file that no consumer ever has.

### 5. The anti-self-widening property, in the policy engine

§1–§4 make the consumer the author. §5 is what keeps "author" from meaning
"author of its own exemption". Three rules, all in `policy.py`, all
implementation, none of them requiring the consumer to know harness internals:

1. **`default_risk` is add-only and may only rise.** `_ADDITIVE_LIST_FIELDS`
   controls lists; `default_risk` is a scalar merged last-writer-wins
   (`policy.py:164-185`). Make it `max()` by `RISK_RANK`, exactly as
   `risk_overrides` already takes `max()` across matched patterns (`:311-318`).
   A consumer may set `default_risk: C0`; it may not set `R0` over a `C0` base.
   This is the fail-open hole measured above.
2. **`risk_overrides` may only raise.** Today `_merge_policy` lets an override
   entry replace a base entry for the same pattern (`:170-185`). Make it
   `max(base_entry, overlay_entry)`. A consumer that wants `src/**` at R0 must
   get there because the base already said R0, not by overriding it.
3. **The floor cannot be reached by any consumer field.** `c0`,
   `protected_paths`, `truth_paths` are already unioned; after (1) and (2) no
   remaining field can demote. `packages.*_risk` fields are also last-writer-wins
   (`policy.py:127-137`); apply the same `max()` rule to them.

After §5, the strongest policy a consumer can write is: floor ∪ (its own C0
additions) ∪ (its own path classes, at or above the base). That is the whole
point of §1 — a consumer's own deployment decisions, bounded below by the
universal floor.

## Sub-question 1: which policy does `policy_digest` bind?

**After this ADR: the consumer's effective classification policy, loaded from the
consumer's base tree through `risk_policy`.** Before this ADR it nominally bound
the harness's own `policies/change-harness.policy.json` from whatever tree
`--base-repo` pointed at — in practice the harness's, in consumer drills, which is
why the mismatch never surfaced.

The important half of this answer: it binds a file **the consumer authored and
its own gate classified with**. Both sides of `policy_digest` (approval
recompute, permit value) then hash the same bytes, and "approved under one policy,
consumed under another" becomes checkable rather than nominal.

## Sub-question 2: can a consumer label everything R0 and skip C0?

Today, partly yes — the `default_risk` measurement above. And the answer to "then
what is the approval mechanism for?" is not "protection against the consumer":

- The root approval's job is to bind a *specific tree* to a *specific
  approval*. `head_sha`, `result_tree_sha` and `c0_paths_digest` already do that;
  `c0_paths_digest` is computed with the same `policy_digest`'s policy, so a
  change cannot move its own C0 set between approval and consumption.
- The consumer's root principal is the party whose interest
  `.github/**`/`root/**` protection serves. A consumer that labels its own gate
  wiring R0 is not defeating the harness; it is removing its own brake. ADR 0013
  §2's reason for keeping approvals out of the PR tree still applies (an agent
  can write PR files), and the floor (§2) is what prevents a *policy file* from
  doing the same thing to a *critical path*.
- The one thing the mechanism must never permit is a **change to the policy
  itself** being admitted under the policy it is changing. That is §4 (base-tree
  read) and it is already how `policies/**` is C0 in both the floor and the
  harness's own policy.

Which leaves one honest answer: a consumer can choose to run with a weak policy
for its *own* ordinary code. It cannot choose a weak policy for the paths the
floor protects, and it cannot use the policy to make a C0 change mergeable
without a root approval — because the approval binds the policy bytes, and the
policy bytes are read from the base tree.

## Sub-question 3: does `policies` in `ROOT_OWNED_PATHS` contradict consumer ownership?

No, once "root" is read as "deployment root" (ADR 0007 §1). `_owners_for()`
returns `REPLACE_WITH_ROOT_PRINCIPAL` for `policies` (`consumer_init.py:1029-1030`),
and the consumer's root principal is the consumer's own human. The line that needs
changing is not ownership but *reachability*: the bootstrap's `next_steps`
(`consumer_init.py:1663-1690`) never says "create `policies/change-harness.policy.json`
and sign it". That is the onboarding gap behind #394, not a contradiction in the
model.

## Options considered

Each row: does it stop a consumer from widening its own classification, and does
the consumer have to learn harness internals?

### Option A — harness owns the policy; consumers use it verbatim (status quo, repaired)

Copy `policies/change-harness.policy.json` into each consumer, keep
`load_policy_from_tree()` as is.

| Property | Value |
|---|---|
| Stops self-widening | **Yes, absolutely** — the consumer never writes it |
| Consumer must know harness internals | **Yes, maximally** — the policy names `src/change_harness/verify.py`, `upstream/**`, `profiles/**`, `AGENTS.md`, `docs/status.md`. A consumer's own `src/` files fall to `default_risk: C0` and every code PR needs a root approval |
| Fits the consumer's other inputs (`risk_policy`, `external_tests`) | No — those are consumer decisions, this is not |
| Costs | Consumer C0 traffic goes to 100% of code changes; every consumer must track harness policy changes by hand or drift silently |

Repairing #394 this way is cheap and wrong. It converts "C0 approval is missing"
into "C0 approval is needed for every source file", which no consumer operator
will sustain; the predictable outcome is that they fail-open `default_risk`
themselves, which §5 currently allows.

### Option B — consumer owns the policy; harness ships a template and signs nothing (proposed)

§1–§5 above.

| Property | Value |
|---|---|
| Stops self-widening | **Yes, bounded**: any consumer field is additive or max-merged against the floor (§5); the floor cannot be demoted |
| Consumer must know harness internals | **No**: the consumer writes an overlay that extends `default`; it names its own paths, never the harness's. `default_risk` is inherited |
| Fits `risk_policy` / `external_tests` | Yes — one place for consumer judgment, one place for consumer authority |
| Residual risk | A consumer can still set its own ordinary code to R0. That is a deployment policy, and the floor's protection of `.github/**`, `root/**` and keys is unaffected |
| Cost | `policy.py` merge semantics change (3 rules), so the merged-policy digest changes for existing overlays; parity corpus and the `policy_digest` recompute path must move together |

### Option C — two policies: harness floor (C0 only) plus consumer classification

`c0_paths_digest` and `policy_digest` are computed against a hardcoded,
harness-owned floor list; consumer overlays only choose R0–R3 for non-floor
paths. The approval binds the floor digest, never the consumer file.

| Property | Value |
|---|---|
| Stops self-widening | **Yes**, strongest form — the consumer file cannot affect a digest the approval reads |
| Consumer must know harness internals | Partly: they must accept that `.github/**`, `root/**` are C0 by floor and cannot be reclassified, which is reasonable, but the floor list becomes a second contract to version |
| Fits existing machinery | Poorly: `c0_paths_digest` is `digest(policy["c0"])` from one policy (`root_approval.py:109-125`); two policies means two digests in the approval schema, which is pinned in `spec/admission/schemas/root-approval.schema.json` and enforced by `check_trust_policy.py:344` — a schema change, not a bug fix |
| Residual risk | None of B's |
| Cost | A schema change plus a second policy document plus parity cases for both; ADR 0013 §1's "one document, unchanged" property is lost |

### Option D — no policy in the approval at all; bind `c0_paths_digest` only

Drop `policy_digest` from the recompute side and let `c0_paths_digest` and
`result_tree_sha` carry the binding.

| Property | Value |
|---|---|
| Stops self-widening | **No** — `c0_paths_digest` is computed from the same file; if the file is the consumer's and it can write it, the digest is self-consistent by construction |
| Consumer must know harness internals | No |
| Cost | Deletes a field ADR 0013 argued for ("Approve under one policy and consume under another"). It is not the field that fails; it is the *source* that is wrong |

### Rejected: keep `--base-repo` and document it

Rejected because it makes "point the approval builder at a directory outside the
consumer's repository" the supported flow. That is a second tree that the
consumer's gate never classified with, it silently mixes harness and consumer
policy, and it is exactly the shape of the rehearsal that hid #394.

## Recommendation

**Option B.** The consumer owns its classification policy; it is an overlay in
the consumer's tree, signed by the consumer's root as part of the existing
`lightweight-policy.json` ceremony; the harness ships only the universal floor;
`policy_digest` binds the consumer's effective policy read from the consumer's
base tree; and three merge rules in `policy.py` make every consumer field
additive or max-merged so the floor cannot be demoted.

Why not C, the strongest: it needs an approval-schema change for a problem the
merge rules already solve inside the current schema. ADR 0013 §1 is explicit
that the schema stays unchanged, and that property is worth keeping while the
consumer path is still being brought up.

Why A survives as a fallback only: it is a correct *security* answer and an
unusable *operational* one, and a policy that forces operators to fail-open is
how the fail-open hole got built in the first place.

## Should the policy go inside `lightweight-policy.json`?

Tempting, and rejected here — but the reason matters for #394's design.

`lightweight-policy.json` is already root-signed and already carries consumer
judgments (`external_tests`, `boundary_allowlist`). Putting the classification
policy there would make one signed document the whole consumer authority.
Two blockers, both measured:

1. Its schema is `change-harness/lightweight-policy/v0.1`, validated by
   `check_lightweight_trust.py:271` and by `evaluate_policy()`; adding a `policy`
   object is a schema version bump, and the document's own `checks` list is
   where the binding to the tree has to be added (`:312-314`). That is more
   surface than a merge-rule fix.
2. It is checked in the consumer's `verify` job, not in the classification path.
   `classify()` runs earlier, in `test` (`:200`), from a plain file. Making the
   classification depend on a signature means `classify()` learns about
   signatures, which ADR 0012 §1 says is the boundary of a different module.

So: the *authority* is a signed document; the *classification input* stays a
policy file whose bytes the signed document pins by digest. That is the same
division the harness already uses for `gates.lock` → `trust-policy.json`.

## Landing #394

Seven steps. Nothing under `root/` changes; §7 is the only pinned-file edit.

| # | Who | File | Change | Risk |
|---|---|---|---|---|
| 1 | implementer | `src/change_harness/policy/policy.py` | `default_risk` and `packages.*_risk` merge with `max()` by `RISK_RANK`; `risk_overrides` merges per-pattern with `max()`. Comment each site with the ADR reference | R2 |
| 2 | implementer | `tests/test_policy_overlay.py` | Three new vectors: overlay cannot lower `default_risk`; overlay `risk_overrides` cannot lower a base entry; unknown path under a lowering overlay is still C0. The existing `test_overlay_extends_default_and_applies_precedence` uses `risk_overrides` to *raise* (`src/legacy/**`→R0 over R2) — that still passes; the vector that lowers must be added | R1 |
| 3 | implementer | `src/change_harness/root_approval.py` | Replace `load_policy_from_tree(base_tree)` with `resolve_policy(base_tree, risk_policy)` per §3; the "missing" error names the resolved path **and** the `--risk-policy` remedy. Keep the message stable elsewhere | C0 |
| 4 | implementer | `src/change_harness/verify.py` (`_c0_approval_errors`, `:628-635`) | Thread `risk_policy` into the resolution; the permit's `policy_digest` becomes the comparison baseline, and the approval's value is compared to it (see note below) | C0 |
| 5 | implementer | `scripts/build_root_approval.py` | `--risk-policy` (default: `policies/change-harness.policy.json` inside `--repo-dir`); `--base-repo` becomes deprecated and prints a one-line warning when used; digest computed from the resolved policy | C0 |
| 6 | implementer | `scripts/consumer_init.py` | `next_steps` gains: create `policies/change-harness.policy.json` as an overlay extending `default`, then sign it in the root ceremony; no file is written (root-owned stays root-owned) | C0 |
| 7 | root owner | root ceremony → `lightweight-policy.json` (consumer) | Record `policy.digest` of the consumer's policy file beside the other pinned digests, so the signed authority document names the classification input by digest. **Consumer-side only**; the harness's own `root/` is untouched by this ADR | C0, consumer's root, not ours |

Step 4 detail: the approval document's `policy_digest` should be compared to
`permit["policy_digest"]` first, and to the recomputed digest second. Comparing to
the permit first means a disagreement is reported as "approval and permit were
built under different policies", which is the actionable sentence; comparing only
to a recomputation reports "does not match the base policy", which is the
sentence an operator cannot act on.

### How #394 gets verified inside this repo (necessary, not sufficient)

```powershell
python tools\check_encoding.py                      # exit 0
python -m unittest tests.test_policy_overlay        # includes the 3 new vectors
python -m unittest tests.test_root_approval         # includes the missing-policy vector
python -m unittest tests.test_verify                # C0 vectors unchanged
python -m unittest discover -s gate\admission-tests  # invariants unchanged
python scripts\policy_parity.py                     # merged digests still reproducible
python tools\live_pins.py --root .                  # both digests, exit 0
```

Plus one in-repo control: build an approval with **no** `--base-repo` against a
scratch tree whose `policies/` is absent, and require
`base-tree policy is missing` **with** the `--risk-policy` remedy in the message,
not a bare path.

## Verification checklist that must run on a real consumer repository

None of the above proves the consumer path. Every item below runs on a consumer
checkout, not on this repository, and each one fails today.

Setup: a consumer with `change-harness.yaml`, `root/lightweight-policy.json`
(+ bundle), and the generated `change-harness-pr.yml` / `change-harness-verdict.yml`.

| # | Do this on the consumer | Required result |
|---|---|---|
| 1 | `python -c "from change_harness.root_approval import load_policy_from_tree; ..."` against the consumer's base tree, with no `policies/` file | fails **and** the message names the remedy (`--risk-policy`), not just a path. This is #394's exact reproducer and it must now be actionable |
| 2 | Write `policies/change-harness.policy.json` as an overlay extending `default`, listing the consumer's own directories at R1/R2, and re-run (1) | succeeds; the loaded document shows the consumer's classes |
| 3 | Run `build_root_approval.py` with the default `--base-repo` (no override) | succeeds; the document's `policy_digest` equals `digest()` of the consumer's merged policy |
| 4 | Compare that digest to `permit.policy_digest` from a real `trusted_evidence.py` run on the same PR | **equal**. If these differ, the whole ADR is undone |
| 5 | Sign and upload, then run the consumer verdict on a PR that touches a consumer R2 file | `risk_class` is `R2`, no root approval demanded, gate green |
| 6 | Same PR but edit `root/lightweight-policy.json` | `risk_class` is `C0`; with no approval the verdict is red with `C0 change requires root approval` |
| 7 | Sign an approval for (6), upload it, re-run | green, and the report's nonce is recorded |
| 8 | Tamper: change `policy_digest` in the approval by one character | red with the specific reason; the constant error string is unchanged |
| 9 | Add `"default_risk": "R0"` to the consumer's own policy and re-classify a non-C0 path | the path is still C0 (floor via §5 rule 1). A consumer cannot fail-open by editing its own file |
| 10 | Add `risk_overrides: {"root/**": "R0"}` to the consumer policy | `root/**` is still C0 (union + max-merge) |
| 11 | Check out `final-consumer` and re-run item (1) | same actionable error; this is the box where the original failure was measured |
| 12 | Run the consumer's `verify` job with a policy file whose bytes changed after signing (`lightweight-policy.json` names digest D, file now differs) | red; classification input and authority disagree |

Item 4 is the one that decides whether the ADR is real. Items 9 and 10 are the
ones that decide whether it is safe. Items 11 and 12 are the ones that prove the
defect is closed rather than moved.

## Consequences

- `policy.py` merge semantics change, so **every existing overlay's merged
  document and digest changes** wherever it set `default_risk`, `packages.*_risk`
  or a lowering `risk_overrides`. `examples/adopters/doc-harness/doc-harness.policy.json`
  sets `default_risk: C0` over `C0` and `packages.dependency_risk: C0` over `C0`
  — unchanged. `tests/fixtures/policies/zeren.policy.json` is R2 and does not
  extend, so it is unaffected. Audit for others before landing; a consumer that
  was silently failing open will start classifying as C0, which is the intended
  breakage and must be announced in CHANGELOG.
- `--base-repo` stops being the normal path. In-repo drills keep working (its
  default is `--repo-dir`), but a drill that passes `--base-repo` now hashes a
  different document than production would, so the drill and the consumer path
  differ. That asymmetry is why #394 was invisible; the ADR records it so the
  next drill is written against the consumer shape.
- `policies/README.md` currently lists `zeren.policy.json` under `policies/`;
  the file is only a test fixture. That is a documentation defect found while
  measuring and is fixed with the implementation PR, not here.
- The consumer still cannot bootstrap a C0 approval end-to-end until a consumer's
  root principal runs the ceremony for `lightweight-policy.json`. That is
  ADR 0007's model, unchanged.

## Known gaps, stated

1. **No tool builds a consumer overlay.** §5 makes writing one safe; it does not
   make it easy. An `init_consumer_policy.py` that emits an overlay from
   detection is out of scope, and without it step 6's `next_steps` entry is
   advice, not a command.
2. **`--base-repo` deprecation is a warning, not a removal.** Removing it breaks
   every existing drill script in this repository's own history (ADR 0013 §6's
   step 2 is the documented example). Removal is a follow-up once the drills are
   rewritten to the consumer shape.
3. **Item 4 of the consumer checklist has never been run**, by us or by anyone.
   Before this ADR, no consumer could produce an approval at all (#394), so the
   equality has never held even once. It is a claim about `permit.py:186` and
   `trusted_evidence.py:1592`, both read, neither exercised end to end.
4. **The floor is a template, not a pinned artifact in consumer trees.** A
   consumer overlay that `extends: default` resolves `default` through
   `BUILTIN_POLICY_DIR` (`policy.py:81-100`) — that is, through the mechanism
   checkout at `job.workflow_sha`, which is correct, but nothing in the
   consumer's signed authority document names that SHA except `reuse.ref`. If
   `reuse.ref` is checked (it is, `check_lightweight_trust.py:302`), the floor
   is pinned. If that check is ever relaxed, the floor is whatever the mechanism
   checkout happens to contain.

   **Amended by ADR 0030.** The equality at `check_lightweight_trust.py:302`
   was relaxed to a floor: `reuse.ref` must name a commit in a set compiled
   into the executing commit, and be an ancestor of it. The warning above is
   why the relaxation was not shipped alone: `extends` could shadow a built-in
   policy, so a selected commit's floor was self-classification. The floor now
   comes from `AUDITED_REUSE_REFS` (a literal in the executing commit, every
   member carrying the universal floor, enforced by a test) rather than from
   the checkout's contents.

## Alternatives rejected, in one line each

- **Copy the harness policy into every consumer (A).** Every consumer source
  file becomes C0 and operators fail-open; not a security win because the
  fail-open hole (§5) is open either way.
- **Two policies and a new schema (C).** Correct, but it changes
  `root-approval.schema.json`, which ADR 0013 §1 explicitly keeps unchanged;
  the merge rules solve the same problem inside the existing schema.
- **Drop `policy_digest` (D).** The digest is not the defect; its source is.
  Removing the check hides the defect and loses "approved under X, consumed
  under Y".
- **Keep `--base-repo` as the documented flow.** It is a second tree the gate
  never classified with, and it is precisely the rehearsal that hid #394.
- **Put the classification policy inside `lightweight-policy.json`.** Requiring
  `classify()` to read a signature crosses ADR 0012 §1's boundary between
  classification and signature; pin-by-digest is the division already in use.

## References

- `src/change_harness/root_approval.py:85-95` — `load_policy_from_tree`, the hardcoded path
- `src/change_harness/root_approval.py:109-125` — `c0_paths_digest`
- `src/change_harness/verify.py:628-635` — where the verifier loads the base policy
- `src/change_harness/permit.py:186` — `policy_digest` in the permit
- `scripts/trusted_evidence.py:1592` — where that digest is produced
- `src/change_harness/policy/policy.py:36-46, :145-185, :311-318` — additive lists, last-writer-wins scalars, `risk_overrides` max-merge
- `scripts/consumer_init.py:88` (`ROOT_OWNED_PATHS`), `:1029` (root principal), `:1663-1690` (`next_steps`), `:1932` (`--risk-policy`)
- `.github/workflows/change-harness-enforce.yml:63, :200, :311-315, :328-338, :435`
- `.github/workflows/change-harness-pr.yml:44, :151`
- `policies/default.policy.json` — the universal floor
- `root/lightweight-policy.example.json`, `scripts/check_lightweight_trust.py:255-316`
- `docs/adr/0007-root-is-per-deployment.md`, `0004-c0-minimization.md`, `0012-cli-c0-boundary.md`, `0013-c0-change-approval-path.md`
- issue #394
