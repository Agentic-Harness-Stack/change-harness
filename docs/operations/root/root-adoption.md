> Deferred and quarantined in v0.1: lost-root establishment is not an admitted
> authority path. No record is audited; the former LegacyPilot records were removed.
> See [root limitations](root-limitations.md). The canonical continuity design
> is [root-continuity.md](../../design/authority/root-continuity.md); a new root
> is a new deployment root, not a recovery of the old identity.

# Adopting a root on a deployment whose key is gone

Status: written 2026-12-07. This is the template and the procedure that
[ADR 0033](../../adr/0033-establishment-only-from-an-external-establishment-record.md)
`§The adoption procedure` names as part of the deliverable, at item 2. It answers
two questions a deployment and the reviewers both ask, and answers them once:

* what the adoption pull request must *say* (the three fields below), and
* what happens, in order, when it is opened (steps 1–5).

Nothing here is a new rule. Every refusal it defers to is in the ADR or in the
code it points at; this document exists so nobody has to re-derive the procedure
from the ADR at the moment a real deployment is blocked on it.

## When this procedure applies, and when it does not

Use it only when all of these are true:

* the deployment once held a root key and signed **at least once** — it has a
  `known_use` it can name (a sealed policy bundle under `root/`, listed in
  `establishments/<slug>.json`'s `claim.outgoing.known_use`);
* it no longer holds the private half of that key, and cannot recover it;
* exactly **one** installation commit separates the base it adopts from its head.

If the deployment never signed anything, this is the wrong path: it belongs to
`root-never-held` (ADR 0029), which proves non-use from absence of signatures and
is strictly stronger. If it can still recover the key, it is a `RECOVERY`
(ADR 0028). Declaring `kind: root-establishment-attested` does not reach either of
those, and the verifier refuses it if it tries
(`ADR 0033 §5`, `§6`).

The residual risk this procedure cannot close, and states rather than hides: a key
stolen after the last signature is indistinguishable from a key lost after the
last signature by every check in ADR 0033. The reviewer is accepting
"believed-unused-since-last-signature", not "proven unused".

## The three fields the PR description must carry

ADR 0033 deliberately keeps these fields out of the record's JSON (`reason` is
free text a machine cannot check) and puts them in the pull request, where a human
review reads them. The adoption PR description carries exactly these three, each
answered in prose:

1. **Why the key is unusable.** What happened to the private half, and what was
   checked to conclude it is gone. Name the host scan, the backup search, or the
   equivalent — a sentence that can be checked against the deployment's own logs.
   Do not restate the history; state why the key cannot sign today.
2. **Why no other use exists.** The record must name the one (or more) signature
   the key made — its `known_use`. This field explains why that is the *only* one:
   every other artifact under `root/` that would carry a signature was checked
   and does not verify under the outgoing key (R6), and nothing the deployment
   did after that signature could have needed the key. If you cannot name the set,
   the record is the `never-held` claim under a new name and does not belong here.
3. **Who else knows.** The people and systems with `admin` on this repository and
   on the deployment, and anyone who has ever held a copy of the private half's
   backup. This is the field the residual risk rests on: the code cannot tell a
   true reason from a false one, so the reviewer needs to know who could have
   written a false one.

Reviewers are the same set that reviews a root change in this repository.

## The procedure, in order

### 1. The deployment opens a pull request to *this* repository

The PR adds two files:

* `establishments/<slug>.json` — the record, schema
  `change-harness/root-establishment/v0.1` (ADR 0033 §2);
* `establishments/<slug>.evidence.md` — the bundle, the ledger excerpt, and the
  output of `scripts/check_establishment_record.py`.

The evidence file is what makes the record checkable without the reviewer owning
the deployment's checkout. Run the checker against the deployment and paste its
output; do not summarise it.

```text
python scripts/check_establishment_record.py \
    --record establishments/<slug>.json \
    --deployment-checkout <the deployment's checkout at base> \
    --known-use-policy <the policy file at claim.outgoing.known_use[0].policy_sha> \
    --ledger <the deployment's ledger/events.jsonl> \
    --json
```

`RESULT: pass` here means every check the reviewer can run without a token passed.
It does not mean the record is true — R7 (the actor) is review, not code.

