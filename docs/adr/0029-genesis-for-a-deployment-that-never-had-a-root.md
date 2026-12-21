# ADR 0029: Installing the first usable root on a deployment that never held one

Status: Deferred/Experimental by ADR 0040 (2026-12-09); code is not a v0.1 authority claim; quarantine/delete pending.
Date: 2026-12-06
Amends: ADR 0028 (`docs/adr/0028-root-recovery.md`), not supersedes it
Baseline: `dae8ee5` (`change-harness` origin/main, synced 2026-12-06 02:2x +0800; `git rev-list --count main..origin/main` = 0)

## Context

A deployment declares a root, ships its public half, and never had the private
half. LegacyPilot is this case: `root/trustees.yaml` pins
`11:c9:af:83:...:ac:8d`, `root/trustees.public.pem` matches it, and a full host
scan found no key exporting that public key. ADR 0028:260 names this state
*recovery*, and ADR 0028:199 states the keyless route is closed to it:

> **Such a deployment cannot take the keyless path. This is a property of the
> evidence, not a gap to be worked around.**

ADR 0028:206 then names the way out — "**re-establish the root**" — and records
the earlier period as unprovable rather than clean. It does not say what
approval that operation takes. Every change under `root/**` is C0
(`docs/design/authority/c0-and-root.md`), C0 requires a root approval (ADR 0013), and the
only key that could sign one does not exist. So the sentence "re-establish the
root" describes an operation the same ADR's rules forbid.

ADR 0028 tried to close this with a *genesis* state, defined as "the base tree
pins no root" (ADR 0028:230). Read against the code, that definition does not
cover LegacyPilot, and cannot be made to:

```
anchor_of(base) -> (fingerprint, policy_path, sealed)
classify() -> if not base_fp or not base_sealed: GENESIS
```

LegacyPilot's base tree pins `11:c9:af:83...` and carries
`root/lightweight-policy.bundle`. `anchor_of` returns a fingerprint and
`sealed = True`, so LegacyPilot lands in the "a root is pinned" branch, never in
genesis. Deleting `root/` to reach the genesis branch is refused as
`tampering` — correctly, since ADR 0028:245 says a deployment that *had* a root
cannot re-enter genesis by deleting it.

The merged keyless recovery (`RETIREMENT_WITHOUT_KEY`,
`src/change_harness/root_establishment.py:139-158`, `:1078-1096`;
`classify_for_actor:316-392`) also does not reach it. Two of its gates fail
for LegacyPilot, and both failures are correct rather than bugs:

| gate | code | LegacyPilot's answer |
|---|---|---|
| actor is the repository owner | `classify_for_actor:353-375` | passes |
| ledger proves the outgoing root never authorized anything | `classify_for_actor:377-390`, `ledger.py:328-368` returns `unknowable` | **fails** — 36 events, 0 carry `root_key_id` |

So three paths exist on paper and each refuses this deployment, for a reason
that is true. What follows repairs the classification, not the evidence.

### Why the evidence cannot be repaired

The temptation is to read `unknowable` as "no evidence of use". ADR 0028:196-204
already rejects that: it is the collapse the three-state reader
(`src/change_harness/ledger.py:328`, `RootEvidence` docstring
`root_establishment.py:96-120`) exists to prevent. A ledger that starts at
seq 1 cannot testify about the commits before it, and a deployment could
manufacture a clean history by destroying its ledger.

The honest statement about LegacyPilot is: **the ledger cannot show that
`11:c9:af:83...` ever authorized anything, because the ledger did not exist
when that root was declared.** That is a weaker proposition than "it never
authorized anything", and the difference is exactly what the keyless path must
not blur. An ADR that admits a deployment on the weaker proposition must say
so, and must make the admission cost the deployment its claim to the stronger
one permanently.

## Decision

Introduce one more classification, `ROOT_NEVER_HELD`, for the state in which a
deployment **pins a root it never held a key for**, and admit it on the
repository owner's authority plus a recorded, permanent surrender of the
keyless path.

It is narrower than genesis (which installs a `root/**` from nothing) and
narrower than keyless recovery (which replaces an openly unused key). Its whole
justification is that the outgoing identity is a **declaration with no operation
behind it** — public files committed, private key never generated — and that
this fact is checkable from anchored history.

