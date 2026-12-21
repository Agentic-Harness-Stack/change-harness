# ADR 0033: An establishment is admitted only from a record outside the pull request

Status: Deferred/Experimental by ADR 0040 (2026-12-09); shipped #640 is not an accepted v0.1 authority claim; conflicts with ADR 0035.
Date: 2026-12-07
Amends: ADR 0031 (`docs/adr/0031-recovery-when-the-ledger-predates-root-key-id.md`), the three candidates in its Decision; ADR 0028 (`docs/adr/0028-root-recovery.md`), the `recovery.json` schema; ADR 0029 (`docs/adr/0029-genesis-for-a-deployment-that-never-had-a-root.md`), Q5 only. Supersedes nothing.
Baseline: `e6bedf0e94f782a242d34e1621fb010cd3d2e2dd` (`change-harness` origin/main, synced 2026-12-07 16:5x +0800; `git rev-list --count main..origin/main` = 0). Line numbers refer to that tree.

## Context

LegacyPilot declared a root on 2026-11-26, the key half of it existed and signed, and the private half is gone. Its ledger holds 36 events and none of them carries `root_key_id`, so the ledger says `unknowable`. ADR 0031 named this state and costed three ways out. All three, as written there, put the evidence inside the pull request being admitted, and ADR 0031's own non-negotiable constraint forbids exactly that:

> whatever admits LegacyPilot must be a record *outside* the pull request being admitted. An attestation written by the change it authorises is not evidence; it is the change talking about itself.

Measured against this baseline (see *What was measured* at the end):

| ADR 0031 candidate | Measured state at `e6bedf0` |
|---|---|
| 1. Permit-lineage evidence | Dead. Neither the ledger events (`spec/admission/schemas/ledger-event.schema.json`, `additionalProperties: false`) nor the permit carries `root_key_id`, `root_approval` or `root_fingerprint`. There is no second record to consult. |
| 2. Declared dated epoch boundary | Implementable; the claimant picks the date. Unguarded it becomes "any deployment whose ledger is old is `not-involved`", which is every deployment (ADR 0031 Consequences). |
| 3. Owner-attested establishment | Implementable; it reduces to "the owner said so" unless the attestation is a fact the deployment cannot write. |

The third is the only one with a workable form, but not in the shape ADR 0031 sketches. The rest of this ADR is that form, and the boundary around it.

### What already exists, and what it cannot do

`ROOT_NEVER_HELD` (`root_establishment.py:185-193`, implemented from ADR 0029) compares the base tree's pinned identity against anchored *history*: one introduction commit (G1), added whole into a rootless parent (G2), nothing under it ever verifies under the pinned key (G3, `verify.py:_walk_never_held`). That walk is a record outside the pull request in the only sense git can give: the base checkout, whose past the head cannot rewrite invisibly.

It refuses LegacyPilot, correctly. The bundle at LegacyPilot's HEAD carries `publicKey.hint = 11c9af83...` and verifies over `lightweight-policy.json` as of `daabecbc`. G3 finds a signature under the pinned key and concludes "that key existed". It did. The deployment is not "never held"; it is "held, signed once, lost".

No existing path admits that state:

```
GENESIS                 base pins nothing                 refuses: base pins 11:c9:af:83...
RECOVERY                needs root/recovery.sig by the
                        outgoing key                      impossible: no key
RETIREMENT_WITHOUT_KEY  needs evidence_proves_unused      refuses: ledger is unknowable
ROOT_NEVER_HELD         needs G3: nothing verifies        refuses: the bundle verifies
```

Every refusal is true. The design is not broken; it is incomplete. What is missing is a statement that the pinned key was used and is gone, and nothing in the tree can make that statement — the only party who knows is the one who lost the key.

### Why the declaration cannot live in the pull request

`root/recovery.json` is in the head tree. ADR 0029 records what that costs (`Q4`, *the one defense that is real*): history shape is the only guard, and an owner who can write history can satisfy it. A `kind: lost-key-and-discarded` written there would be the submitters claim about the submitters key — an assertion, not evidence, and anyone with `admin` could write the same file. Adding a `bool` to it would widen nothing real.

## Decision

Introduce a third root-establishment credential, **`ESTABLISHMENT_RECORD`**, and admit exactly one new classification from it: `ROOT_ESTABLISHMENT_ATTESTED`. The credential is a record in a *different repository* — this one — that names the deployment, its repository, its outgoing key and its incoming key, and is published through review like every other C0 change here. The pull request under review carries only the files a recovery always carries, plus a pointer that must match the record on both sides.