One limit applies and it is not a footnote: **a run that omits an input is not
evidence for that input.** Measured on the merged script, a run with no
`--deployment-checkout`, no `--known-use-policy` and no `--ledger` compares
nothing and still prints `RESULT: pass` with exit `0`. The note naming a skipped
check is not a verdict; where R2, R3 or R5 were not supplied, the reviewer holds
them, not the script.

Where R2 *is* supplied, the baseline it compares against is the digest the
deployment's own bundle attests (`messageSignature.messageDigest`), not the bytes
of the policy file on disk — so a policy edited after the seal does not make a
truthful record fail. That also means the comparison proves the record names the
**seal**, not that the policy on disk still matches it: if those two have drifted,
this script will not tell you.

### 2. The PR description uses this document

The three fields above, answered. A PR that names the files but not the reasons is
not reviewable and is refused at review, not by a script.

### 3. The PR merges as a C0 change to *this* repository, under *this* repository's root approval

The record is merged here, not in the deployment's tree. The attester named in the
record (`attested_by.operator`) is the login the PR merged under, taken from the
token — never copied from the record (R7). A record the PR writes cannot name its
own attester.

### 4. The same merge adds the record's digest to `AUDITED_ESTABLISHMENT_REFS`

One PR, one commit: the literal in
`src/change_harness/root/establishment_records.py` changes in the same merge whose file
it names, so `main` and the literal cannot disagree (R4). The parity test
`tests/unit/admission/test_establishment_record_parity.py` requires that this literal equals the
one `check_lightweight_trust` imports. A record that merges without its digest
here is present in the tree but not audited, and R4 refuses it.

### 5. The deployment advances `reuse.ref`, then opens its own `root/` PR

The deployment advances `reuse.ref` to a commit containing the literal (ADR 0030's
floor), then opens a PR with the five recovery files and
`kind: root-establishment-attested`. Its `root/recovery.json` carries only the
fingerprints and the `known_use` reference — no reason, no date.

> **Amended by [ADR 0034](../../adr/0034-the-pin-that-reaches-the-establishment-path.md)
> (2026-12-07).** A deployment whose *executing* commit does not carry the
> establishment code cannot advance `reuse.ref` as a pull request: the `uses:` line
> it would edit is itself C0, and the root key that would sign it is the one that
> is gone. In that case the owner applies a reviewed pin-line record
> (`establishments/<slug>.pin.json`) as ADR 0034 describes, then reopens the
> `root/` PR from the moved commit. The record names the exact `from -> to`, and
> `ch pin apply` refuses anything else.

## What the reviewer checks, and in what order

The verifier's order is the ADR's order and it is meant to be followed by hand too:

| Rung | What it answers | Where it lives |
|---|---|---|
| R1 | one installation commit; head installs a different key; the incoming policy is sealed by the incoming key; only establishment paths touched | tree, both sides |
| R2 | the record's fingerprints are the trees' anchors; `known_use` matches the base's sealed bundle | tree, both sides |
| R3 | the record parses, its fingerprints equal the anchors, its slug/repository equal the deployment | record, external |
| R4 | the record is in the executing tree and its SHA-256 is in `AUDITED_ESTABLISHMENT_REFS` | record, external |
| R5 | no later C0 merge happened between adoption and base (the ledger as falsifier) | ledger, external |
| R6 | the only signature under `root/` under the outgoing key is the one `known_use` names | tree |
| R7 | the actor is the repository owner, from the gate's token | authority |

A wrong record is refused for a reason that is true — a wrong fingerprint, a second
installation, a later C0 merge, a signature the record did not name. The procedure
succeeds only when none of those is true *and* the reviewer accepted the residual
risk in step 2.

## References

* [ADR 0033: Establishment only from an external establishment record](../../adr/0033-establishment-only-from-an-external-establishment-record.md)
* [ADR 0034: The pin that reaches the establishment path](../../adr/0034-the-pin-that-reaches-the-establishment-path.md)
* [ADR 0028: Root recovery](../../adr/0028-root-recovery.md), [ADR 0029: Genesis](../../adr/0029-genesis-for-a-deployment-that-never-had-a-root.md)
* `scripts/check_establishment_record.py` — the adoption-side checker (R1–R6)
* `src/change_harness/root/establishment_records.py` — `AUDITED_ESTABLISHMENT_REFS`, the record schema
