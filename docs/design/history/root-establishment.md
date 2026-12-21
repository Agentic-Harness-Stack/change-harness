# Design: how a root becomes trusted, from the first ceremony onward

> Historical/design snapshot. Not the current root path; see ADR 0037/0040/0042.


Status: historical design note for ADR 0028 revision; implementation exists in `src/change_harness/root/root_establishment.py`, but ADR 0040 defers/quarantines the v0.1 authority path.
Date: 2026-12-04

## The problem, stated once

Change Harness has one admission rule for anything under `root/**`: it is C0,
C0 requires a root approval, and a root approval is signed by the root key.
That rule is correct and should stay.

It has no answer for the state where **there is no root key to sign with**, and
that state has five rows grouped into four credential forms; the table's
"credentials" column has four labels, not five (ADR 0033 adds the fourth):

| state | how it arose | credential that admits it | how the rules offer it today |
|---|---|---|---|
| **genesis** | the repository has never had a root | the owner's authority, from the token | `GENESIS` (ADR 0028) |
| **recovery** | the repository had a root and its private half is gone | `recovery.sig` by the outgoing key | `RECOVERY` (ADR 0028) |
| **retirement without a key** | the root was never used, proved unused | nothing to sign | `RETIREMENT_WITHOUT_KEY` (ADR 0028) |
| **never held** | the pinned identity was copied in; no key ever existed | absence of any verifying signature, in anchored history | `ROOT_NEVER_HELD` (ADR 0029) |
| **lost after use** | the key existed, signed once, and is gone | an external establishment record reviewed in this repository | `ROOT_ESTABLISHMENT_ATTESTED` (ADR 0033) |

(The last two are two rows of one table for readability; together they are the
fourth credential - a *record outside the pull request*. `ROOT_NEVER_HELD`
proves non-use from absence; `ROOT_ESTABLISHMENT_ATTESTED` admits a key that
signed and is gone, on a record this repository reviewed.)

LegacyPilot is in recovery. The next adopter will be in genesis. Fixing only the
second publishes a tool that every newcomer hits, in the same way, on their
first pull request.

The design below covers both, through one path, because they are the same
question asked with different anchors: *who is entitled to install a root
without a root's signature, and how would anyone detect an abuse?*

## What C0 actually protects

`docs/design/authority/c0-and-root.md`: "If an agent can change C0, it can authorize
itself; the rest of the controls become decorative."

So C0 protects one property: **the decision boundary cannot be rewritten by
the party it constrains.** The root signature is the mechanism; the property
is the thing that matters.

The property is not broken by LegacyPilot's situation. No agent authorized anything.
The C0 checks fired and failed closed. What broke is operability, and it broke
because the mechanism's premise — *a root key exists and the operator holds it*
— was false from the first commit.

That distinction matters for the design: **we are not relaxing C0. We are
supplying the premise.** An operation that installs the premise cannot itself
be authorized by the premise. It has to be authorized by the other thing C0
ultimately defers to, which is the human who owns the repository.

## Design

### One path, two anchors

A single admission class, `root-establishment`, covers genesis and recovery. It
is admitted when the harness can answer all four questions from the tree and the
token:

```
1. Is the acting party entitled to establish the root?   -> repository owner, from the token
2. Is the change scoped to root establishment only?      -> exact file allowlist
3. Which anchor applies: no root yet, or a root to retire? -> gates.lock
4. Is the declared outgoing root the one actually live?  -> fingerprint match
```

Question 3 is the hinge. It is answered from `root/gates.lock`, not from
`root/trustees.yaml`, because `gates.lock` is the file the caller cannot delete
without the deletion being visible as a change to itself.

### The anchor

There are two layouts, and the anchor has to work for both. `gates.lock` is
**not** universal: `load_live_bindings_lightweight` in
`src/change_harness/verify.py` documents that "the lightweight layout has no
gates.lock and no standalone revocation list: the signed policy is the single
trust anchor." LegacyPilot is lightweight, so a `gates.lock`-only rule would classify
it as tampering and make its position worse than it is today.

So the anchor is the **signed policy**, whichever file that is, because both
layouts have one and both put `root_fingerprint` in it:

| layout | anchor file |
|---|---|
| full | `root/trust-policy.json` (+ `gates.lock` for pins) |
| lightweight | `root/lightweight-policy.json` (the single anchor, per `verify.py`) |

Read from the **base** tree, the policy's `root_fingerprint` gives three states:

| base policy in the base tree | classification |
|---|---|
| no policy file, or no `root_fingerprint`, or no sealed bundle | **genesis** |
| `root_fingerprint` present and equal to the base `trustees.yaml` fingerprint | **recovery**, retiring that fingerprint |
| `root_fingerprint` present but the base `trustees.yaml` disagrees, or the PR deletes `trustees.yaml` | **tampering** — reject as an ordinary C0 change |

Without the third row, an attacker deletes `root/**` and calls it a first
ceremony. With it, the deletion is itself a mismatch against the base policy,
and the establishment path refuses.

`gates.lock`, where it exists, is then a cross-check rather than the primary
anchor: if it carries a `root.fingerprint` it must agree with the policy, and a
disagreement is tampering. That keeps the full layout's extra pin useful
without making it a requirement the lightweight layout cannot meet.

Verified in real trees at the time of writing:

```text
change-harness (full)         gates.lock pins c6:6f:23:29..., == trustees.yaml
LegacyPilot (lightweight)           no gates.lock; trust anchor is lightweight-policy.json
                              whose root_fingerprint is a9:9e:86:3d... (with the new
                              root) or 11:c9:af:83... (on main today)
```

### The allowlist

A `root-establishment` pull request may change only:

```text
root/trustees.yaml
root/trustees.public.pem
root/lightweight-policy.json
root/lightweight-policy.bundle
root/gates.lock            (required when the pin changes)
root/recovery.json         (recovery only; genesis may omit it)
```

Anything else — a source file, a workflow, `.github/**`, a test — is an
ordinary C0 change again. This is the same defense ADR 0028 already chose, kept
because it has no downside: a legitimate ceremony touches these files and
nothing else.

### The declaration

`root/recovery.json` is required for **recovery** and optional for genesis, and
its absence is one of the things that distinguishes them. For recovery:

```json
{
  "schema": "change-harness/root-recovery/v0.1",
  "kind": "lost-key",
  "outgoing": {
    "key_id": "zeren-root-2026-11",
    "fingerprint": "11:c9:af:83:...:ac:8d",
    "last_seen_ref": "<sha>"
  },
  "incoming": {
    "key_id": "zeren-root-2026-12",
    "fingerprint": "a9:9e:86:3d:...:eb:2f"
  },
  "reason": "free text",
  "operator": "the human who ran the ceremony",
  "declared_at": "2026-12-04T03:00:00Z"
}
```

Two corrections to the version merged in ADR 0028, both from review:

**`last_good_ref` becomes `last_seen_ref`.** The old name promised something
the field cannot deliver. It cannot prove the outgoing root was ever *usable* —
nothing offline can, because usability means "someone holds the private half".
It can only prove *where the outgoing root last appeared*, which is what
prevents a recovery from being used to reach backwards past a root the operator
would rather not acknowledge. A field whose name overstates it becomes evidence
in a later argument; this one must not.

**`kind` needs corroboration.** `lost-key` preserves the ledger; `compromised`
bumps `epoch` and revokes outstanding permits. The declaring party picks, and
picks under an incentive: `lost-key` leaves their permits alive. The design does
not require an external authority, but it requires the choice to be recorded
with its basis in `reason`, and it requires the *incoming* root to be usable
before the recovery lands — so a `lost-key` claim cannot be used to preserve
permits indefinitely, because the permits still have to be re-issued under a
key that exists.

### What admission checks

**Read both sides of the diff.** This is the single most important property of
the check, and the first two drafts of this design got it wrong. A classifier
that asks only the base tree "do you pin a root?" answers *yes* for a pull
request whose entire purpose is to delete that root — the deleted file is still
there, on the side being read. Removal is only visible as the disagreement
between base and head.