### This amends ADR 0028; it does not supersede it

ADR 0028's reasoning stands. It names the correct two paths, the correct
boundary of ledger evidence, and the correct distinction between recovery
(admitted on the retiring root's signature) and genesis (admitted on the
owner). Two of its statements are wrong when read against the code, and both
are definitional rather than structural:

1. **ADR 0028:230 defines genesis by the base tree's contents.** The code
 agrees with the ADR, and both are wrong about what is being distinguished:
 "the base pins no root" is a fact about *files*, and the property that
 actually makes an admission safe is "no key for the pinned root was ever
 held". A copied root satisfies the file test's inverse and nothing else.
2. **ADR 0028:260 says genesis "has no outgoing key and therefore no
 signature to check".** True when the base pins nothing. False when the base
 pins a key that was never generated: there *is* an outgoing identity, there
 is simply no outgoing key behind it. The governing section 249-274,
 "genesis rests on the owner", is correct for this state too, but only after
 the state is named.

The fix is not one line. Amending ADR 0028 takes four edits:

1. **a new section** - "the base pins a root that was never held" - pointing here;
2. **ADR 0028:230**, so the genesis definition stops implying it covers every
   keyless case;
3. **ADR 0028:260**, which says a genesis "has no outgoing key and therefore no
   signature to check". That sentence is exactly wrong for this state: there *is*
   an outgoing identity, and the point of G3 is that its absence of signatures is
   evidence. It must read "has no outgoing key, or holds one that was never
   held";
4. **cross-references at ADR 0028:173 and :199**. ADR 0028 collapses `unknowable`
   into a refusal, which is right when a key may exist. Here G3 carries the weight
   and the ledger verdict is not consulted for admission, so the difference has to
   be stated at both places or the two documents appear to contradict each other.

Everything else in ADR 0028 stays as written, including its allowlist, its
`recovery.json` schema, and its rule that the anchor comes from the base tree.

Superseding would discard the boundary argument at ADR 0028:196-204, which is
the part of that document most likely to be needed again.

## Q2. What "never held" means, and how it is checked

The claim must be decidable by a program with no human input, from anchored
history and the tree. Four candidates were considered; three are insufficient
alone and one is not checkable at all.

| candidate | verdict |
|---|---|
| ledger has no non-empty `root_key_id` for this key | Returns `unknowable` here, which is *not* "never held" (`ledger.py:328`). **Excluding**, not including. |
| `trustees.yaml` declares a `key_custody` this repository has no record of producing | A string the submitter writes. Evidence of nothing. |
| the key was declared after the first managed change | Timing only; a late-adopting deployment has this shape and may hold a real key. Insufficient alone. |
| the pinned identity appeared in history *with its policy and bundle already present*, in a commit whose parents contain no root, and no later commit re-signed anything under it | **Checkable from anchored git history.** Recommended. |
| `doctor`/previously shipped tools flag a copied ceremony | ADR 0028:311-320 already says nothing offline can separate a working root from a correctly copied one. Cannot be a criterion. |

### The criterion

A deployment satisfies `ROOT_NEVER_HELD` when **all four** hold. Each is read
from refs the pull request does not control — the base tree and its ancestors —
never from the head tree, which the submitter controls.

**G1 — the pinned identity has an introduction commit.**
`git log --diff-filter=A -- root/trust-policy.json root/lightweight-policy.json
root/trustees.yaml` yields commits that introduced the files the base tree
pins. Exactly one introduction commit must exist per anchor file; a history in
which the identity was rewritten in place has no single introduction and
refuses.

**G2 — that commit introduced the whole identity, already sealed, into a tree
that had no root.**
The introduction commit's first parent contains none of
`root/trust-policy.json`, `root/lightweight-policy.json`, `root/trustees.yaml`,
`root/trustees.public.pem`, `root/gates.lock`, and the introduction commit adds
all of the files the base tree now carries for this identity. This is the
git-readable shape of "copied in", as distinct from "produced by a ceremony",
which would show a policy written first and a bundle added after a signing step.
It is *evidence of copy*, not proof, and is treated as such — see Q4.

