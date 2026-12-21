# ADR 0031: Recovery when the ledger predates `root_key_id`

Status: Deferred by ADR 0040 (2026-12-09); amended by ADR 0033; rescue chain not accepted.
Date: 2026-12-06

## Context

ADR 0028 gave a deployment that lost its root key one honest path back:
retire the outgoing root without its signature, which requires evidence that
the key never authorized anything. ADR 0029 added a second path, for a
deployment that *declared* a root and never held one.

LegacyPilot is neither.

It declared a root on 2026-11-26, and that root's private half really existed
and really signed. The proof is in LegacyPilot's own tree: the policy bundle carries
`publicKey.hint` = `11c9af83...`, which is the key `root/trustees.public.pem`
pins, and its signature verifies against the policy **as that file was at
`daabecbc`**. So:

- `ROOT_NEVER_HELD` cannot apply. G3 asks whether anything ever verified under
  the pinned key. Something did. The walk would refuse, correctly.
- `RETIREMENT_WITHOUT_KEY` cannot apply either, and this is the state this ADR
  is about. That path requires `evidence_proves_unused`, and the ledger cannot
  supply it:

```text
origin/ledger holds 36 events
field set across all 36: schema, seq, prev, type, repo, pr,
                         permit_id, at, head_sha, result_tree_sha,
                         reason, base_sha, report_digest,
                         evidence_bundle_digest, state, consumed_seq,
                         merge_commit_sha, merge_style
root_key_id:           absent from every event
```

`ledger.root_authorization` is honest about the difference:

```text
not-involved   some event carries the field, none names this key
unknowable     no event carries the field at all
```

LegacyPilot is `unknowable`, not `not-involved`. The field did not exist when those
36 events were written, so their silence is not evidence of anything. Treating
it as evidence would be the exact collapse ADR 0028:196-204 forbids: mapping
"nobody can tell" onto "proof it was never used".

`kind: compromised` does not help. It reaches the same
`evidence_proves_unused` gate as `lost-key`; the only difference is that a
compromised recovery must additionally advance the epoch
(`root_establishment.py`, the `compromised` branch).

The third fact is that LegacyPilot's current seal is stale rather than absent: the
bundle at HEAD still carries the `daabecbc` digest, and 25 revisions of
`lightweight-policy.json` have happened since without re-signing. So the tree is
internally inconsistent, and no existing kind describes "the key existed, signed
once, was lost, and the policy drifted afterwards".

## Decision

Nothing in the current design decides this case, and the honest response is to
name that rather than widen a condition until it admits LegacyPilot.

An admission here would need evidence that does not depend on `root_key_id`,
because the ledger cannot speak. The candidates worth costing, in order:

**1. Permit-lineage evidence.** Every governed merge consumed a permit, and the
permit is issued against the root that approved it. If the permits behind those
36 events carry, or can be shown not to carry, a root signature, that answers
the question at the layer that actually knows. This is the strongest option
because it uses a second record rather than reinterpreting a silent one.

**2. A declared, dated epoch boundary.** A deployment states the date its
ledger began carrying `root_key_id`; events before it are `not-involved` by
construction, events after it are judged as today. The risk is obvious and must
be priced: a claimant picks the date. It is admissible only if the boundary is
corroborated by something the claimant cannot rewrite - the field's first
appearance in the ledger schema, or in a signed release.

**3. A one-time, owner-attested establishment with a permanent public record.**
The repository admin declares the outgoing root unused, the declaration is
committed under `root/`, and the classification is `never-held`-shaped but
reached through a human attestation rather than a ledger proof. This is the
weakest, because it reduces to "the owner said so" - the same authority
ADR 0029's trust-boundary section already records as relocated, not created.

**All three share one requirement, and it is not negotiable:** whatever admits
LegacyPilot must be a record *outside* the pull request being admitted. An
attestation written by the change it authorises is not evidence; it is the
change talking about itself.

## Consequences

- LegacyPilot stays blocked until one of the three is built. That is the correct
  outcome: the alternative is a rule that admits any deployment whose ledger is
  old enough, which is every deployment.
- ADR 0028's sentence "evidence that it never authorized anything" stands
  unchanged. This ADR adds no exception to it.
- The gap is now written down where the next deployment will find it before
  spending a day discovering it the way this one did.

## Alternatives rejected, in one line each

- **Treat `unknowable` as `not-involved`.** ADR 0028:196-204; reopens the
  collapse the three-state reader exists to prevent.
- **Widen `ROOT_NEVER_HELD`'s G3 to "signed nothing we can read".** G3's
  strength is that a signature cannot be produced retroactively; weakening it
  to "nothing readable" makes silence into proof.
- **Delete `root/` and re-establish as genesis.** The tree is not rootless;
  `root/**` files are tracked, and deleting them is a C0 change needing the
  signature that is missing.
- **Let `compromised` skip `evidence_proves_unused`.** It guards the same fact
  under a different name; skipping it there simply moves the hole.

## References

- [ADR 0028: A deployment whose root key is unavailable can recover its root](0028-root-recovery.md)
- [ADR 0029: Genesis for a deployment that never had a root](0029-genesis-for-a-deployment-that-never-had-a-root.md)
