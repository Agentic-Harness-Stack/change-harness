# ADR 0028: A deployment whose root key is unavailable can recover its root

Status: Deferred/Experimental by ADR 0040 (2026-12-09); code is not a v0.1 authority claim; quarantine/delete pending.
Date: 2026-12-04

## Context

Change Harness ships a solo 1-of-1 root. `docs/operations/root/root-ceremony.md` is
explicit about the consequence:

```text
- Document that loss of the only key may be unrecoverable.
- A freeze token must be usable without the offline key.
- Publish a successor key before rotation.
- Rotation is a C0 change and requires the root principal.
```

The second and fourth lines together define a state from which a deployment
cannot escape:

1. Every change under `root/**` is C0 (`docs/design/authority/c0-and-root.md`).
2. C0 requires a root approval (ADR 0013), and a root approval must be signed
   by the root key.
3. Rotation is a C0 change.

So a deployment that loses the private half of its root key cannot rotate the
root, because rotating requires the key it no longer has. It cannot change
`root/**` at all. It cannot sign an approval for anything C0, including the
one change that would give it a working key back. The deployment stops being
able to protect itself, and the tooling offers no path out other than editing
the repository's protection settings by hand.

`root/revocations.json` exists and carries an epoch, but it is a *record*, not
a recovery path: as its own description says, "an entry here does not by
itself block anything until the gate checks it". Nothing in the tree turns a
revocation into a usable successor root.

### This is not hypothetical

LegacyPilot is in exactly this state today. `root/trustees.yaml` pins
`11:c9:af:83:da:22:29:54:85:05:36:45:89:42:05:04:79:4d:5c:ea:a6:00:ca:a2:d0:1f:a6:d5:b5:2f:ac:8d`;
`root/trustees.public.pem` matches it; the committed
`root/lightweight-policy.bundle` verifies against that public key, so all of
it is internally consistent and passes every check the harness runs. The
private half does not exist: a full scan of the host found 35 private keys and
277 public-key copies, none exporting that public key, and the commit that
introduced the identity (`149278234`, 2026-11-26) added the public files
without ever running a ceremony.

Every open LegacyPilot pull request that touches C0 is therefore permanently
blocked, and the harness reports it as `C0 change requires root approval`,
which is true but describes a state the deployment cannot act on.

A second, worse property: nothing in the tooling notices. `doctor` reports
`PASS live-root-identity` because the files carry no factory identity and no
unfilled placeholders. A copied-and-never-generated identity is as internally
consistent as a real one. The deployment is told it is healthy.

## Decision

A deployment may perform a **root recovery** without the outgoing root key,
provided the recovery is explicit, auditable, and narrower than ordinary
rotation.

Root recovery is not a bypass of C0. It is the one operation for which the
root principal's authority comes from repository ownership rather than from
the outgoing key, and it is admitted only when the deployment declares that
the outgoing key is unavailable.

### What a recovery must contain

A recovery pull request changes exactly these files:

```text
root/trustees.yaml              the new trustee id, key id and fingerprint,
                                plus a recovery record naming the outgoing root
root/trustees.public.pem        the new public half
root/lightweight-policy.json     root_fingerprint moved to the new root
root/lightweight-policy.bundle  signed by the new root
root/recovery.json              new: what happened, and why
```

and nothing else. A recovery pull request that touches any other path is
classified C0 by the ordinary rules and needs an ordinary approval.

### `root/recovery.json`

```json
{
  "schema": "change-harness/root-recovery/v0.1",
  "kind": "lost-key",
  "outgoing": {
    "key_id": "zeren-root-2026-11",
    "fingerprint": "11:c9:af:83:...:ac:8d",
    "last_good_ref": "<sha of the last commit where the outgoing root was valid>"
  },
  "incoming": {
    "key_id": "zeren-root-2026-12",
    "fingerprint": "a9:9e:86:3d:...:eb:2f"
  },
  "reason": "free text: what happened to the outgoing key",
  "operator": "the human who performed the ceremony",
  "declared_at": "2026-12-04T03:00:00Z"
}
```

`kind` is `lost-key` or `compromised`. The two differ in what the gate does
with permits already issued under the outgoing root: a `lost-key` recovery
leaves the ledger intact, and a `compromised` recovery revokes outstanding
permits by bumping `epoch` in `root/gates.lock`.

`last_good_ref` is what makes the claim checkable. The harness re-reads the
outgoing identity as of that ref and confirms it names the fingerprint being
retired, so a recovery cannot silently discard a root that was working.