**G3 — no signature attributable to the pinned key exists anywhere in history.**
Walk every commit from the introduction commit to the base ref. For each, verify
the root-policy bundle, `root/recovery.sig`, and the root-approval artifacts the
harness records, against the **pinned** public key
(`root/trustees.public.pem` as of the base tree). Any artifact verifying under
that key means the key existed at some point, which contradicts "never held" and
refuses. This is the check that cannot be satisfied by editing files: a
signature either verifies against `11:c9:af:83...` or it does not, and producing
one requires the key.

**G4 — the ledger cannot contradict G3, and is not consulted as if it could.**
The ledger is `unknowable` for LegacyPilot and this neither helps nor hinders. The rule
is: a ledger verdict of `authorized` refuses G3's presumption outright; anything
else leaves the decision to G3, which is the stronger test — G3 covers history
the ledger never saw.

For LegacyPilot, on `dae8ee5`, G1–G4 were **claimed to** hold: the identity was
introduced on 2026-11-26 in one commit, into a tree with no root, and (the claim
went) nothing in the 269 commits since verifies under `11:c9:af:83...`.

That last clause was wrong, and it was the load-bearing one. Measured on
2026-12-06 against the merged code: the bundle at HEAD carries
`publicKey.hint` = `11c9af83...` — the pinned key itself — and its signature
verifies over `lightweight-policy.json` as that file stood at `daabecbc`. The
pinned key existed and signed. G3 refuses, and it is right to: LegacyPilot's state is
"the key was used and then lost", not "the key never existed". See ADR 0031.

Numbers in the original sentence were also off: `dae8ee5` is a change-harness
SHA, not LegacyPilot's, and LegacyPilot's main was 56 commits deep, not 269. The case was
reasoned about rather than run, which is how a false premise survived review.

The `recovery.json` a submitter writes for this path is a **declaration**, not
the evidence — the evidence is G1–G4, and
the declaration only says which classification the submitter claims so the
classifier knows which gates to run.

### What the criterion does not say

It does not say the deployment is safe. It says the pinned identity was never
operational. An operator who genuinely held the key but produced no signature
ever — merged no C0 change under it, approved nothing — satisfies G3 by
inactivity, not by non-existence. That case is indistinguishable from LegacyPilot's
by every check available and is admitted alongside it. This is stated as a
limitation rather than closed, because closing it requires exactly the evidence
ADR 0028:196 says cannot exist.

## Q3. Which path admits it

Candidates, evaluated.

**(a) C0, admitted by the owner alone.** Rejected as stated. "The key does not
exist" is the submitter's claim; taken from the pull request it is the exact
confusion ADR 0028:257-274 separates — an owner recovering from a dead key and
an attacker with a fresh key produce identical trees. Owner authority alone is
what genesis has *before any root exists*; a tree that pins a root has something
to lose.

**(b) A new classification, `ROOT_NEVER_HELD`.** **Chosen.** It is (a) plus an
admission condition the submitter cannot assert: G1–G4. It is a new state
because it is a new state — "pins a root that was never held" is not genesis
(nothing is pinned) and not keyless recovery (the key may have existed and
signed). Collapsing it into either makes the other's evidence rules wrong for
it.

**(c) A standing grant.** Rejected, and not for the reason it usually is. A
standing grant is root-signed (`docs/design/admission/c0-standing-grants.md:9`,
`:11-20`), so for a keyless deployment it is unreachable. More importantly, even
if a repository had such a grant from an earlier root, admitting an
unreferenced root swap through it would let the grant outlive its signer —
which is the property C0 exists to prevent.

**(d) Do nothing; keep merging by admin bypass.** This is what happens today
and ADR 0028:334-339 already rejected it: it works, leaves no record, and
teaches every reader that the C0 path has a hole.

Admission for `ROOT_NEVER_HELD`, all of which must hold:

1. the changed paths are a subset of `ESTABLISHMENT_PATHS`
 (`root_establishment.py:77-87`), and the pull request adds no path outside
 it;
2. the base tree pins a root (`anchor_of(base)` returns a fingerprint) — this is
 the test that separates it from genesis;
3. G1, G2, G3 hold, and G4 does not refuse;
4. the actor is the repository owner, established from the gate's token, the
 same mechanism genesis uses (`classify_for_actor:353-375`);
