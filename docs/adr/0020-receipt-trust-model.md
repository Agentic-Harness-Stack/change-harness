# ADR 0020: A receipt names the signature it relies on, and never carries one

> **Current-state note (2026-12-11):** receipt schema/code is shipped, but no
> automated receipt producer/check exists; the permit schema/verifier statement
> is target. See the 2026-12-10 audit page.

- **Status:** Accepted by ADR 0040 (2026-12-09); shipped receipt schema/code.
- **Classification of this change:** C0 in substance - it defines what counts as a
  trustworthy receipt. Merged under the owner's standing instruction that changes to
  this repository may be landed without per-change root signature.
- **Baseline:** measured against `main` at `e385a54`, synced 2026-11-30.
- **Related:** ADR 0002 (agent-native authority), ADR 0013 (C0 approval path),
  `spec/admission/schemas/merge-permit.schema.json`, `docs/design/permits/permit-signing.md`.

> **Implementation status (2026-12-11):** no production receipt producer or
automated L1-L4 verifier is wired. The new signed local ledger records/checkpoints
are not a `change-harness/receipt/v0.1` producer.

> ADR 0045 terminology note: the "receipt" in this ADR is the landed-result
> record (now called **LandingReceipt**). ADR 0045 adds a separate
> **DecisionReceipt** (the gate's record of what was checked and the verdict).
> **2026-12-13 amendment:** the target public profile wraps DecisionReceipt/
> LandingReceipt in a DSSE envelope with signatures over PAE; the detached
> `permit_bundle_digest` model is the v0.1 legacy. The receipt still never
> authorizes a merge.
>
> v0.1 legacy (superseded by the amendment above): it names a detached signature
> bundle and is not authority. The permit remains the only merge authorization.

## The problem

`receipt.schema.json` required `signatures` to contain at least one entry. The permit
schema does the opposite and pins the same array to `const: []`:

> Embedded signatures are NOT a trust input. Trust comes only from the external
> cosign bundle verified by cli.py / merge_pr.mjs; verify.py never reads this array.
> It MUST be empty so an in-band signature (for example alg=none) can never be
> mistaken for verification.

Two products in one pipeline cannot hold opposite rules about the same field. The
receipt rule was also unusable in practice: the only actor that assembles a receipt
is the component that performed the merge, so requiring it to embed a signature
asked the merger to certify itself - the thing ADR 0002 forbids.

## Options

**A. Empty the array, say nothing else.** Consistent with the permit, but the receipt
becomes bare JSON claiming a signature exists somewhere. Anyone can rewrite
`landed_tree_sha` and the claim is unaltered.

**B. Require a real embedded signature.** Rejected. The merger is an agent. If it
holds a receipt key, a signature proves only that it signed its own account of what
it did. If the key were root's, the root key would have to reach a CI runner. If a
third party issues receipt keys, issuing them is the same self-attestation one step
removed. It also contradicts the detached model the permit already uses.

**C. Empty the array, and make the receipt name the detached bundle.**

## Decision

Take **C**.

`signatures` becomes `const: []`. The receipt gains `permit_bundle_digest`
(required, `sha256:<64 hex>`) naming the detached cosign bundle over the permit it
describes, and `signed_payload_digest` (optional) naming the payload that signature
covered.

An agent may assemble the receipt. It still cannot make one authoritative, because
everything it writes is checked against evidence it cannot forge.

## What a receipt's trust rests on

Four layers, each independently recomputable by an auditor:

| layer | claim | how it is checked |
|---|---|---|
| L1 shape | the receipt is well formed | `change_harness.receipt.shape_errors` |
| L2 binding | the receipt describes the permit it names | `permit_id`, `head_sha` and `landed_tree_sha` equal the permit's, and `git rev-parse <merge_commit_sha>^{tree}` equals `landed_tree_sha` |
| L3 signature | the permit really was authorised | `cosign verify-blob --key root/trusted-permit.pub --bundle <bundle> <permit.json>`, with the key digest pinned in `root/gates.lock` |
| L4 provenance | this receipt names that bundle | `sha256` of the bundle file equals `permit_bundle_digest` |

L3 is what stops a merger from lying: it can write any `landed_tree_sha` it likes, but
the permit's `result_tree_sha` was signed before the merge and L2 compares them.

## Consequences

- A receipt never proves anything by itself. Reading one means running L1-L4; the
  document says which bundle to run them against, which is the part A lacks.
- `tests/test_receipt.py` previously used an embedded signature as its *positive*
  case, teaching the opposite of this decision. That case is now negative.
- Any existing receipt with a non-empty `signatures` array no longer validates. None
  exist: no code in this repository had ever produced a receipt.
- The two places that hardcode `"signatures_verified": False` to mean "not checked"
  (`scripts/policy_verify_report.py`, `scripts/trusted_evidence.py`) now report a
  value that cannot be confused with "checked and failed". This is the same
  distinction rule the repository applies elsewhere, and is tracked separately
  because it changes a report field rather than a receipt.

## Verified

Against a permit issued by `scripts/permit_issue.py` over `fd0725e..ac59bc5` on the
real repository, a receipt was built and checked:

```
receipt_id         rcpt_8157c5b834f8ab592a0ede09e89ec1df
signatures         []
permit_bundle_dig  sha256:f3135bb1f6812...
landed_tree        54b94df6af7c          (from the permit's result_tree_sha)
shape_errors       []
chain_errors       []
```

Reverse checks: a receipt carrying one embedded signature is rejected; removing
`permit_bundle_digest` is rejected; a malformed digest is rejected. Emptying the
verifier's rules makes the suite fail 23 assertions rather than pass silently.
