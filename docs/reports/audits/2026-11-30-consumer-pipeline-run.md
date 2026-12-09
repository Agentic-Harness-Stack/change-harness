# A real consumer walked the pipeline: one pass, two correct refusals

> Historical point-in-time record; not current authority. See ADR 0040/0041-0044.


Status: measured 2026-11-30 (Asia/Shanghai) against a consumer repository
`23394662/zeren-real`, using `main` at `e29864d` and the fix merged as `1987bc1`.
Scope: one Python repository onboarded with `ch onboard`, one documentation change
taken end to end, plus two changes the pipeline refused. Every outcome below is
command output. Nothing here is projected.

## Why this report exists

Every stage of this product has tests. What none of them can show is whether the
stages connect - whether the permit a later stage reads is the permit an earlier
stage wrote, whether the tree a receipt names is the tree that landed. A consumer
repository is the only place that question has a real answer, because the values
are produced by real commits rather than fixtures.

## The consumer

A small Python repository with one module and one test, onboarded with `ch onboard`:

```
change-harness.yaml             mode: shadow, autonomy: R0
profiles/change-harness.json    static + tests phases
src/app.py, tests/test_app.py
```

Two things had to be repaired before any of it meant anything:

* the only test asserted `add(1, 2) == 999` against code returning `3`, and every
  file was untracked. Judged against that baseline, every change looks like an
  improvement or a regression at random.
* the README carried a UTF-16 BOM from an earlier shell redirect and could not be
  read as UTF-8.

Both fixed and committed (`a0d5b68`, `909f106`). A harness whose first report says
"the project was already broken" says nothing about the change under review.

## The policy has to belong to the repository being changed

The first attempt classified the README change with change-harness's own
`policies/change-harness.policy.json` and got **R3**, because that policy treats its
own README as a truth source. The same change under `policies/default.policy.json`,
the policy written for consumers, is **R0**.

This is what ADR 0014 means by "the consumer owns its risk policy", and it is not a
formality: with the wrong policy, a documentation edit is indistinguishable from a
release. The classification has to describe the repository being changed, not the
tool doing the changing.

## The pass: documentation change, R0

| stage | command | output |
|---|---|---|
| 1 evidence | `ci_evidence.py --base efc62b3 --head 909f106 --policy default.policy.json` | `{"ok": true, "risk": "R0"}` |
| 2 policy | `check_trust_policy.py` | `{"ok": true, ...}` |
| 3 permit | `permit_issue.py` | `{"ok": true, "permit_id": "58360788-5e6f-4576-b432-f33a6bc26d9a"}` |
| 4 merge | local commit | `909f106`, tree `0edb8ae33e38` |
| 5 receipt | `build_receipt(permit, landed_tree_sha=...)` | `rcpt_a341af8be766d2d898a0930c676e7d3e` |

The receipt's landed tree and the permit's authorised tree are the same value:

```
landed tree : 0edb8ae33e38
permit tree : 0edb8ae33e38
trees agree : True
```

That equality is the claim the product exists to make, and it is checkable after the
fact without trusting this document: both values are in the artefacts.

## The refusals

Both refusals are the product working. A permit is authorisation to land a change;
issuing one because an agent ran the tests and liked the result would defeat the
design.

| change | class | refusal |
|---|---|---|
| `subtract` added to `src/app.py`, with a test | R1 | `R1 change requires an admission object` |
| README, under change-harness's own policy | R3 | `R3 change requires an admission object` |

The R1 case is the important one. The change was small, correct, and tested, and the
harness still would not authorise it without reviewer authority. That is the property
that matters: agents may produce changes, and they cannot manufacture the authority
to land them.

## A defect this run found

The receipt's `landed_tree_sha` was only recorded from the forge when the caller
passed it. When omitted, `build_receipt` copied the permit's `result_tree_sha` - which
is exactly what its own docstring says it must not do. On that default path the
comparison above is true by construction, so ADR 0020's four-layer trust model had
three layers in practice while the document described four.

Fixed in `1987bc1`: the parameter is required, the permit's shas are validated before
being copied, and the builder gained the five tests it previously did not have. The
pass above was produced by passing the tree explicitly, so it was a real check rather
than an instance of the default.

This is the class of defect that only a real run surfaces: the code was correct in the
case that was demonstrated and absent in the case that was the default.

## Known limits

* The receipt's `permit_bundle_digest` points at the permit file, not at a cosign
  bundle. Producing a real bundle needs the offline root key, which this run did not
  have. A receipt naming a signature nobody produced would be worse than one that
  names what it relies on and cannot verify.
* The merge was a local commit, not a forge merge, so no GitHub App identity took
  part.
* One consumer, one author, one day. This is evidence that the stages connect, not
  evidence that they hold under a population of consumers.

## What this establishes

A real change in a real repository went through classification, evidence, policy,
permit, and merge, and produced a receipt whose landed tree can be checked against the
authorised one - after the tree had to be passed explicitly rather than inferred.

The same pipeline refused an R1 code change for lacking reviewer authority and refused
an R3 documentation change under a policy that treats its README as a truth source.

One pass and two correct refusals are what "using change-harness to constrain a
project" looks like in practice.