5. the head tree pins a *different* fingerprint and is internally consistent
 and sealed, checked with `require_seal=True, verify_seal=True` against the
 **incoming** key — the incoming policy must be genuinely signed by the key
 being installed, because unlike a recovery there is no outgoing key to
 verify, and if nothing here is verified the whole change is a file write;
6. `root/recovery.json` is present with `kind: root-never-held`, and
 `outgoing.fingerprint` equals the base anchor. No `root/recovery.sig`: a
 signature by a key that was never held is a contradiction, and one that is
 present alongside a declaration that retires something is NOT refused by
 `_stray_recovery_signature`. At `root_establishment.py:765` the test is
 `if RECOVERY_SIGNATURE in changed and _declares_retirement(base, head): return
 None`, and `_declares_retirement` is true precisely when the head pins a
 different fingerprint than base - which a root-never-held change does. The
 function therefore returns None and the stray signature passes. This ADR
 requires a NEW check: `_stray_recovery_signature` must be narrowed, or the
 classifier must refuse `recovery.sig` outright when `kind: root-never-held` is
 declared. Until that lands, nothing in the code refuses it;
7. `root/root-surrenders.json` is added (Q5).

Item 5 is worth its own sentence because it is the opposite of the keyless
recovery path: there, the head's seal is *shape-checked* because the outgoing
key is what matters; here, the incoming key is the only cryptography in the
change, so it must be a real verification. A `ROOT_NEVER_HELD` admission that
does not verify the incoming seal would install a root nobody proved they hold
— which is how LegacyPilot got here.

The classification name and the `kind` value deliberately differ from
`genesis` and from `lost-key`: the ledger, the permit's `establishment` block,
and `git log root/recovery.json` then record which of the three admissions
happened, and none of them can be mistaken for another later.

## Q4. Can a deployment that has a root claim it never did?

This is the question the whole ADR exists to answer, and the answer is
partial by construction.

**An attacker who holds the root key cannot pass G3 if they ever used it.**
Using it leaves a signature — a bundle, a root approval, a recovery. G3 finds
it and refuses. To pass G3, the deployment must have produced *no signature
verifying under the pinned key, ever*, in the history from introduction to
base.

**An owner who holds the root key and never used it can pass G3.** They are
admitted, and G2 does not stop them either: an owner can rewrite the introduction
commit's shape as easily as they can write a new one, so "it arrived as a copy"
is a property of history they control.

What it costs them is the surrender. From the moment `root/root-surrenders.json`
exists (Q5), this deployment can no longer take the keyless path for any future
root, and the surrender is permanent and visible in `git log
root/root-surrenders.json`. The cost of lying is losing the path that lying
avoids. Note precisely what that does and does not do: **it binds an owner who
has no key, and it does not bind an attacker who does.** An attacker already able
to sign needs neither the keyless path nor this one. The surrender is a price on
convenience, not a wall against a holder of the key, and this ADR does not
pretend otherwise.

**An attacker with write access but no key** is the case this path most
resembles, and is the case it cannot distinguish from LegacyPilot by any check. The
defense is not detection, it is that this attacker's change is *the same change
LegacyPilot needs*: a new root, a new sealed policy, and an owner account behind the
token. ADR 0028:161-176 already reasons that an owner with write access can do
this through the host's admin bypass; the ADR's contribution is recording it,
not preventing it. The same reasoning applies here, and it is stated rather
than dressed up.

**The one defense that is real:** G2 requires that the identity arrived as a
copy — whole, sealed, into a tree with no root — and G3 requires that nothing
under it was ever signed. Neither is true of a root produced by a ceremony,
which writes a policy first and adds the bundle second. An attacker cannot
retroactively satisfy G2 for a root that was properly produced without rewriting
history, and rewriting history is visible in every commit sha that follows.

What remains, and is accepted: a deployment whose root was produced by a
ceremony, whose key was then destroyed before any use, whose policy was
committed in a single sealed commit, and whose ledger predates the field, is
admitted as `ROOT_NEVER_HELD` if an owner asks. It is indistinguishable from
LegacyPilot. Its cost is the surrender in Q5.

### Rejections that the check must implement