Everything else in this ADR follows from one sentence: **the pull request must not be able to make the record true.**

### 1. Where the record lives, and why not `main`

The record is a file in the **executing mechanism's commit**, not in this repository's `main`:

```text
establishments/<owner>__<repo>.json      one file per deployment, slug from the repository
```

It is *published* on `main` here, because that is where this repository's reviews happen and where `git log establishments/` can be read. It is *read* from the mechanism checkout, `$GITHUB_ACTION_PATH`, the same copy `AUDITED_REUSE_REFS` and `policies/universal.policy.json` are read from (`check_lightweight_trust.py:44-56`).

The distinction is not cosmetic. A base-tree reader is the wrong side of the deadlock:

- the chain a consumer pins is `AUDITED_REUSE_REFS` → an audited harness commit (`check_lightweight_trust.py:438-442`); LegacyPilot is pinned behind any establishment path, and ADR 0030's floor lets it *advance* only within that audited set;
- the verifier that reads the record is the executing one, not the base one — cosign and the root-approval check already take the base key through `--root-dir`, and the record is the counterpart that cannot come from there;
- a record read from `base` would require the consumer to pass `reuse-sha` first, i.e. to already execute code that knows the record exists — the same loop ADR 0030 measured and broke with a compiled literal, one hop later.

Reading from the executing commit also puts the record under the *floor*: a consumer that pins an old audited ref does not thereby revert the record set, and a consumer cannot choose its own record by choosing a ref — both are decided by the commit that runs.

So the record must satisfy two conditions at once, and neither is sufficient alone:

| condition | why |
|---|---|
| present in the executing commit (`$GITHUB_ACTION_PATH`) | it is a literal the running code carries, like `AUDITED_REUSE_REFS` |
| present on this repository's `main` (`AUDITED_ESTABLISHMENT_REFS`) | it was reviewed and merged here, and a refactored gate cannot carry a record it never reviewed |

The second is a frozenset in `check_lightweight_trust.py`, exactly the mechanism ADR 0030 built for `reuse.ref`: a compiled-in literal whose members are verified by a test that recomputes them from `git ls-tree` of `main`. It is redundant for the harness's own verdict and load-bearing for every consumer, whose executing commit is one of ours but whose *review* is not in its own history.

### 2. What the record says

```json
{
  "schema": "change-harness/root-establishment/v0.1",
  "deployment": "zeren",
  "repository": "LegacyPilot",
  "claim": {
    "outgoing": {
      "fingerprint": "11:c9:af:83:....:ac:8d",
      "key_id": "zeren-root-2026-11",
      "known_use": [
        {
          "kind": "policy-seal",
          "artifact": "root/lightweight-policy.bundle",
          "policy_sha": "daabecbc",
          "verified_at_adoption": "2026-12-07T03:20:00Z"
        }
      ]
    },
    "incoming": {
      "fingerprint": "a9:9e:86:3d:....:eb:2f",
      "key_id": "zeren-root-2026-12"
    },
    "state": "believed-unused-since-last-signature",
    "reason": "the private half was never backed up; the host scan found none"
  },
  "ledger": {
    "facts_digest": "sha256:...",
    "root_key_id_field": "absent-at-adoption",
    "sequences": 36
  },
  "attested_by": {
    "operator": "<the GitHub login the adoption PR was merged under>",
    "token": "repository-owner",
    "date": "2026-12-07T03:20:00Z"
  }
}
```

`known_use` is not decoration and not a loophole. The record must *state* that the key was used, and name what it signed, or it is the `never-held` claim under a new name — and ADR 0029 already owns that claim with a stronger test (G3). A deployment that cannot name a single use has no business here; it belongs in `ROOT_NEVER_HELD`.

`ledger.facts_digest` is the digest of the ledger's *shape* at adoption time, as `check_ledger_text` (`ledger.py:213`) plus `parse_events` (`:169`) compute it, restricted to the facts that matter for a later comparison: the ordered `(seq, base_sha, result_tree_sha, merge_commit_sha)` triples, and for each, whether `root_key_id` was present. It is not the whole ledger and it is not signed. It is a fingerprint of what was true when the claim was made, so a later "nothing happened since" can be *falsified* by any event the deployment appends; that is its whole job (see §4).

`state` is deliberately its own value with its own meaning. It is **not** `unused` (that is `RETIREMENT_WITHOUT_KEY`, proven) and **not** `never-held` (that is G3, proven); it is `believed-unused-since-last-signature`, a name that states what it does not prove. This is the 区分铁律 applied to root states: one string per fact, and the fact is "human asserted, history corroborates nothing to the contrary".

