# ADR 0018: A test removal is a C0 decision with evidence, not a silent gate failure

- **Status:** Deferred by ADR 0040 (2026-12-09); no authorized_removed_ids implementation.
- **Terminology (ADR 0045 target):** `result_tree_sha` below means the
  candidate/landing tree for a merge-queue landing; the current direct path uses
  the PR head tree, where they coincide.
- **Classification of this change:** R0 (`docs/**`, `**/*.md`). This ADR changes no
  file under `src/`, `scripts/`, `policies/`, or `root/`. The mechanism it
  specifies is implemented by later PRs, each of which reclassifies as C0/R1 per
  ADR 0004 / ADR 0012 and needs the matching review.
- **Baseline:** measured against `main` at `c15d24b`
  (`test(trusted): align the child-env tests with the deps-dir contract (#443)`),
  synced 2026-11-30 03:46 +0800 (`git rev-list --count main..origin/main` = 0).
  Line numbers refer to that tree.
- **Supersedes:** ADR 0015 (branch `probe/adr15-delete-test`, commit `b6b9019`,
  never merged). 0015 concluded that deleting a test is C0 and that the gate
  should therefore have *no* leaf that lets a removal through. This ADR keeps
  the first half and rejects the second: the C0 approval path built by ADR 0013
  landed after 0015 was written, so "C0" no longer means "impossible".
- **Related:** ADR 0013 (the C0 approval path), ADR 0016 (structural skips,
  rejected and recorded — this ADR adopts its *shape* argument and rejects its
  *mechanism*), ADR 0012 (the CLI is C0 only where it carries gate authority),
  ADR 0004 (C0 minimization), issue #443.

## The question

`scripts/trusted_tests.py` collects the expected test-ID set from the **base**
tree and reports any base ID absent from the head tree as a removal:

```text
removed = expected_ids - actual_ids
if removed: failed = 1
```

The R1 consumer (`trusted_evidence.py:504`, `R1_TEST_INTEGRITY_FIELDS`) rejects
that field a second time, and also rejects any committed deletion of a
`tests/` file. So a PR that drops one obsolete test can never be green,
whatever its reviewers decide.