| attempted | refused by |
|---|---|
| delete `root/` and claim genesis | `anchor_of` on the base still pins; the head has no trustees — `tampering` (`root_establishment.py:961-968`) |
| add `root/root-surrenders.json` to a repository that never pinned a root | G2's "the introduction commit added this identity" fails; and `root-surrenders.json` is not in `ESTABLISHMENT_PATHS` unless added for this path, which is itself a `root/**` change |
| a second `ROOT_NEVER_HELD` after the first | Q5's `root-surrenders.json` history test |
| `kind: root-never-held` with a `root/recovery.sig` present | **new check required** - `_stray_recovery_signature` currently lets it through (`:765` returns None when the head changes the pin) — a staged signature is evidence someone produced a root signature |
| swap only the policy's `root_fingerprint`, keep `trustees.yaml` | item 5 / `_consistency_error` |
| claim the path while the ledger says `authorized` | G4 |
| sign a declaration with a key that never existed and expect it waived because "the head seal verifies" | item 5 and 6: the verification is of the **incoming** policy by the **incoming** key; that proves the new key works, never that the old one did not |

## Q5. Preventing a second genesis

Two mechanisms, both rooted in files the pull request cannot delete without the
deletion being visible as a change to themselves.

**1. `root/root-surrenders.json` is append-only and permanent.**
A `ROOT_NEVER_HELD` change adds one entry:

```json
{
 "schema": "change-harness/root-surrenders/v0.1",
 "surrender": {
 "kind": "root-never-held",
 "fingerprint": "11:c9:af:83:...:ac:8d",
 "key_id": "zeren-root-2026-11",
 "declared_at": "2026-12-06T02:00:00Z",
 "operator": "<the owner account the token established>",
 "surrender": "this deployment forfeits the keyless path for this root and every later one"
 }
}
```

The file is in `root/` and therefore C0. It is **additive only**: an entry may
be appended, never removed or edited. The classifier enforces both directions:

- a change that removes or rewrites an existing entry is `tampering`. The
 guard is new work, not an existing mechanism: the reading of both sides of
 the diff that ADR 0028:200-205 and `docs/design/history/root-establishment.md:16-20`
 argue for is what makes a removal visible at all, and
 `docs/design/history/root-lifecycle.md:285` claims a deletion test at
 `root_establishment.py:341-352`. The line number has drifted - those
 lines are `classify`'s docstring - but the guard does exist:
 `tests/test_root_establishment.py:625`
 `test_deleting_the_root_cannot_pose_as_a_first_ceremony`, backed by the
 "the base tree pins ... but the pull request has no root/trustees.yaml"
 refusal in `classify` at `:965-970`. So the design document is right
 about the guard and wrong only about where to find it. The case this
 ADR adds must not lean on it: that guard covers deleting `trustees.yaml`,
 and the change here installs a different one;