`attested_by` is copied from the *adoption pull request in this repository* — the login it merged under, from the token, never from the record. A record the pull request writes cannot name its own attester.

### 3. The rule the verifier applies

At `verify._establishment_verdict`, before `classify_for_actor`, when the head tree declares `kind: root-establishment-attested` in `root/recovery.json`:

```text
admit ROOT_ESTABLISHMENT_ATTESTED only if ALL of:

R1  the tree conditions of rung 2 hold - the base pins a root, exactly one
    installation commit separates base and head, the head installs a
    DIFFERENT key, trustees.yaml / trustees.public.pem / the policy's
    root_fingerprint all agree at head, the incoming policy is sealed and
    verified by the INCOMING key (require_seal=True, verify_seal=True),
    and the change touches only establishment paths          [tree, both sides]

R2  the declaration names the base anchor as `outgoing.fingerprint`, names
    the head anchor as `incoming.fingerprint`, and its `known_use` entry
    matches the base tree's sealed bundle: same artifact path, incoming
    policy bytes' digest equals `policy_sha`'s commit's policy file
    digest                                                         [tree, both sides]

R3  the record exists, parses under the schema above, its
    `outgoing.fingerprint` equals the BASE anchor's, its
    `incoming.fingerprint` equals the HEAD anchor's, its
    `repository`/`deployment` equal the deployment's own resolved name,
    and the record's slug equals that name                    [record, external]

R4  the record is present in the executing commit's tree AND its SHA-256
    appears in AUDITED_ESTABLISHMENT_REFS                    [record, external]

R5  as of the base tree's ledger, the record's `ledger.facts_digest`
    is still true for every event it enumerated, and every event the
    ledger carries beyond those has a DIFFERENT `result_tree_sha` from
    base, i.e. no C0-carrying merge happened between adoption and base
    without a `root_key_id`. An appended C0 merge whose root_key_id is
    absent refuses. An appended merge whose root_key_id names the
    outgoing key refuses as `authorized`                 [ledger, external]

R6  the base tree's `root/recovery.sig` is absent and no other
    signature under `root/` verifies under the outgoing key EXCEPT the ones
    named in `known_use` (which is how the base state was identified)  [tree]

R7  the actor is the repository owner, established from the gate's token,
    the same mechanism genesis uses                         [authority]
```

R1 is the primary guard. It is checkable without any record and without any human: "one installation commit between base and head" means *the pinned key never installed a root, never recovered, never rotated* — a key that had done any of those would have left more than one installation. That is strictly stronger than "the key exists" and strictly weaker than "the key never signed"; it is the most that history can say about a key that is gone. R6 then makes the one signature we *can* find the only one: the adoption-time bundle, and anything else under `root/` that verifies refuses.

The engine-side rejection order matters. Zero installation commits means the base changed without a root cycle — `tampering`, same as today. Two or more means a rotation or recovery happened between base and head and the record does not cover it — `not-declared`, and the change must be re-recorded. Exactly one, then the record checks proceed.

### 4. The ledger returns, in the only role it can honestly play

`RETIREMENT_WITHOUT_KEY` uses the ledger as a *proof* and is thereby closed to LegacyPilot. This path uses it as a **falsifier**, and can be:

- `facts_digest` fixes the moment the claim was made, and the claim covers *everything up to that moment* — it is the operator's statement of what had happened, plus the observation that the key was already unusable in practice (it is lost);
- after that moment, the ledger is append-only and chained; every later merge is an event with a `result_tree_sha`. Any later merge that carried C0 would have had to carry a `root_key_id`; if one does, R5 refuses. If one does not, then either C0 was never involved, or the gate ran with a bug that this ADR will not launder into an admission;
- therefore "nothing since adoption", the part the ledger can settle, is exactly enough to extend "lost at the time of the claim" into "lost now". The claim itself is the attestation; the ledger's job is to prove no later fact contradicts it, which is a fact about a forward-only chain and which a deployment cannot forge without rewriting hashes everyone sees.

This is the one place where ADR 0031 candidate 2's structure reaches the design — a *dated boundary* — but the date is not chosen by the claimant in the pull request: `facts_digest` is fixed at the adoption merge in this repository, so the boundary is a fact about the reviewing record, not a string in the head. Date selection is replaced by date *recording*. That is what makes candidate 2 admissible.