```
1. the actor is the repository owner   (from the gate's token, never a commit claim)
2. the changed paths are a subset of the allowlist

3. base anchor: the signed policy in the BASE tree
     (lightweight-policy.json, or trust-policy.json in the full layout)

4. if the base anchor pins no root, or its bundle is absent:
     a. the PR must not add root/recovery.json
          -> a retirement claimed on a tree that pins nothing is tampering
     b. otherwise: GENESIS

5. a root is pinned. The HEAD tree must still name it:
     a. head root/trustees.yaml exists
          absent -> TAMPERING (the PR removed the root it was meant to retire)
     b. head fingerprint == base anchor fingerprint
          different, and no recovery.json -> NOT DECLARED, ordinary C0
          different, with recovery.json   -> step 6
          same                           -> step 7

6. a declared retirement:
     a. recovery.json.outgoing.fingerprint == base anchor fingerprint
     b. recovery.json.incoming.fingerprint == head trustees fingerprint
     c. outgoing != incoming
     d. last_seen_ref is present
     e. last_seen_ref resolves and the identity at that ref names the outgoing
        fingerprint
     anything failing -> TAMPERING

7. either path also requires:
     a. trustees.yaml, trustees.public.pem and the policy's root_fingerprint agree
     b. the bundle is sealed by a signature, not by the literal UNSIGNED
     c. the policy's root_fingerprint, and gates.lock's if present, name the
        incoming root
```

Step 7a and 7b are checks the harness does not currently perform anywhere,
which is how LegacyPilot shipped an identity that passed every gate while being
unable to sign anything. They belong here because this is where a root is
introduced, and they cost nothing to add.

**The seal is verified; it is not read.** Step 7b originally meant "the bundle
holds a string that is not UNSIGNED". That string proved nothing, and a
recovery was therefore admitted for a change that repointed the root at a
freshly generated key: the old bundle was left untouched, a well-formed
`recovery.json` was written, and every shape check passed while no key that
could sign had been held. Verifying the seal against the base root's key
closed that.

For a recovery the proof is now three-layered, each layer closing a different
gap:

```
8. (recovery only)
     a. trustees, trustees.public.pem, policy and gates.lock all agree with the
        incoming root (7a/7c, plus the public key fingerprint)
     b. the incoming policy's bundle is a signature *shape* this module can
        parse - sigstore ``messageSignature`` or a change-harness envelope;
        anything else is refused, never guessed at
     c. ``root/recovery.sig`` is a change-harness envelope carrying a
        signature by the **outgoing** root over the recovery's commitment
        (``recovery.json`` with its own ``signature_digest`` removed, canonical
        compact JSON). It is verified against the base tree's
        ``root/trustees.public.pem``. The outgoing root also proves it is by
        verifying the base policy's own bundle with that key.
```

A ``recovery.sig`` with no retirement to bind is refused too: a credential
staged ahead of the change it is meant to authorize is evidence of someone
producing a recovery without the old key.

What the seal does not do: it does not prove the incoming key can be used
(nothing offline can), and it does not tie the recovery to a repository
owner. A recovery rests on the outgoing root's signature; genesis rests on the
owner. The two credentials are different and neither derives the other.


### Verified branch by branch

The classifier was implemented as a throwaway harness and run against eight
constructed cases plus the two real repositories. The cases are the design; if
one of them fails, the design is wrong, not the test.

| case | classification |
|---|---|
| A brand-new adopter, first root commit | GENESIS |
| B genuine recovery, declared | RECOVERY |
| C delete `root/trustees.yaml` and claim a first ceremony | TAMPERING |
| D policy scaffolded but not yet sealed | GENESIS |
| E establishment that also edits `src/` | NOT ESTABLISHMENT |
| F swap the root, declaring nothing | NOT DECLARED |
| G `recovery.json` retires a different root than the live one | TAMPERING |
| H claim a retirement on a tree that pins nothing | TAMPERING |

Two of those cases were discovered only by running the earlier drafts:

**C failed in the first draft** because the classifier read the base tree
alone. It answered RECOVERY for a deletion. This is the attack the review
warned about, and the design admitted it until the check was written to read
head.

**F failed in the second draft** because `recovery.json` was treated as
documentation rather than a condition. A genuine recovery and a silent root
swap produced identical verdicts, differing only by a file the classifier
ignored. Making the declaration load-bearing is what separates a retirement
from a takeover.

Real trees, same classifier:

```text
change-harness @ origin/main   full layout, anchor c6:6f:23:29...  -> RECOVERY
LegacyPilot @ origin/main            lightweight, anchor 11:c9:af:83...  -> RECOVERY
```