### Why ownership is enough

The threat C0 defends against is an agent changing the rules that govern it
(`docs/design/authority/c0-and-root.md`: "If an agent can change C0, it can authorize
itself"). A recovery pull request is authored by the repository's owner, who
already holds the ability to change every protection setting, delete the
branch, and edit `root/**` through the host's own admin bypass. Requiring a
root signature for it does not withhold authority from anyone who lacks it;
it only withholds the ability to *record the change in the repository* from
the one party who has every other way to make it.

The gate therefore admits a recovery on these terms:

- the actor is the repository owner, verified from the token the gate runs
  with, not from a claim in the commit;
- the pull request changes only the listed files;
- `root/recovery.json` parses, its `outgoing.last_good_ref` resolves, and the
  identity at that ref names the retired fingerprint;
- `root/recovery.sig` is a signature by the **outgoing** root over the
  recovery's commitment, and it verifies against the base root's public key -
  **or** the recovery declares `kind: lost-key` and the ledger proves the
  outgoing root never authorized anything (see below);
- the incoming identity is internally consistent: `trustees.yaml`,
  `trustees.public.pem`, and the policy's `root_fingerprint` all agree, and
  the policy is sealed by a signature;
- the incoming fingerprint differs from the outgoing one.

If any of those fail, the pull request is an ordinary C0 change again and
needs an ordinary approval.

### Ownership alone is not enough

An earlier draft of this section admitted a lost-key recovery on ownership plus
a checkout-only file list. That is not sufficient, and the tests that blocked
an earlier attempt say why:

> "The whole hole: a fresh key repoints the root and signs everything."

**An owner recovering from their own dead key and an attacker with write access
and a fresh key produce byte-for-byte identical trees.** The file list cannot
tell them apart, and neither can the actor check: both are the owner account.

What separates them is whether the outgoing root ever *did* anything. A root
that never signed protects nothing, so replacing it costs nobody their
protection. A root that signed is protecting something, and replacing it without
a signature is the attack.

So loss-of-key recovery carries a second gate, and both must pass:

| gate | evidence |
|---|---|
| 1 | the actor is the owner, verified from the token |
| 2 | the ledger shows the outgoing root never authorized an event |

Gate 2 is answered by the ledger's `root_key_id` field (`#591`) and its
three-state reader (`#593`), and it is collected - never granted - by
`scripts/root_activation_evidence.py` (`#595`). Exactly one verdict admits:
`not-involved`. `authorized` refuses, because the key did sign. `unknowable`
refuses too, and the next section is why.

A third state exists where there is no *outgoing key to check at all* - the
deployment pins a root whose private half never existed. It is not a recovery,
and the keyless route above is closed to it for the same reason `unknowable`
closes it: no ledger can testify about the period before it began. It is
admitted on its own terms, `root-never-held`, and the section *A pinned root
that was never held* below points there.

### The boundary of that evidence: a ledger cannot testify about its own absence

A ledger begins when it begins. Events recorded before it existed were never
written, and no later record can retroactively establish that nothing happened
then.

This is not hypothetical, and the deployed example is worth stating precisely
because the loose version of it is wrong. LegacyPilot's root is declared, its public
key is present, and its policy carries a real sigstore seal - all three name
`11:c9:af:83...`, so the root is not a placeholder. What cannot be established
is whether that key ever *signed an approval*. Its ledger starts at seq 1 on
2026-11-27 with PR #253, the root was declared on 2026-11-26, the repository
had already merged pull requests before either date, and every event predates
`root_key_id`:

```
events 36 | carrying root_key_id 0 | root_authorization unknowable
```

`unknowable` is the correct answer here, and it is not a defect to be fixed by
improving the reader. The period before the ledger began was never recorded, and
no later record can retroactively establish that nothing happened in it.

**Such a deployment cannot take the keyless path. This is a property of the
evidence, not a gap to be worked around.** The tempting workaround - read
`unknowable` as "no evidence of use, therefore unused" - is precisely the
collapse the three-state reader exists to prevent: it would let any deployment
manufacture a clean history by destroying its ledger, and a deleted branch and an
empty branch are indistinguishable.

A deployment in this position has one honest path: **re-establish the root**,
and record the earlier period as *unprovable* rather than as clean. Marking it
unprovable is not a failure of the process - it is the accurate description, and
it is the only one that stays true.

"Re-establish the root" is not a synonym for "delete `root/` and start over":
the base tree still pins the old fingerprint, so the deletion is `tampering`.
The path that does exist is ADR 0029's `root-never-held` - the pinned identity
was copied in and never held, which history can confirm and the classifier
alone cannot. See *A pinned root that was never held* below.

The practical rule for new deployments: **run the ceremony before the first
merge that the harness enforces.** A root declared and activated at genesis
gives the ledger a starting point that covers the deployment's whole governed
life, and the keyless path remains open for as long as the ceremony is followed.

### Genesis: where the seal comes from

This ADR was written for recovery, where an outgoing root exists and the
incoming one arrives *already signed*: a deployment with a working private
half runs the ceremony before it says the old key is gone. A first
ceremony - genesis - has no such predecessor. The repository has never had
a root, so there is no outgoing key to seal the first policy with, and the
policy that installs the first root cannot be sealed by a root that does
not yet exist.

The admission rule is therefore stated once per state:

| state | policy seal required at admission |
|---|---|
| genesis: a base that is genuinely rootless (nothing pinned at all) | the incoming `trustees.yaml`,
`trustees.public.pem`, and the policy `root_fingerprint` must agree; a
`*.bundle` that is present must be a real signature, but its absence is
allowed |
| recovery (base pins a root) | the incoming policy must be sealed, because
the deployment still holds the key that can produce a seal |

Verified on this repository's own tree: with the seal demanded
unconditionally, a first ceremony built from the real `root/` files fails
with `no signature bundle beside trust-policy.json` while the identity is
otherwise perfectly consistent. Genesis therefore calls the consistency
check with the seal not required; it still refuses a bundle carrying the
literal `UNSIGNED`, which is a placeholder and not an absence.

The refused case is unchanged and is why this relaxation is narrow: a
deployment that *had* a root cannot re-enter genesis by deleting it. The
base tree's signed policy still pins the old fingerprint, so the deletion
is `tampering`, not a first ceremony.

### Recovery rests on the retiring root's signature; genesis rests on the owner

The two admissions have **different credentials**, and neither implies the
other:

- A **recovery** is admitted on a signature by the *outgoing* root - the key
the base tree pins. The recovery pull request carries `root/recovery.sig`, a
signature by that retiring key over the recovery's commitment, and the
classifier refuses the change unless a verifier built against the base
root's `trustees.public.pem` accepts it. The owner's login is not consulted;
a recovery that only the owner could push is not one the outgoing key signed.
- A **genesis** has no outgoing key and therefore no signature to check. It
  is admitted on the actor's authority instead, established from a token
  against *this* repository.

This genesis rule is about a base that pins *nothing*. It does not cover a base
that pins a key nobody ever held: there the outgoing identity exists as a
declaration, and the distinguishing facts are the history of the tree rather
than the tree itself. That is ADR 0029, and the next section states the
boundary.

So "recovery is a property of the trees" is true only because the trees carry
the retiring root's signature. Before this was so, the seal was a string in a
JSON file that was never checked: a change that repointed the root at a
freshly generated key, with a well-formed `recovery.json`, was classified a
recovery and admitted - by anyone who could open a pull request, without the
old key. Verifying the seal against the base root's key is what makes the
sentence mean what it says.

The incoming policy's own seal - the `*.bundle` - is still required, but it
proves only that the deployment can sign with the key it is installing. It is
not the credential a recovery rests on, for the same reason a genesis is not:
anyone can generate a key and sign their own policy with it. The band between
them is the retiring root's key, which only a deployment that held it can
use.

### A pinned root that was never held

The two states above are both about a key that exists somewhere. There is a
third, and this ADR's genesis rule does not cover it because the base tree is
not empty: the deployment pins a root whose private half was never generated.
The public key was copied in, the policy was committed beside it, and no
signature ever came from it.

This is not genesis. Genesis is "the base pins no root"; this base pins one.
It is not a recovery either: there is no outgoing key to sign anything, and
the keyless route needs a ledger that covers the deployment's whole governed
life, which a deployment in this position does not have (ADR 0028:196-204).

The decision is ADR 0029. What matters here is the boundary: genesis is about
an **empty** base, and it is admitted on the owner's authority alone. The state
where an identity is present but was never held is decided on its **history** -
one introduction commit, the identity added whole into a rootless parent, and
nothing under it verifying under the pinned key - which only a repository can
answer. The classifier sees trees and names the case; it never admits it.

### The retiring key is derived from the base tree, never named by the caller

`classify` is a plain function, so "the caller passed the outgoing key" is a
claim rather than a fact. If the caller named the **head's** key as the
outgoing root, a freshly generated key would sign its own swap and every
signature would verify: the recovery would be admitted on evidence the
attacker produced. That is exactly the shape this document's "signature by the
retiring key" sentence is meant to exclude, so the key cannot be an input the
caller chooses.

The rule the code enforces (`root_establishment._outgoing_key_error`): in the
recovery branch, the key a signature is checked against is
`root/trustees.public.pem` **as the base tree ships it**, and the caller's
`outgoing_key` argument is only cross-checked against it - by the SHA-256 of
its PEM body, the same digest the pinned fingerprint is. A caller that passes
any other key, or a key that is not a readable PEM, is refused as `tampering`
before a signature is consulted. A verifier with no key to bind it is refused
too, because which key it is bound to is then unknown.

This closes an ambiguity rather than an exploitable path: `verify.enforce`
already passed the base tree's key, so no shipped admission was wrong. But a
function whose safety rests on every caller passing the right value is one
that will one day be called by someone who does not, and the sentence above
would then be false. Pinning the source in the classifier is what makes it
true by construction.

### What it does not do

- It does not let a deployment recover without a repository owner. Recovery is
  performed by the owner, offline, exactly like a first ceremony.
- It does not make a lost key recoverable. The lost key is lost. This ADR is
  about the deployment continuing to function with a new root, and it exists
  because the alternative is a deployment that can never merge another C0
  change.
- It does not relax anything for the incoming root. The first C0 change after
  a recovery needs a root approval signed by the *new* key, like any other.
- It does not cover a deployment whose `root/**` is protected by something
  other than the harness's own verdict check. There the host's ruleset is the
  authority and this ADR is silent.

## Consequences

### A deployment in this state is diagnosable

`doctor` gains a `root-signature` check. It cannot verify cryptography without
becoming a signer, but it can and must catch the states that produce the
symptom: a pinned fingerprint that does not match the shipped public key, a
policy that names a different root than `trustees.yaml`, and a bundle sealed
with the literal `UNSIGNED`. Those are the shapes a botched or copied ceremony
leaves behind.

It cannot distinguish a working root from a correctly-copied one; nothing
offline can. That limitation is recorded here rather than papered over. A
deployment that needs to know whether it can produce an approval runs a real
`cosign sign-blob` with its key, or watches its first C0 change fail.

### The recovery path is the only one

Rotation still requires the root principal, and rotation still requires the
outgoing key. Recovery exists beside it for the case where that key is gone.
The distinction is worth keeping: rotation is routine and should never be
needed as an escape hatch, because an escape hatch that is always available
is an escape hatch someone will use.

### Recorders

`root/recovery.json` is committed history. `git log root/recovery.json` is the
list of every root this deployment has ever had, and why each was replaced.
That is more than the previous design offered, where a recovered deployment
left no trace beyond a changed fingerprint.

## Alternatives considered

**Trust the host's admin bypass and say nothing in the repository.** This is
what an operator does today when they hit this wall: they merge with a bypass
and the reason lives in a chat message. It works, and it leaves no record, and
it teaches every future reader that the C0 path has a hole. The gate should
say what it means.

**Let a standing grant authorize recovery.** Rejected: a standing grant is
signed by the root, and the root is the thing that is missing.

**Pretend a first ceremony is not a C0 change.** A first ceremony adds
`root/**` to a repository that had none, so the ordinary rules classify it
C0. Carving out `root/**` when the directory is new would mean any deployment
could add a root without review. Recovery, which states its reason and is
checkable against history, is the narrower permission.

**Have the harness hold a copy of every consumer root.** Rejected by ADR 0007:
the harness does not ship a root a consumer can inherit, and holding one would
make it a custodian of every deployment's key material.

## References

- [ADR 0007: The root of trust belongs to each deployment](0007-root-is-per-deployment.md)
- [ADR 0013: The C0 approval path](0013-c0-change-approval-path.md)
- [ADR 0029: Installing a first root on a deployment that never held one](0029-genesis-for-a-deployment-that-never-had-a-root.md)
- [C0, embedded root, and trusted gate](../design/authority/c0-and-root.md)
- [Root key ceremony (T0)](../operations/root/root-ceremony.md)
- [Consumer root onboarding](../operations/start/consumer-root.md)