The change is forward-looking and the ADR states it: **LegacyPilot's adoption record is dated 2026-12-07, after its 36 unknowable events.** Between 2026-11-26 and adoption, the ledger cannot say whether `11:c9:af:83...` authorized anything, and that period is recorded as `unprovable`, not clean, exactly as ADR 0028:196-204 requires. The record's claim applies to the deployment's *present* state — that the key is lost — and not to its past. Its past is captured by R1 and R6 (one installation, one signature) and by nothing else. The ADR says so rather than showing a clean-looking `not-involved`.

### 5. What this does, in one sentence per path

- `ROOT_NEVER_HELD` keeps its meaning and its test. A deployment that never signed anything still uses G1-G4, which are stronger: they prove non-use from absence of signatures, and this path cannot be used to *weaken* them because its `known_use` requirement refuses a deployment with no known use.
- `RETIREMENT_WITHOUT_KEY` keeps its meaning and its test, and gains one refusal: a deployment with an `ROOT_ESTABLISHMENT_ATTESTED` record in its `base` **may still** use it if its ledger proves `not-involved`. This ADR does not spend the ledger's answer the way ADR 0029's surrender does, because this path *relies* on the ledger being able to speak for later merges. The two are complementary: one is "nothing ever verified", one is "it verified once and no longer exists".
- `RECOVERY` and `GENESIS` are untouched. Both have a credential this path lacks; neither may be reached by declaring `root-establishment-attested`.

### 6. What this path does not claim

It does not claim the outgoing key never authorized anything. It claims the deployment no longer holds the outgoing key, and no merge between the base and the adoption carried C0 approval under it. A key stolen after the last signature is out of scope, and is indistinguishable from a key lost after the last signature by every check in this ADR — as ADR 0029 says for a different state (`Q4`). The difference between "lost" and "stolen" is not decidable by anything in this repository, and the ADR refuses to pretend the `reason` string decides it.

## 防滥用分析 (abuse analysis, by path)

### A1. Deployment X writes its own record.

**Blocked by R4.** The record must be in the executing commit AND its digest in `AUDITED_ESTABLISHMENT_REFS`, a literal in `check_lightweight_trust.py` on `main` of *this* repository. X's pull request cannot add a member to that set; **this repository's** pull request can, and that is a C0 change to this repository needing a root approval from *this* repository's root — a different secret from X's. The two secrets never meet. A deployment adding its own entry requires compromising change-harness's root, at which point their own C0 boundary stopped being the boundary.

**Also blocked by R3's slug.** Even if X somehow executes code it wrote, the record must name `repository` = X's own resolved name, and the digest in `AUDITED_ESTABLISHMENT_REFS` names the same file. Any substitution drifts the digest.

### A2. Deployment X adopts a record for a *different* key than the one it pins.

**Blocked by R3.** Both `outgoing.fingerprint` and `incoming.fingerprint` are compared to anchors *derived from the two trees* by `anchor_of`, which reads the signed policy — not to anything the record or the pull request says about itself. A record for another deployment's key matches `outgoing` nowhere. A record naming a key that is not the base's refuses on `outgoing`; a record naming an incoming key that is not the head's refuses on `incoming`. The pull request cannot choose "which old key counts", the same property ADR 0028 already enforces for `outgoing_key` (`_outgoing_key_error`).

### A3. Deployment X approves its own C0 merge *after* adoption, then recovers later.

**Blocked by R5.** Any post-adoption merge carrying C0 must carry a `root_key_id`; if it names X's outgoing key, `authorized`, refuse. If it is absent, it is `unknowable` again and refuse: the "no later fact contradicts" clause is exactly what forbids appending an unrecorded C0 merge. In practice, a deployment that still has a working key after adoption loses nothing — `RECOVERY` is available to it — so there is no incentive to reach for this path and no way to launder an approval through it.

### A4. Deployment X records the outgoing key as "used only for a policy seal", then uses it to sign a C0 approval, then claims loss.

**Blocked by R5 and R6, jointly.** R6 refuses any signature under `root/` other than the ones the record names — the C0 approval is a sidecar artifact, not under `root/`, so R6 is silent on it, and R5 is the answer: a C0 approval is consumed by a merge event, and the merge would appear after adoption with a `root_key_id`. If it appears before the adoption merge, it is inside `facts_digest`'s enumeration, and the record's `known_use` must say so (the adoption PR reviewer checks it against the ledger — see A9); refusing to say so means the record's digest does not match and R5 refuses. The only hole left is an approval that was signed but **never consumed**. That hole is not closed by anything and is stated in §6: a stolen-after-last-signature key is indistinguishable from a lost-after-last-signature one. The C0 change it would have been meant to approve still needs its own approval, which a lost key cannot sign.