That is the right default and the wrong absolute. When a test is genuinely
orphaned — the code it asserted was removed, or the assertion moved to a job
that can run it for real — deleting it is the honest action, not evasion. The
gate exists to make that a **decision with a name on it**, not to make it
impossible. #443 (`b79e10c`, `test(launcher): drop orphan launcher-lookup
suite`) forced the point: three tests
(`LauncherLookupTests.test_finds_a_launcher_in_the_isolated_deps_dir`,
`test_returns_none_when_neither_place_has_one`,
`test_windows_layout_uses_scripts_not_bin`) plus a `tests/` file were deleted
and the PR merged through a root-signed C0 approval. That worked, but it worked
by proving the removal was *too big to go through the normal door*, not by the
removal being authorized as such. It is not a reusable mechanism: the next
author inherits "find the owner, get a signature" with no artifact that says
what was approved.

## What is true in the code (measured on `c15d24b`, not inferred)

1. **`expected_ids` is one flat list with no provenance.** `trusted_tests.py`
   builds `core_manifest` from the base tree, executes the head tree's suite,
   and compares. Nothing in the evidence records *why* an ID was expected —
   only that it was.
2. **Removal is a hard fail in the producer.** `run_trusted_tests` sets
   `counts["failed"] = max(failed, 1)` and `counts["passed"] = 0` when
   `removed_ids` is non-empty (the same branch that handles `weakened_ids`).
3. **The consumer re-rejects it for R1.** `validate_r1_oracle` refuses a
   non-empty `removed_test_ids` and refuses a `tests/` file with status `D`.
   That is the R1-only path; a C0 change takes the *other* door
   (`verify_documents` refuses C0 outright without a root approval), so in the
   #443 shape the test evidence was never the thing that decided the merge.
4. **A C0 approval already binds the exact tree.** `root-approval/v0.1`
   (ADR 0013) binds `repo`, `base_sha`, `head_sha`, `result_tree_sha`,
   `c0_paths_digest`, `policy_digest`, `epoch`, a short TTL and a nonce, and
   is verified against the root key pinned in `root/gates.lock`. It is
   recomputed, never trusted, and it is already accepted for `scripts/**`,
   `tests/**` is R1, and the removal of a test file plus the recomputed
   `root/gates.lock` pin is what makes a deletion C0 in practice.
5. **`policies/**` is C0 and is read from the base tree.** ADR 0016's Fact 4
   relies on this; the same fact is why any new declaration surface belongs in
   the base-tree policy, not in the PR.
6. **There is exactly one place where "removed" becomes a verdict** and it is
   the producer; the consumer only re-checks the R1 slice.

## Decision

**A test removal is permitted if and only if it is authorized by a signed C0
root approval that names the exact removed IDs and the exact base commit, and
that approval is recorded in the evidence bundle as its own distinguishable
state.** "Removed" stays a distinct status; the authorized subset is carved out
of it and never folded back in.

Concretely, six rules:

1. **The verdict gains a third state, not a flag.** Per run, each removed ID is
   classified into exactly one of two disjoint lists:
   - `authorized_removed_ids` — the ID is named in a verified approval's
     `removed_test_ids`, *and* the approval verified;
   - `removed_test_ids` — everything else.

   The gate is green only when `removed_test_ids` is empty **and** the two
   lists are a partition of the *consumer's own* removal set — not of anything
   the producer reports. The consumer recomputes
   `expected = set(base_test_ids) - set(head_test_ids)` from the two full ID
   lists and asserts
   `set(authorized_removed_ids) | set(removed_test_ids) == expected` **and**
   `set(authorized_removed_ids).isdisjoint(removed_test_ids)`.

   An `isdisjoint` check on the producer's two fields alone is *not enough*: a
   producer that emits `[]` for both fields passes it trivially. Checking the
   union against a set the consumer computed itself is what makes a missing
   field, an extra ID, or a dropped ID fail. `removed: 1` is never followed by
   "but the flag was set".

2. **The authorization is data the PR cannot carry.** The approval is an
   artifact, not a file in the tree (ADR 0013 §2): it is built with
   `build_root_approval.py`, signed offline by `ch root sign`, and attached to
   the run. A file in the PR is a file an agent can write; a file in the
   artifact is one the runner wrote after a person's key touched it.

3. **The authorization binds the specific IDs, the specific base, and the
   specific tree.** Three bindings, each independently sufficient to refuse:
   - **The IDs**: the approval names the removed test IDs. The producer is
     handed the set and may only classify IDs in that set as authorized. A
     test ID that appears in the approval but was *not* removed is a stale
     entry — see rule 5 for what a stale entry does and does not do.
   - **The base**: `base_sha` must equal the base the producer uses. A
     previously-signed approval cannot be re-used against a later base where
     the same ID happens to exist — the ID set may be the same and the tree
     behind it may not be.
   - **The tree**: `result_tree_sha` and `head_sha` must be the PR's. This is
     the existing ADR 0013 contract and it is now load-bearing for deletions
     too: the approval authorizes *this* PR, not "deletions in that area".

4. **Nothing is silent.** The verdict/artifact always records, for each
   authorized removal: the test ID, the base `sha`, the `root_key_id` that
   signed, the approval's `nonce`, and the free-text justification the owner
   wrote into the document. A green verdict whose evidence does not carry that
   record is not green. A consumer that cannot find the reason treats the
   removal as unauthorized.

5. **Fail closed, at every step.** Each of the following is a *failure*, never
   a warning:
   - approval document present but the bundle is missing;
   - bundle present but signature does not verify against the key pinned in
     `root/gates.lock`;
   - `root_key_id` is not the pinned trustee's;
   - `base_sha` / `head_sha` / `result_tree_sha` disagree with the run;
   - `epoch` disagrees with `root/revocations.json`;
   - the approval is expired (TTL is capped at 72h by `MAX_TTL` already);
   - the approval's ID set does not cover a removal;
   - the approval names at least one ID that is not removed **and** names no
     ID that is (a stale entry, plus zero real hits) — the empty-effect rule
     in rule 5;
   - the producer's two-list partition does not cover the removal set;
   - **the head `tests/` tree could not be read at all**
     (`trusted_tests.py:787-788`, `:794-795`). On those two paths the producer
     returns `[], list(base_ids), [], "..."` — the entire base set is reported
     as removed, and `authorized_removed_ids` is empty, so
     `len(authorized) + len(unauthorized) == len(removed)` holds *by
     construction*. That is an unreadable tree wearing the shape of a valid
     removal set, not a real one: the consumer must treat it as a failure and
     the diagnostic must name the cause (archive failure / manifest build
     failure), never report it as "removed 27".

   "Approval unavailable" is not "authorized". It is also not "unauthorized
   for a different reason" — the failure reason names which of the above
   applied, per the repo's one-value-one-meaning rule.

   **The single rule on stale entries**, referenced by every other section:
   *a stale entry on its own does not cause failure; but an approval that
   names zero real deletions (every named ID is stale) is refused outright, so
   a "blank-signed" approval cannot be reused for an unrelated purpose.*

6. **The threshold is a root signature, not a JSON file.** Reusing the existing
   approval chain is what keeps "write a file, delete a test" out of reach. The
   approval lives outside the repo, is signed by the offline key, and is
   checked against `root/gates.lock`. An agent that can run tests cannot mint
   one; an agent that can write files in the repo cannot write one into a
   place the verifier reads. This is ADR 0012's split (the CLI is not gate
   authority) applied to deletion: the CLI can *build* the document, only the
   key can *sign* it.

### Why not a new schema

ADR 0013 §1 chose `spec/admission/schemas/root-approval.schema.json` as the one approval
shape. This ADR adds one field to it, `removed_test_ids: [str]`, with
`minItems: 0`, and **does not** create `change-approval/v0.2`. One schema, one
verifier, one guard (ADR 0003: reuse proven primitives). An approval that names
no removed IDs is valid for any other C0 reason; an approval that names IDs is
valid *only* when every named ID really is removed and the whole removal set is
covered. Stale entries are handled by the single stale-entry rule in rule 5:
by themselves they do not invalidate the approval.

### Why this shape and not ADR 0016's

ADR 0016 proposed a `structural_skips` list in the base-tree policy, matched by
ID, exact reason, and a pinned skip-site digest. It was rejected because the
skips turned out to be fixable and a permanent policy-editable excuse channel
is a hole. The same objection applies here with the same force: a
`policy.allowed_removals` list, read from the base tree, would be a permanent
channel that outlives the PR that motivated it, and it would be a different
mechanism for a different question on the same resource.

The difference that matters: **remove-list in policy** is a standing permission
(keyed by ID, no PR binding); **approval** is a per-PR, signed, expiring, tree-
bound permission. Deletion has a specific tree that wanted it; a standing list
does not. So this ADR takes 0016's *invariant* (two disjoint classes, consumer
checks the partition) and rejects 0016's *channel* (policy data).

## Alternatives rejected

**A — keep the current hard fail and document that deletion requires the owner.**
This is ADR 0015's position and it is the status quo. It is honest about the
constraint but not about the mechanism: a rule that says "no" and then has an
implicit "except if the owner signs" is a rule with an undocumented escape. #443
proved the escape exists and is used; leaving it undocumented means the next
deletion is either blocked indefinitely or goes through a root ceremony whose
scope the author has to guess. **Rejected: it is the problem, not a solution.**

**B — a `policy.json` `allowed_removals` list, read from the base tree.**
ADR 0016's mechanism, re-aimed at deletions. Would work; requires no new signing
step. **Rejected**: it is a standing permission with no base binding — once an
ID is on the list, *any* future PR at *any* base may delete it, and a PR that
moves the test to a different base inherits the permission. That is exactly the
"permanent channel" 0016's post-mortem calls a hole. It also puts a
gate-authority decision in a file that is C0 but *re-editing* is the only audit
trail — no per-decision record, no expiry, no nonce.

**C — a special commit message / PR label `test-removal-approved`.**
Cheapest. **Rejected**: a label is a string a `gh` call with a token can set and
a commit message is a string a PR author writes. Neither is bound to the tree,
the base, or a key. It would reduce the threshold to "whoever can push".

**D — allow removal when the reviewing attestations reach quorum, signed.**
ADR 0002's reviewer model already signs attestations; requiring two
independent approvals *on a tests/** diff* would reuse that. **Rejected** for
this ADR: reviewer attestations answer "is this change reviewed", not "is this
specific coverage allowed to stop existing". The two questions must not share
a value (the repo's differentiation rule). It stays the right answer for
non-deletion review and can be *added* to a future deletion PR as a second
gate without changing this one — see the risk list's "two-layer" note.

**E — keep a permanent `removed_test_ids` in the evidence and let the reviewer
of the PR decide.**
**Rejected**: evidence is data, not authority. A reviewer who merges is not
signing a specific removal; an owner who signs an approval is. The gate would
have no way to distinguish "merged because the reviewer read it" from "merged
because the reviewer did not".

## Reference implementation (design only, not a patch to `scripts/`)

This section is specification. The actual change touches `scripts/**`,
`spec/**`, and `tests/**`, which recomputes `root/gates.lock` pins; it must be
a separate C0 PR after this ADR is accepted (ADR 0004, ADR 0012).

### 1. `spec/admission/schemas/root-approval.schema.json`

Add to `properties` and to `required`:

```json
"removed_test_ids": {
  "type": "array",
  "items": {"type": "string", "pattern": "^[A-Za-z_][A-Za-z0-9_]*(\\.[A-Za-z_][A-Za-z0-9_]*)+$"},
  "minItems": 0
}
```

`schema.additionalProperties` is already `false`; a producer that writes the
field without the schema bump is rejected by `_schema_errors` (it refuses
unknown keys). The field is *required* (empty list is fine) so an old
approval, which lacks the key, is refused rather than read as "no removals
approved" and then re-used after a schema bump — the whole point is that a
document that predates this mechanism *cannot be used as a removal approval*,
so it must fail shape, not fail a semantic check.

The strict subset validator in `root_approval.py:_value_errors` supports the
types `string`, `integer`, and `object`, and the keywords `type`, `const`,
`pattern`, `minimum`, `minLength`, `format`, `additionalProperties`, `required`,
`properties`. **There is no `array` branch and no `items`/`minItems` support at
all** (`root_approval.py:246-303`). Adding `minItems` alone is therefore not
enough and is not a one-line change:

- `_value_errors` (around `:246`) must gain an `elif expected_type == "array"`
branch that checks `isinstance(value, list)` and recurses into `items` for each
element;
- `supported` (around `:237`) must grow `items` and `minItems`.

Without the `array` branch the sub-validator hits the `else` at `:301-304` and
raises `RootApprovalError("... uses unsupported type 'array'")`. Because
`approval_errors` calls `_schema_errors` at `:477` with **no surrounding try**,
that raise escapes as an uncaught exception rather than a validation error: the
verifier crashes instead of refusing. The implementing PR must add the branch,
not just the keyword. The size of this change is recorded in Consequences;
it is the largest single edit in the implementing PR.

### 2. `scripts/trusted_tests.py`

The producer is where "removed" becomes a verdict. Changes:

```python
# new: read the approved ID set from the run's approval (path injected by the
# workflow, never by the PR)
def _authorized_removals(
    approval_path: Path | None, *, base: str, head: str
) -> tuple[set[str], dict | None, str | None]:
    """Return (approved_ids, record, error).

    `error` is not None when an approval was offered and could not be used.
    An absent approval is `(set(), None, None)`: no approval means no
    authorization, not a failure of this function -- the failure is that the
    removal set is non-empty, downstream.
    """
    # read document + bundle; parse with root_approval.read_document;
    # verify base/head/result_tree/epoch/key/signature exactly as
    # root_approval.approval_errors already does (reuse, do not copy);
    # return the document's removed_test_ids and a compact record:
    #   {"root_key_id": ..., "nonce": ..., "justification": ...,
    #    "approved_at": ..., "approved_ids": [...]}
    ...
```

Then in `run_trusted_tests`, replace the single `removed_ids or
weakened_ids` hard-fail with a split:

```python
# A failed setup means base_test_ids is empty (see the setup_failed branch
# below), which would make every consumer-side removal set empty. Refuse
# before any approval logic runs.
if counts.get("setup_failed"):
    counts["failed"] = max(int(counts.get("failed") or 0), 1)
    counts["passed"] = 0

approved_ids, approval_record, approval_error = _authorized_removals(
    approval_path, base=base, head=head
)
if approval_error is not None:
    counts["approval_error"] = approval_error
    counts["failed"] = max(int(counts.get("failed") or 0), 1)
    counts["passed"] = 0
else:
    authorized = sorted(set(removed_ids) & approved_ids)
    unauthorized = sorted(set(removed_ids) - approved_ids)
    counts["authorized_removed_ids"] = authorized
    counts["removed_test_ids"] = unauthorized          # renames the old field's meaning
    counts["removal_approval"] = approval_record       # None when no approval offered
    if unauthorized or weakened_ids:
        counts["failed"] = max(int(counts.get("failed") or 0), 1)
        counts["passed"] = 0
```

Two things must not change:

- `expected_ids` and `expected_digest` keep their meaning: the **full** base
  set. Authorized removals are reported and consumed as a carve-out from
  `removed_test_ids`; `expected_ids` is never shrunk, so a consumer that reads
  only `expected_ids` (the admission path, which does not know about
  approvals) still sees the truth.
- `weakened_test_ids` never gains an authorization class. Weakening a test's
  assertion count is a different fact from deleting it and this ADR does not
  touch it. A future ADR may, but it must not ride on this field.

The CLI grows `--removal-approval <path>` (directory holding
`root-approval.json`, `root-approval.json.bundle`, `pr.json`). The path is
supplied by the workflow, not the PR; the workflow supplies it only when the
approval artifact for this run exists.

### 3. `scripts/trusted_evidence.py`

`validate_test_evidence` gains the partition check, mirroring
`validate_r1_oracle`'s existing refusal but split:

```python
base_ids = tests.get("base_test_ids")
head_ids = tests.get("head_test_ids")
authorized = tests.get("authorized_removed_ids")
unauthorized = tests.get("removed_test_ids")

# 1. Setup must have succeeded. A failed setup reports empty base_test_ids,
#    which would silently make every removal set below empty.
if tests.get("setup_failed"):
    errors.append("trusted tests: setup failed; removal partition undefined")
    return errors

# 2. All four must be lists of strings.
# 3. The consumer computes the removal set itself; it does not trust the
#    producer's two fields to be the whole story. An isdisjoint check on the
#    produced pair passes trivially when both are [].
expected = set(base_ids) - set(head_ids)
reported = set(authorized) | set(unauthorized)
if reported != expected:
    errors.append(
        "trusted tests: removal partition does not cover the removal set "
        f"(missing: {sorted(expected - reported)[:5]}, "
        f"extra: {sorted(reported - expected)[:5]})"
    )
if not set(authorized).isdisjoint(unauthorized):
    errors.append("trusted tests: an ID is both authorized and unauthorized")

# 4. Every authorized ID must appear in base_test_ids (you cannot authorize a
#    removal of something that was not there).
# 5. When authorized is non-empty, tests["removal_approval"] must be a dict
#    with root_key_id, nonce, justification, approved_ids; and every
#    authorized ID must be in approved_ids.
# 6. Only unauthorized blocks: errors.extend(refuse(unauthorized))
```

Note the two paths that make step 3 insufficient on its own: a head `tests/`
tree that could not be read (`trusted_tests.py:787-788`, `:794-795`) yields
`base_test_ids` non-empty and `head_test_ids` empty, so `expected` is the whole
base set and the partition is *satisfied*. Step 1 does not catch it (setup
succeeded); the producer's `error` field does. The consumer must therefore also
refuse when the producer reported a `tests`-unreadable error, and must surface
that error rather than the resulting count.

`validate_r1_oracle` (the R1 path) keeps its strictness unchanged: it must
continue to read `removed_test_ids` as "unauthorized removals" — which is what
the rename makes true — and it does not consult approvals, because an R1 PR
that deletes a test file is a C0 change in practice and takes the C0 door.

### 4. `scripts/ci_evidence.py` and the verdict workflow

- `ci_evidence.py` reports the split pair in the reasons block (the "removed"
  reason names only unauthorized IDs; authorized ones are listed as an
  `authorized removals: <ids> (signed by <root_key_id>, nonce <..>, why:
  <justification>)` line). It must never read `removed_test_ids` as the full
  removal set.
- `verdict.yml` resolves the approval artifact once, next to where it already
  resolves the C0 approval, and passes the same directory to the trusted-test
  producer. No new job, no new secret, no new service.
- `spec/admission/schemas/evidence-bundle.schema.json` (or wherever the test block is
  pinned) gains `authorized_removed_ids`, `removal_approval`. `removed_test_ids`
  keeps its type and shrinks its meaning to "unauthorized".

## Compatibility

### Does the root/approval flow change?

**One schema field, one verifier check, one real code change in the verifier.**
The owner's flow is unchanged: build the document, inspect it, sign offline,
upload. The only difference the owner sees is one extra argument to
`build_root_approval.py` — proposed as `--removed-test <id>` (repeatable) —
which writes `removed_test_ids`.

Existing approvals do **not** "continue to work as ordinary C0 approvals"
across the schema bump in any partial sense. The exact semantics
(`root_approval.py:218-224` shape checks, `:480-481` early return) are:

> An old approval is usable after the schema adds a required field only if its
> shape still satisfies the enlarged schema — i.e. only if it was re-signed to
> carry the field. `approval_errors` collects shape errors first and
> **returns immediately at `:480-481` on any shape error**, before `_target_errors`
> or any semantic check runs. So a document that fails shape is rejected
> wholesale; there is no "partially valid" state, and an old approval is
> unusable for *every* purpose — not just removal — until it is re-signed.

That is a one-time cost of the schema bump; it is bounded because approvals
are short-lived (TTL ≤ 72h) and any approval in flight expires on its own. If a
grace period is wanted, the alternative is to keep `removed_test_ids` optional
and let the semantic check treat "absent" as "no removals approved"; this ADR
prefers the required field because "missing" and "empty" would otherwise be
two spellings of one meaning, which is the thing the repo's differentiation
rule forbids.

**The build step cannot check this today.** `build_root_approval.py:116-129`
computes the base from `--base` / `--head` / `--main` and `rev-parse`s the head
tree, but it never materializes the base's `tests/` and never builds a base
manifest. So a "would it verify" refusal over the *removed set* is **not
implementable in the builder as it stands**, and this ADR does not claim it is.
Two honest options for the implementing PR:

1. **Root confirms by hand** (the default): the builder records the named IDs
   and the justification; the root operator is responsible for confirming they
   are really removed at the base. That is a paperwork guarantee, not an
   automated one, and the ADR says so.
2. **Builder materializes the base tree**: checkout/extract `--base`'s `tests/`,
   build its manifest, and refuse any `--removed-test` not present in the base
   and still present at head. This is a real feature (a base-tree materializer
   and a manifest build in the builder), not a flag, and it belongs in the
   implementing PR's Landing steps if the maintainers want it enforced at build
   time.

What the builder *can* keep is cheap and already in the same spirit as the
existing `--head == HEAD` / merge-base refusals: refuse a `--removed-test` value
that does not match the ID pattern the schema will enforce, and refuse an empty
`--removed-test` (use no flag, not an empty set of IDs, to mean "no removals
approved").

### Does #443 need a retroactive approval?

**No, and it must not get one.** `b79e10c` is merged. It was a C0 change with
a root-signed approval under ADR 0013's rules as they stood; it is a fact of
the base tree, and the base tree is what every future PR is diffed against. A
retroactive `removed_test_ids` would be an artifact that names a head the
upstream merge already replaced — nothing would consume it, and it would be
exactly the "evidence as decoration" this ADR rejects.

What #443 *does* need is a record that this ADR exists and that the three
`LauncherLookupTests` IDs are no longer expected by the gate. That is already
true: `main` at `c15d24b` has no `tests/test_launcher_lookup.py`, and the base
manifest is built from `main`. The mechanism this ADR defines starts at the
first post-merge deletion, not at #443.

### Does the R1 path change?

No. `validate_r1_oracle` keeps its current logic and its current name; the
rename of the producer's field makes its existing `errors.append(...removed_test_ids...)`
message accurate instead of likely-inaccurate. An R1 PR that deletes a test
file and does not touch any C0 path is *not* a C0 change by classification; it
is a change the R1 path refuses, and it should stay that way, because the
deletion of an entire `tests/` file is a larger claim than the deletion of an
ID. If a future need arises for that, it is a separate ADR.

## Consequences

Positive:

- A PR that deletes an orphan test has a documented path: name the IDs, get
  the owner's signature, attach it. The path is per-PR, expiring, base-bound,
  and recorded.
- The gate's output stops conflating "removed" with "removed and unauthorized".
  The two-list partition is the skip-rule invariant (one value, one meaning)
  applied to deletions.
- #443's shape — root ceremony for a deletion — becomes the *normal* shape
  instead of an exception that future authors have to rediscover.
- No new service, no new dependency, no new secret. The mechanism reuses
  `build_root_approval.py`, `root_sign`, the pinned key in `root/gates.lock`,
  and the artifact upload path that already exists.

Negative:

- The approval schema changes, so all in-flight approvals must be re-signed.
  Bounded by the 72-hour TTL. Note this is not a narrow break: shape failure
  returns early, so an unre-signed approval is unusable for *any* purpose.
- **The verifier grows an `array` branch.** `root_approval._value_errors`
  today supports `string`/`integer`/`object` only; adding `removed_test_ids`
  means a new `elif expected_type == "array"` with `items` recursion, plus
  `items` and `minItems` in the supported-keyword set. Without it the schema
  raise escapes `approval_errors` at `:477` (no try) and crashes the verifier.
  This is the largest single edit in the implementing PR and is easy to
  under-scope if read as "add one keyword". It needs its own tests: an array
  value validated element-by-element, a wrong-typed element refused, and a
  `minItems` failure refused — not raised.
- One more thing a reviewer must look at: an approval that names removed IDs.
  The mitigation is that the approval is short, signed and scoped, and the
  review is of the *justification string* (one sentence per ID group).
- `build_root_approval.py` grows a flag and, unless option 2 in the
  compatibility section is taken, the run cannot *prove* the named IDs are
  really removed at the base — that confirmation is the root operator's, by
  hand. The ADR states this rather than pretending the builder closes it.
- The work is C0: `spec/**`, `scripts/**`, and the recomputed `root/gates.lock`
  pin all move in the implementing PR. That is unavoidable and is the reason
  this ADR is written first.

## Risk list: how the mechanism gets abused, and what stops it

1. **Removal-by-wallpaper.** Delete a test and attach an approval that is a
   broad list of IDs, so the approved set quietly includes the one the author
   wanted gone. **Stopped by**: the approval must name the ID, the consumer
   checks the whole removal set is partitioned, and the record lists every
   authorized ID in the evidence. A reviewer reading the evidence sees the
   whole set. It does not stop a dishonest owner — that residual is risk 6, and
   wallpaper is a special case of it.

2. **Approval replay.** Re-use an approval signed for PR #443 on PR #444.
   **Stopped by**: `head_sha`, `result_tree_sha`, `base_sha` and `pr.json`
   binding (ADR 0013 §2), plus `nonce` and a 72h expiry. Every one of these is
   already enforced by `root_approval.inspect`.

3. **Base drift.** Sign an approval at base A, then re-target the PR at base B
   where the test is different. **Stopped by**: `base_sha` equality, and by
   the ID being read from the *approval*, not from the base's manifest — a
   test ID that exists at A but not at B is not removed (there is nothing to
   remove) and a test ID that exists at B but not A is not in the approval's
   set. The producer refuses (fail closed) a name in the approval that is not
   present in the base it is diffing against — see point 4.

4. **Stale approval.** Sign an approval for a removal, then change the PR so
   the tested *behavior* changes too (not the ID). **Stopped by**: the
   approval binds the result tree; any code change replaces `result_tree_sha`
   and the approval no longer verifies. The removal and its reason must be
   re-signed against the new tree.

5. **Approval-by-file.** Put a JSON file in the PR and have the producer read
   it from the PR. **Stopped by**: the producer's approval path is an argument
   supplied by the workflow from an artifact, `_validate_source_path`-style
   validation (no `..`, no absolute paths outside the repo, but the path
   itself is not in the repo), and the signature check anchoring to
   `root/gates.lock`'s pinned key. The important half is that a JSON file with
   a `removed_test_ids` key is worthless without a signature over its exact
   bytes and against the pinned key.

6. **A dishonest owner who signs an approval that hides a real regression.**
   This is the residual risk, stated plainly. **Not stopped by** anything in
   the gate — the gate's trust in the root key is the trust in the root key.
   It is bounded by: the approval's justification string (one sentence per
   removal group, which the owner has to write), the fact that the removal is
   a `tests/**` deletion under C0 review, and the fact that the merged tree
   carries the record for anyone reading the evidence later. It is *not*
   bounded by the per-PR shape — a single ROOT decision can still hollow one
   test out. That is the same residual risk ADR 0013 accepts for C0 generally,
   and it is the reason this ADR does not claim "eliminates", only
   "records and scopes."

7. **An agent minting an approval.** An agent that can write a file can write
   a JSON. **Stopped by**: the signature is against the offline key; ADR 0012
   keeps the CLI out of gate authority precisely so that "the tool that builds
   the document" and "the key that signs it" are different principals. An
   agent with the key is out of scope — that is an owned key, not a gate hole.

8. **Two-layer, later.** Reviewer attestations (ADR 0002) are not part of this
   mechanism. A future ADR may require that a removal approval's justification
   line be signed by two reviewer attestations in distinct seats *in addition* to the root
   approval. The split here (removal-approval is its own state; review is its
   own state) makes that addition additive.

## Landing steps

1. **This ADR** — R0, `docs/**` only. Land on `main` first.
2. **PR 2 (C0)** — `spec/admission/schemas/root-approval.schema.json` grows
   `removed_test_ids`. `root_approval._value_errors` grows an `array` branch
   (`items` recursion, `minItems`), with tests for element type, `minItems`,
   and a crash-free refusal. `build_root_approval.py --removed-test` (ID-pattern
   validation only, plus the optional base-tree check from the compatibility
   section if the maintainers want build-time enforcement).
   `root/gates.lock` recomputes (this is what makes the PR C0 in practice).
   This PR needs a root approval — the first one built *by* the mechanism it
   is adding, which is an acceptable bootstrap because the approval is for a
   C0 change, not for a removal.
3. **PR 3 (C0)** — producer changes in `scripts/trusted_tests.py`, consumer
   partition in `scripts/trusted_evidence.py`, evidence schema, workflow
   wiring, and the tests: one positive (authorized removal green), one negative
   (unapproved removal red), one negative (expired), one negative (base
   mismatch), one negative (partition does not cover). `root/gates.lock`
   recomputes again.
4. **After merge** — update `docs/adr/README.md` to list this ADR (it is
   omitted from the README in this first PR so the ADR lands as arithmetic,
   not as an editorial claim; see note below).

## Note on the README omission

`docs/adr/README.md` is a truth document (`ADR status is authoritative only
when the implementation and truth documents agree with it`). Listing 0018
there while 0015 is missing and 0016 is recorded as rejected would leave the
index asserting a decision the tree does not implement. The index entry is
added in PR 2, after the first implementation lands. If the reviewers prefer
the index to list every proposed ADR, that is a one-line change and it belongs
in review, not here.

## References

- `scripts/trusted_tests.py` — `_head_test_integrity`, `run_trusted_tests`,
  the `removed_ids or weakened_ids` hard-fail branch
- `scripts/trusted_evidence.py:504` — `R1_TEST_INTEGRITY_FIELDS`,
  `validate_r1_oracle`, `validate_test_evidence`
- `src/change_harness/root_approval.py` — `approval_errors`, `inspect`,
  `TARGET_FIELDS`, `_schema_errors` (the strict subset validator)
- `scripts/build_root_approval.py` — the owner build flow, its refusals
- `docs/adr/0013-c0-change-approval-path.md` — the approval
- `docs/adr/0016-structural-skips-are-not-failures.md` — the rejected
  classification, the partition invariant adopted here
- ADR 0015 (`probe/adr15-delete-test`, `b6b9019`) — the position superseded
- `b79e10c` — the #443 deletion that forced this question