- a deployment with a non-empty `root-surrenders.json` in its **base** tree
 cannot take `ROOT_NEVER_HELD` again. This is the same "genesis is over once
 the pin exists" property ADR 0028:245 asserts for genesis and
 `docs/design/history/root-establishment.md:295` states for genesis ("It does not
 make genesis repeatable"), made explicit for this path.

**2. The classification is a function of base history, which only moves
forward.**
G1 requires a single introduction commit that its parent does not contain a
root. After the first `ROOT_NEVER_HELD` lands, the base contains a root, and
the introduction commit for the *new* identity is the one this change just
merged — whose parent **does** contain a root (the one being retired). So G2
fails on the base. Re-entering the path requires rewriting the introduction
commit, which changes every sha after it.

**3. The surrender is the real cost, and it is a commitment the gate must
enforce.** Once `root-surrenders.json` exists, the intent is that the keyless
route (`RETIREMENT_WITHOUT_KEY`) is closed for that deployment too — a
deployment that has just declared "my previous root was never held" should not
later profit from a ledger that happens to cover a *later* root. **The merged
code does not do this today:** `classify_for_actor:377-390` asks only whether
the ledger `proves_unused` for the base key, and an entry in
`root-surrenders.json` is not consulted. So this ADR's implementation must add
that check — "a deployment with a surrender entry may not take
`RETIREMENT_WITHOUT_KEY`" — or the surrender is a record with no effect.

With that check, the property holds: a deployment takes this path once, and it
forecloses the other unreferenced path for good. That is what stops this path
from becoming a standing backdoor. Without it, the path is narrowed only by
G1/G2 (history shape), which is weaker.

## Implementation shape (for the PR that follows)

The change, as implemented:

```
root_establishment.py
 ROOT_NEVER_HELD = "root-never-held" new kind, not in ADMITTED
 classify() inside the "a root is pinned / a different key" retirement
 branch: if the declaration's kind is root-never-held, evaluate every
 condition the two *trees* show and return ROOT_NEVER_HELD - never admit
 classify_for_actor() treat ROOT_NEVER_HELD like RETIREMENT_WITHOUT_KEY for the
 owner check; additionally require no prior surrender entry, and add the
 surrender check to the keyless branch
 never_held_verdict() the tree-only entry point: the same classification
 with the owner gate, still never admitting. extra carries
 {"never_held": True} and nothing else
 EstablishmentVerdict.admitted_never_held() the only way a ROOT_NEVER_HELD
 verdict admits; refuses any other kind, called only by verify
 ESTABLISHMENT_PATHS += "root/root-surrenders.json"
 _stray_recovery_signature does NOT refuse root/recovery.sig on a
 change that retires something, and _declares_retirement counts a
 changed fingerprint as a retirement - which root-never-held is.
 Narrow the exemption to declared kinds other than root-never-held,
 and pin it with a test.
verify.py
 _root_evidence_for unchanged; this path does not consult the ledger for
 admission (G4 is a refusal condition, not a proof condition)
 _establishment_verdict: a change that declares root-never-held routes to
 _never_held_admission instead of classify_for_actor
 _never_held_admission: tree checks -> walk -> G4, and builds the admitting
 verdict from what the walk observed
 _walk_never_held: G1/G2/G3 against the base checkout, returning a private
 _WalkOutcome - a conclusion or a refusal, never a summary a caller can fill in
```

**Where G1–G4 runs, and why not the first option in the open questions.**
Open question 2 offered two answers: a prepared history summary passed to
`classify`, or the check moves to a caller with the repository. This ADR chose
the first, on the argument that a caller-supplied history would be
cross-checked "the same way `outgoing_key` is".

That argument does not hold, and the implementation found out why. `outgoing_key`
is cross-checked against something the classifier can read: the base tree's PEM,
whose digest it compares. A history summary has no such counterpart. Its fields -
`walked`, `introduced_whole`, the empty verified tuple - are all things the
summary says about *itself*, and `classify` reads no git, so a crafted summary
(`introduction_commit="0"*40`, `walked=True`, no verified artifacts) was
indistinguishable from a real walk. A guard on the dataclass cannot fix it
either: the constructor has no repository, so it cannot tell a real introduction
commit from forty zeros.

So the check moved to the caller, which is the second option. Nothing in
`root_establishment` accepts a claim about history, and no structure in the
package carries one. The code that decides "nothing verifies under this key" is
the code that ran the verifier, which is the only arrangement in which that
sentence is evidence rather than assertion.

**G3 fails closed on shapes it cannot read** (item F of the implementing task):
every file under `root/` that is not a declaration is treated as a possible
signature, and one this walk cannot parse refuses rather than being skipped. A
ceremony's custom format (`.asc`, `.p7s`, `.gpg`, `backup-key.pem.signature`)
therefore refuses instead of hiding. Declarations (`.json`, `.pem`, `.yaml`,
`.lock`, `.md`) are listed as such and are not treated as signatures.

**G2 is stricter than this ADR's six-file list** (item H): a first parent that
carries *any* file under `root/` refuses, not only one of the six identity
files. A rootless tree carries none, so a `README.md` in the parent is the same
signal one step quieter. This is a known, intentional narrowing and is recorded
here rather than left implicit in the code.

## Consequences

- LegacyPilot can install a usable root without disabling protection, and the record
 of why is in `root/recovery.json` plus `root/root-surrenders.json`.
- Every later change to LegacyPilot's root needs a signature by the new key, or a
 genuine keyless recovery on a ledger that covers the whole governed life.
 This is the first time that sentence is true of LegacyPilot.
- `doctor` gains nothing here; the state is only detectable with history, which
 doctor does not have. Recorded rather than invented.
- ADR 0028 gains a section and four edits, listed in "This amends ADR 0028" above.

## Trust boundary: what this path moves, and to whom

This path does not create authority. It **relocates** the existing root
authority onto a different question, and the relocation has three edges that
must be written down or they will be discovered the hard way.

**1. "Repository ownership is root authority" is a declaration, not something
the code can falsify.** An admission needs `admin` or `maintain` on the GitHub
repository, read from GitHub, not a signature from any key. G3 then proves "no
artifact ever verified under the pinned key" — and for a key that never
existed, that is true by construction. So anyone who holds repository admin can
declare `root-never-held` and install *their own* key, with G1–G4 all passing.
The surrender is a cost only on the *second* attempt (Q5); it does not gate the
first. This is the design's real anvil: root authority is anchored in the
GitHub admin list, which is a mutable fact owned by another system. It is the
same anchor genesis already uses, not a new weakness introduced here — but for
genesis "no root exists yet" is checkable, whereas here the claim is about a
key that was *declared* and never used, and no cryptography contradicts the
claimant.

**2. The surrender record is an unsigned boolean.** `root/root-surrenders.json`
makes the path once-only, but nothing signs it. An entry saying
`"surrender": true` costs the same to rewrite as a comment. It is a durable
*record* of intent, not a cryptographic commitment. What actually limits
replay is G2 (the identity cannot be introduced twice into a rootless parent)
and the fact that a real second attempt would need a different pinned key. The
surrender file is the human-readable trail, and should be treated as such.

**3. Line endings matter, but only on the branch that binds by digest.** A
sigstore bundle that carries a `messageDigest` is compared against the policy's
actual bytes, and the compare is hard (`#587` exists because it once was not).
On that branch a checkout with line-ending conversion changes the bytes, the
digest stops matching, and the walk refuses - safely, but with a message that
names the policy rather than the line endings, which sends the reader to the
wrong place. A bundle with no `messageDigest` is not compared at all: the
signature is tied to the policy by name alone. So "the digest equals the policy
bytes" is true only when the bundle carries one, and any runner evaluating this
path must check out the base with `core.autocrlf=false` to keep that branch
converging.

**3a. `root/gates.lock` cannot defend itself.** The pins that make a gate script
or verifier digest auditable live in the same tree the gate evaluates. An actor
who can change `verify.py` can recompute `verifier_digest` and commit it in the
same change, so the lock proves consistency, not authorship. This is a property
of every self-describing pin, not of this path; it is recorded so that "the
pins match" is not read as "nobody touched the verifier".

## Alternatives rejected, restated in one line each

- **Treat `unknowable` as unused.** ADR 0028:196-204; reopens the collapse.
- **Owner alone on a pinned root.** Q4; identical trees for owner-with-dead-key
 and attacker-with-fresh-key.
- **Standing grant.** Root-signed; unreachable for the deployment that needs it.
- **Delete `root/` and call it genesis.** `tampering`, already refused by code.
- **Seed the ledger with a synthetic "root declared" event.** Fabricates a
 history record and makes the deployment's ledger assert something it did not
 observe, which is what §"区分铁律" forbids in the operational docs: one value
 must not mean both "nothing happened" and "nothing was recorded".

## Open questions

1. **G2's strength.** Is "introduced whole and sealed into a rootless parent" a
 reliable signal of copying, or does a legitimate ceremony sometimes produce
 the same shape? Verified only by reasoning here; needs a constructed test
 case before implementation.
2. **Where G1–G4 runs.** In `classify` via a prepared summary, or in the caller.
 The PR that implements this must decide, and must not let the head tree
 influence the answer.
3. **`root-surrenders.json` vs reusing `root/recovery.json` history.** The
 surrender is a different fact from a retirement and should not share a file;
 but it adds a second `root/` file whose first write is itself
 establishment-shaped. Recorded, not resolved.

## References

- [ADR 0007: The root of trust belongs to each deployment](0007-root-is-per-deployment.md)
- [ADR 0013: The C0 approval path](0013-c0-change-approval-path.md)
- [ADR 0028: A deployment whose root key is unavailable can recover its root](0028-root-recovery.md)
- [C0, embedded root, and trusted gate](../design/authority/c0-and-root.md)
- [Design: how a root becomes trusted](../design/history/root-establishment.md)
- [Design: root identity lifecycle state machine](../design/history/root-lifecycle.md)
- [Design: retirement of a root without its key](../design/history/retirement-without-key.md)
- [R3 standing grants and reviewer quorum](../design/admission/c0-standing-grants.md)