### A5. Deployment X uses this path as a general bypass for its C0 gate.

**Blocked by R1's installation-commit bound.** The path installs a *different* root and consumes itself: after it lands, the base pins the new key, and any *next* establishment needs a *new* installation commit and a *new* record for the *new* outgoing key — which R6 requires to have no other signature, which R5 requires to have no later C0 merge, and which the adoption review requires to have a reason. A deployment that uses it twice has been reviewed here twice, with two root owners. The path does not become a standing grant, and the comparison that matters: `reuse.ref` (ADR 0030) lets a consumer advance code; this lets a deployment *replace a root* exactly once per review, with an external record naming both keys.

### A6. A *different* deployment than the one the record names uses it.

**Blocked by R3's `repository`/`deployment` and by slug-as-path.** The record's slug is `<owner>__<repo>`; a deployment resolving its own name (from `change-harness.yaml` / the workflow's own repository field, the same source `AUDITED_REUSE_REPOSITORY`-style identity comes from) that differs refuses. There is no shared secret to steal, because there is no secret: the record is public by design.

### A7. Deployment X ships a *fork* of change-harness carrying its own `AUDITED_ESTABLISHMENT_REFS`.

**Blocked by the consumer's pin.** A consumer's `reuse.ref` must name a member of `AUDITED_REUSE_REFS` (ADR 0030), which is a literal in the *audited* commit. A forked gate is not in that set, so a consumer pinning to it fails `reuse-sha` before the establishment logic runs. The fork can admit itself only if it *is* the consumer and also executes its own gate with no pin — which is "delete the gate", the same ticket ADR 0028's `What it does not do` section already declines to defend ("there the host's ruleset is the authority and this ADR is silent").

### A8. Deployment X puts the record in its own repository, then edits it.

**Blocked by R4 by construction.** The record is not read from the deployment's tree. A record in X's tree is a file in X's PR and is only ever the *pointer* (R2 names the fingerprint); the admission record is the one in the executing commit, whose digest is the reviewed one.

### A9. The adoption review approves a record whose `known_use` is false.

**Not blocked by code, and it is the review's job.** The adoption PR in this repository carries the record plus a short evidence file under `establishments/<slug>.evidence.md` with the bundle and the ledger excerpt it was measured from. The reviewer's checklist (Requirements §6) requires the `policy_sha` to be a commit in the deployment's history and the bundle to verify under the pinned key; both are mechanical and are checked by a script in the adoption PR (`scripts/check_establishment_record.py`). A false `known_use` that names a *real* signed artifact is not the attack (the path admits use anyway); a false `known_use` that omits one is caught by R5 at the *next* base, not at adoption, and the record is then unusable — which is a safe failure, not a silent one.

### A10. A deployment adopts, then the ledger is rewritten.

**Blocked by R5's digest and by `check_ledger_text` (`ledger.py:213`).** The chain check refuses a ledger whose prev links do not verify; the digest confirms the enumerated prefix has not changed. A rewritten ledger that passes both is a rewritten ledger that reproduces every hash — at which point it is not distinguishable from the real one by anything in this repository, and the ADR states this rather than implying otherwise.

### A11. A deployment with no `root/` (a fresh consumer) tries it.

**Blocked by R1.** The base must pin a root; G1's installation-commit test has nothing to find otherwise, and `anchor_of(base) is None` refuses before any record is read. This is the same line that separates this path from `GENESIS`.

## 与 ADR 0014 / 0030 的关系

`ADR 0014` says `reuse.ref` is the floor for *which harness code runs*, and the consumer owns its *risk classification*; `ADR 0030` says `reuse.ref` must be a member of `AUDITED_REUSE_REFS` and an ancestor of the executing commit. This ADR adds a second, narrower set: `AUDITED_ESTABLISHMENT_REFS`, with the same shape and the same enforcement style. It does not weaken either:

- **It cannot widen what code runs.** A record is *data* read by the executing verifier. No path here changes classification, no path here touches `policy.py`, and the establishment branch still runs only for a C0 change that touches only establishment paths — a set (`ESTABLISHMENT_PATHS`, `:83-96`) that does not gain an entry here.
- **It cannot lower `reuse.ref`'s floor.** The record is read from `$GITHUB_ACTION_PATH` (the executing commit), which is always at-or-above `reuse.ref` by ADR 0030's ancestry rule; a record at an old audited ref therefore cannot be "un-shown" by pinning *behind* it. The two checks compose, they do not compete.
- **It cannot be self-classified.** ADR 0014's fear was a consumer that writes the file whose digest the approval binds; ADR 0030's was a consumer that ships a `default.policy.json` and shadows the floor. Here the consumer writes nothing the decision reads except the *declaration of which record it is relying on*, and that declaration is only a pointer, matched against both trees and both sets. A wrong pointer refuses; a right one was reviewed here.

The one thing worth stating plainly: `AUDITED_ESTABLISHMENT_REFS` is a new artifact on which consumer admission depends, and it is a compiled literal that grows through C0 changes to this repository. That is the same blast radius as `AUDITED_REUSE_REFS` already has, and it is *smaller* in effect: a bad `reuse.ref` entry changes which code runs for every PR of a consumer; a bad establishment entry changes exactly which key one consumer's installation is bound to, and still needs both heads to name it.

## 实现清单 (for the implementing PR)

All work is in this repository. Nothing here changes a consumer's tree, and nothing changes an existing admission.

| # | File | Change | Risk |
|---|---|---|---|
| 1 | `src/change_harness/root_establishment.py` | `ROOT_ESTABLISHMENT_ATTESTED = "root-establishment-attested"`; add it to `_declaration_error`'s allowed kinds (`:1700`); add a branch in `classify` before the `compromised` branch that calls a new `_attested_verdict`; the verdict is **never** named by `classify` alone (it returns `NOT_DECLARED` until the record side passes, because `classify` cannot read the record) | C0 |
| 2 | `src/change_harness/root_establishment.py` | `_installations_between(base, head)`: `git rev-list --count base..head -- root/trustees.yaml` (or the anchor file; pick the anchor the base carries) must be exactly `1`; refuse `0` as `tampering` ("the base changed without a root cycle") and `>1` as `not-declared` ("a rotation or recovery happened between base and head; record it") | C0 |
| 3 | `src/change_harness/root_establishment.py` | `_known_use_error(base, declaration)`: `known_use[0].artifact` is `root/lightweight-policy.bundle` or `root/trust-policy.bundle`; `policy_sha` is a commit in `git log base`; the bundle's `messageDigest` matches that commit's policy bytes. Fail closed if any step cannot be read. | C0 |
| 4 | `src/change_harness/root_establishment.py` | `_stray_recovery_signature` (`:1008`) and `_declares_retirement` (`:1056`): add `root-establishment-attested` to the kinds for which `root/recovery.sig` is refused (a staged signature under the outgoing key is not compatible with "the outgoing key is lost"). | C0 |
| 5 | `src/change_harness/verify.py` | `_establishment_verdict`: route `kind: root-establishment-attested` to a new `_attested_admission(base, head, owner, authority, record_dir=Path(os.environ["GITHUB_ACTION_PATH"]))`, which runs R1-R7 in that order and builds the admitting verdict from what it observed. No admission is constructible by `root_establishment` alone | C0 |
| 6 | `src/change_harness/verify.py` | `_attested_admission`: `record_path` from the *executing* tree; parse; R3 compares both fingerprints to `anchor_of(base)` and `anchor_of(head)`; R4's second half uses `check_lightweight_trust.AUDITED_ESTABLISHMENT_REFS` (importing `scripts/` is not possible from `src/` — mirror the set as `root_establishment.AUDITED_ESTABLISHMENT_REFS` and pin parity with a test that compares the two, or move the literal into `src/change_harness/establishment_records.py` and have `check_lightweight_trust` import it through a checked-in path). Pick the second: one literal, one source. | C0 |
| 7 | `src/change_harness/verify.py` | `_ledger_after_adoption(base_ledger, facts_digest, record)`: R5, using `ledger.check_ledger_text` / `parse_events` / `root_authorization` from `ledger.py:169-368`. `authorized` → refuse; `unknowable` for a *post-adoption* event → refuse; readable and empty → pass. Absence of a ledger on a deployment that has one (record exists, ledger missing) is `absent` → refuse. | C0 |
| 8 | `scripts/check_lightweight_trust.py` | `AUDITED_ESTABLISHMENT_REFS = frozenset({...})` as a literal, with a comment naming why it is compiled (the same note `AUDITED_REUSE_REFS` carries). Re-export the same names `AUDITED_REUSE_REFS` does, at the same place (`:44-56`). | C0 |
| 9 | `scripts/check_establishment_record.py` (new) | The adoption-side checker: given a record and a deployment checkout, run R1-R6 and print the outcome; used by the adoption PR so the reviewer does not check fingerprints by hand. Ship with a `--json` mode like the other `scripts/`. | C0 |
| 10 | `docs/design/history/root-establishment.md` | A fourth state in the table; the record is a fourth credential. State that the table's "credentials" column is now four values, not three. | docs |
| 11 | `docs/design/history/root-lifecycle.md` | `believed-unused-since-last-signature` is an *externally attested* state: it terminates in `established`, and any later transition requires a new record. | docs |
| 12 | `tests/test_root_establishment_attested.py` (new) | The eleven refusal paths A1-A11, plus the seven-way adoption | R1 |
| 13 | `tests/test_check_lightweight_trust.py` | The existing recompute test, extended to `AUDITED_ESTABLISHMENT_REFS`: every member's file exists at its digest and parses under the schema. | R1 |
| 14 | `tests/test_establishment_record_parity.py` (new) | `src/change_harness/establishment_records.AUDITED_ESTABLISHMENT_REFS == check_lightweight_trust.AUDITED_ESTABLISHMENT_REFS`. | R1 |
| 15 | `tests/test_verify.py` | One end-to-end: a repo shaped like LegacyPilot, one installation, a real bundle, a ledger, a record in a fake `$GITHUB_ACTION_PATH`, admitted; then flip one byte in each of R3's fingerprint fields and one field in R5 and require the *specific* refusal string. | R1 |
| 16 | `.github/workflows/change-harness-*.yml` | Export `$GITHUB_ACTION_PATH` into the verifier step (it is already set by the runner for JS actions; confirm for composite/shell steps) or pass it explicitly as `--mechanism-dir`. Do not infer it from `reuse.ref`. | C0 |

Tests that must **stay green** and are the regression net: `test_root_never_held` (G3 still refuses the LegacyPilot-shaped tree), `test_ledger_record`, `test_pin_uses_outgoing_key` (the outgoing key still comes from the base and both trees still have to agree), `test_policy_overlay_demotion`, `test_check_lightweight_trust`.

### The adoption procedure (not code, and part of the deliverable)

1. The deployment opens a pull request to **this repository** adding `establishments/<slug>.json` and `establishments/<slug>.evidence.md`. The evidence file carries the bundle, the ledger excerpt, and the output of `scripts/check_establishment_record.py`.
2. The PR description uses the template in `docs/operations/root/root-adoption.md` (new, three fields: why the key is unusable, why no other use exists, who else knows). Reviewers are the same set that reviews a root change here.
3. The PR merges as a C0 change to *this* repository, under *this* repository's root approval. The attester named in the record is the merging login.
4. A commit to `main` adds the record's digest to `AUDITED_ESTABLISHMENT_REFS` — the same PR, one commit: the literal changes in the same merge whose file it names, so `main` and the literal cannot disagree.
5. The deployment advances `reuse.ref` to a commit containing the literal (ADR 0030's floor), then opens its own PR with the five recovery files and `kind: root-establishment-attested`. Its `root/recovery.json` carries only the fingerprints and `known_use` reference; it does not carry a reason or a date.

   > **Amended by ADR 0034 (2026-12-07).** A deployment whose *executing*
   > commit does not carry the establishment code cannot advance `reuse.ref`
   > as a pull request at all: the `uses:` line it would edit is itself C0,
   > and the root key that would sign it is the one that is gone. In that case
   > the deployment's owner applies a reviewed pin-line record
   > (`establishments/<slug>.pin.json`) as described in
   > [ADR 0034](0034-the-pin-that-reaches-the-establishment-path.md), then
   > reopens the `root/` PR from the moved commit. The record names the exact
   > `from -> to`; `ch pin apply` refuses anything else.

## 从 Proposed → Accepted 的条件

Accepted requires all of these; none is sufficient alone.

1. **The eleven refusal paths are tests, and each test fails when its guard is removed.** A refusal whose test still passes when the guard is deleted is not a guard.
2. **One end-to-end on a LegacyPilot-shaped repository**, run on this box, reproducing the state as measured on 2026-12-07 (36 unknowable events, one installation commit, one verifying bundle), admitted by R1-R7; and the same tree refused with each of A1-A11 substituted, naming the paragraph that refuses it.
3. **The `AUDITED_REUSE_REFS` parity test passes**, including the recompute from `main`.
4. **ADR 0029 and ADR 0028's schema reference this ADR** in their `References`, and ADR 0028's `recovery.json` schema note says `kind: root-establishment-attested` adds no field to the document it defines.
5. **A second reader**, not the implementer, runs the adoption procedure against a scratch deployment and finds the record unusable *only* through the recorded refusal paths — i.e. every wrong record is refused for a reason that is true, and no wrong record is admitted.
6. **The ADR is Accepted by 老蒋 or 小鑫**, in writing, with the specific statement that A9 (review responsibility for `known_use`) and §6 (lost-after-last-signature indistinguishable from stolen-after-last-signature) are accepted residual risk.

Until all six hold, this ADR stays Proposed and LegacyPilot stays blocked. That is the same outcome ADR 0031 chose, and it is correct: a rule that admits on a record nobody reviewed would admit every deployment with a `admin` account and an old ledger.

## Consequences

- LegacyPilot gains a path that does not require the missing key, does not touch its 36 unknowable events, and does not weaken any existing refusal.
- change-harness gains a reviewed, permanent record of every root it has ever helped a deployment install. `git log establishments/` is a root history across deployments, and that history is a fact no deployment can rewrite.
- The path is the **third** credential in the establishment module, and the table in `docs/design/history/root-establishment.md` needs its fourth column now, not later.
- Residual risk stays where it was: an owner with `admin` on this repository and the deployment can record either a false reason or a true reason; the code cannot tell them apart, and neither can this ADR. What it can do — and does — is refuse every record that is *false about a fact the two trees or the ledger can see*: the wrong fingerprints, a second installation, a later C0 merge, a signature the record did not name.
- It does not make a lost key recoverable. The key is lost. This ADR is about the deployment continuing to function, exactly as ADR 0028 says of its own path.

## Alternatives rejected, in one line each

- **Write the declaration in the pull request (ADR 0031 candidate 3 as sketched).** The change would be talking about itself, which ADR 0031 itself forbids; a `bool` in `root/recovery.json` is writable by anyone who can write the file.
- **Read the record from the consumer's base tree.** Requires the record to exist in a commit the consumer has already passed `reuse-sha` for, which requires the record to exist before the deadlock is broken — the loop is the same loop with an extra hop.
- **Read the record only from `main` of this repository.** Forces every verifier to reach GitHub for a file that is already in its own action checkout, and makes the outcome depend on network and on which ref GitHub envies served. The executing copy is the one that must be honest; `main` is the review, and both are required.
- **Trust the record's own `attested_by` for the actor check.** The actor must come from the gate's token (R7); a record naming an actor is a claim about the past, not authority now.
- **Let the record state `unused` instead of `known_use`.** That is `RETIREMENT_WITHOUT_KEY` under another name, and the ledger would be the thing deciding it, which is exactly what it cannot do for LegacyPilot.
- **A dated boundary chosen by the deployment (candidate 2 unmodified).** The boundary becomes the adoption merge in this repository, so the date is recorded, not picked.
- **Have `verify` read a per-deployment environment variable naming the record.** A caller-named credential is a claim; the same reason `outgoing_key` is cross-checked against the base tree (`_outgoing_key_error`).

## References

- [ADR 0028: A deployment whose root key is unavailable can recover its root](0028-root-recovery.md)
- [ADR 0029: Installing the first usable root on a deployment that never held one](0029-genesis-for-a-deployment-that-never-had-a-root.md)
- [ADR 0030: `reuse.ref` is a floor, not a pin](0030-reuse-ref-is-a-floor.md)
- [ADR 0031: Recovery when the ledger predates `root_key_id`](0031-recovery-when-the-ledger-predates-root-key-id.md)
- [ADR 0014: The consumer owns its risk policy](0014-consumer-risk-policy-ownership.md)
- [Design: how a root becomes trusted](../design/history/root-establishment.md)
- [Design: root identity lifecycle state machine](../design/history/root-lifecycle.md)
- `src/change_harness/root_establishment.py:185-193` (`ROOT_NEVER_HELD`), `:489` (`classify_for_actor`), `:1008` (`_stray_recovery_signature`), `:1056` (`_declares_retirement`), `:1180` (`classify`), `:1700` (`_declaration_error`)
- `src/change_harness/verify.py:392` (`_establishment_verdict`), `:608` (`_walk_never_held`), `:764` (`_never_held_admission`), `:1327` (the C0 call site)
- `src/change_harness/ledger.py:169` (`parse_events`), `:213` (`check_ledger_text`), `:328` (`root_authorization`)
- `scripts/check_lightweight_trust.py:44-56` (`AUDITED_REUSE_REFS`, the shape this ADR copies), `:438-442` (where `reuse-sha` is enforced)
- `spec/admission/schemas/ledger-event.schema.json` (`additionalProperties: false`; `root_key_id` absent from the required set)