## What this deliberately does not do

- **It does not make genesis repeatable.** Once `root/gates.lock` carries a
  `root:` section, genesis is over for that repository and stays over. The
  only ways forward are recovery and ordinary C0. This is the property that
  keeps the path from becoming a standing backdoor.
- **It does not weaken the incoming root.** The first C0 change after
  establishment needs an approval signed by the *new* key, like any other.
- **It does not let an agent do it.** Step 1 reads the actor from the token the
  gate runs with. A commit message that says `operator: owner` is not evidence.
- **It does not cover a deployment protected by something other than the
  harness's verdict check.** There the host's ruleset is the authority.
- **It does not verify the incoming root cryptographically at admission time.**
  It checks internal consistency and seal shape. Whether the key actually signs
  is proved by the first approval the deployment produces. Claiming more would
  be the same mistake the tooling already made once.

### An establishment admitted from an external record (ADR 0033)

The fourth credential is not a signature and not an actor's authority: it is a
**record** in this repository, `establishments/<owner>__<repo>.json`, reviewed
like any other C0 change here and read from the executing commit
(`$GITHUB_ACTION_PATH`). The pull request under review carries only a pointer
(`kind: root-establishment-attested` in `root/recovery.json`) that must match
the record on both fingerprints.

Its seven conditions (R1-R7) are listed in ADR 0033 §3. What matters for this
design: the record is read *outside* the change, so the change cannot make the
record true - the property ADR 0031 demanded and none of its three drafts had.

The reason to state it here, in the design doc, is the table above: an adopter
reading this will see four credentials, not three, and must choose on purpose.
A deployment that can still sign belongs in `RECOVERY`; one that never signed
belongs in `ROOT_NEVER_HELD`; one that signed once and lost the key is the only
one this path admits.

## Relationship to the merged ADR 0028

ADR 0028 defined recovery. This design keeps its boundaries — owner from token,
file allowlist, declaration file, `gates.lock` as anchor — and adds what it was
missing:

1. genesis as a first-class state, not a footnote;
2. the anchor read from the **base tree's signed policy** rather than
   `trustees.yaml`, which is what makes "delete root/** and call it a first
   ceremony" fail closed — and which works in both layouts, since `gates.lock`
   does not exist in the lightweight one;
3. the `last_seen_ref` rename, so the field stops promising usability;
4. internal-consistency and seal checks at admission, which no existing check
   performs.

ADR 0028 should be revised rather than superseded: the direction was right, the
anchor file was wrong, and one state was missing.

## Open questions

These are not answered here and should not be decided by this design alone:

1. **Should genesis be allowed on a repository that already has C0 content?**
   A repository adopting the harness at R0 with existing `src/**` will have a
   base tree with no `root:` section. Treating that as genesis is convenient
   and also lets an owner install a root on an established codebase without
   review. The alternative — require the base tree to have no `policies/` and
   no `root/` at all — is stricter and would block legitimate mid-life
   adoption.
2. **Should `kind: compromised` require an independent marker?** A revocation
   list entry in a second location, or a `SECURITY.md` advisory, would make the
   claim checkable without inventing an authority.
3. **Does anything else read `gates.lock`'s `root:` section today?** It is
   treated here as a cross-check, not the primary anchor, precisely so that the
   lightweight layout — which has no `gates.lock` at all — is not excluded. If
   the pin turns out to be decorative in the full layout too, the cross-check
   costs nothing; if it is load-bearing elsewhere, it must agree.
4. **What happens to the ledger on a `lost-key` recovery** — are outstanding
   permits re-issued, or allowed to expire? This decides whether recovery is
   disruptive or not.

## References

- [ADR 0007: The root of trust belongs to each deployment](../../adr/0007-root-is-per-deployment.md)
- [ADR 0013: The C0 approval path](../../adr/0013-c0-change-approval-path.md)
- [ADR 0028: A deployment whose root key is unavailable can recover its root](../../adr/0028-root-recovery.md)
- [C0, embedded root, and trusted gate](../authority/c0-and-root.md)
- [Root key ceremony (T0)](../../operations/root/root-ceremony.md)
- [Consumer root onboarding](../../operations/start/consumer-root.md)
