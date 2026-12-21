# ADR 0034: The pin move is a principal action, recorded against a reviewed pin line

Status: Deferred/Experimental by ADR 0040 (2026-12-09); shipped #643 is not an accepted v0.1 authority claim; depends on real root custody.
Date: 2026-12-07
Amends: ADR 0033 (`docs/adr/0033-establishment-only-from-an-external-establishment-record.md`), the adoption procedure step 5
Baseline: `b905d3e4bb3cfa77d2de478e004472ff467cbb86` (change-harness origin/main, 2026-12-07)

## Context

ADR 0033 gives a deployment whose root key existed, signed once, and is gone
one way back: an `ESTABLISHMENT_RECORD` in this repository, read by the
verifier from the **executing** mechanism commit. Its adoption procedure (step
5) then says:

> The deployment advances `reuse.ref` to a commit containing the literal
> (ADR 0030's floor), then opens its own PR with the five recovery files and
> `kind: root-establishment-attested`.

That step is written as if advancing the pin were free. It is not. Measured on
LegacyPilot, 2026-12-07, immediately after ADR 0033 merged:

```text
LegacyPilot pin (change-harness-pr.yml / change-harness-verdict.yml `uses:`)
    4e1536cb0d0875b5a6c50c3033e0bb836817bd68

4e1536c carries src/change_harness/root_establishment.py?
    no  (git cat-file -e -> exit 128)

So the executing verifier is 4e1536c's, which has no
ROOT_ESTABLISHMENT_ATTESTED branch at all.
```

Advancing the pin means editing a file under `.github/workflows/`. Under
`policies/universal.policy.json` at every audited ref:

```json
{ "c0": ["root/**"], "default_risk": "C0" }
```

`.github/**` matches no explicit tier, so it falls through to `default_risk`,
which is `C0`. Measured with `policy.classify`:

```text
.github/workflows/ci.yml  ->  risk=C0  c0=True  decision=ESCALATE
```

And `ESTABLISHMENT_PATHS` does not contain `.github/**`
(`src/change_harness/root_establishment.py:83`). That exclusion is correct and
must not change: a pull request that can edit the pinned `uses:` line chooses
which code judges it. The three facts compose into a state ADR 0033 does not
decide:

```text
to run the establishment code, the executing commit must carry it
to carry it, the pin must advance
to advance the pin, .github/** changes
.github/** is C0 and is not an establishment path
-> an ordinary root approval is required
-> the outgoing key that would sign it is gone
```

This is the same shape as ADR 0031's finding, one hop later. ADR 0030's floor
let a consumer stay *behind* an audited ref and still verify, which made the
establishment path reachable in principle. It did not make the consumer's own
`uses:` line move.

## The question the draft got wrong

A first draft of this ADR listed three candidates: one commit that both moves
the pin and carries the declaration, widening `ESTABLISHMENT_PATHS` to the two
workflow files, and a one-time credential in the record. Each was assumed to
be buildable. Two of the three are not, and the reason they are not is the
answer to the question that has to be asked first:

> **Is there any position in this system where the executing pull request is
> judged by code or data that new rules can reach, while the old code is still
> what runs?**

Measured, the answer is **no**. The composition of the mechanism is:

| Position | What decides it | Can a new rule reach it while `4e1536c` runs? |
| --- | --- | --- |
| `uses:` resolution | GitHub, from the caller's YAML at the base tree | No — it *is* the old/new switch |
| Which policy classifies the diff | `change-harness-enforce.yml` at `job.workflow_sha` (the pin), `.change-harness/policies/*` from that commit (`enforce.yml:356-370`) | No |
| Whether a root change is even routed to establishment | `4e1536c`'s `verify.py`; it has no establishment branch | No |
| The verdict artifact | Written by `4e1536c`'s verifier | No |
| The required status check | The branch protection rule, bound to the check name the *new* code would not yet emit the same way | No — and changing it is itself an admin action |
| Environment / variables the verifier reads | `GITHUB_ACTION_PATH`, runner secrets, `inputs.*` from the caller's YAML | All are in or derived from `.github/` or the consumer's repo, all gated by the same pin |

`reuse.ref` is read by `check_lightweight_trust.py:453-476` from the
**executing** tree (`.change-harness/scripts/…`), so a value the consumer
writes in `root/lightweight-policy.json` today is compared by `4e1536c`'s
hard-equality rule against `4e1536c` — which is exactly what LegacyPilot's red
verdict says. There is no external data file the old code consults at verdict
time, no environment variable it honours, and no change to *this* repository's
`enforce.yml` that reaches a consumer pinned below it.

The direct answer, for the record:

> **No. The pin is the only switch, and the switch is inside
> `.github/`. Nothing else in the running system is reachable from the outside
> while the old commit executes.**

## Decision

### 1. A pin move cannot be granted by any pull request. It is a principal action.

Candidates 1 and 2 of the draft are withdrawn. Neither can be built, and the
reason is structural rather than a matter of engineering time:

- **Candidate 1 (one commit that moves the pin and declares the
  establishment):** the verdict for that PR is produced by `4e1536c`, whose
  code has no branch that reads `root/recovery.json` as an establishment
  declaration. It sees a C0 change with no signature. The new code is not what
  runs — that is the entire reason `ESTABLISHMENT_PATHS` is a set. Rejected on
  measurement.
- **Candidate 2 (widen `ESTABLISHMENT_PATHS` to `.github/workflows/**`,
  bounded to the `uses:` line):** the *bound* would have to be enforced by the
  verifier that reads it. That verifier is `4e1536c`, which has no
  establishment branch and whose `ESTABLISHMENT_PATHS` does not contain those
  files either. The widened set only has an effect in the code that already
  ships it — i.e. the code the pin is supposed to move *to*. Circular.
- **Candidate 3 (a credential in the record):** the credential would be
  checked by the verifier, from the executing commit. Same circularity.

What is left is the only actor that can move a `uses:` line without a root key:
**the repository owner, acting as a principal, outside the pull-request
path.** That is not a loophole to be minimised; it is the system's actual
trust root for a deployment that no longer holds its key, and ADR 0028 already
says a deployment's root authority derives from repository ownership. The
problem was never that a human acts. The problem was that no record existed
that says *what* they did, *why* it was permitted, and *that it was done once*.

So the decision is to **make the principal action a first-class, reviewed,
auditable, one-time artifact**, and to make every other route to the same
effect — including the one that looks cheaper — a refusal.

### 2. The artifact: a PIN-LINE record, reviewed here, applied by the owner

The unit is not "a pin move". It is **a specific old pin moving to a specific
new pin, for a specific deployment, under a specific establishment record.**
That is a value ADR 0033 already has most of the input for.

A record lives at `establishments/<owner>__<repo>.pin.json` in *this*
repository, reviewed and merged with the same C0 merge that reviews the
establishment record itself:

```json
{
  "schema": "change-harness/pin-line/v0.1",
  "deployment": "Agentic-Harness-Stack/LegacyPilot",
  "from": "4e1536cb0d0875b5a6c50c3033e0bb836817bd68",
  "to":   "260fe9effa16346061df520c8f0eff14bcfc5a04",
  "reason": "root-establishment-attested",
  "establishment_record": "sha256:7b7bb8baa214f7ec6b359e715cb80fa4403fe6e5aaf208847f83e79a4643888d",
  "applied_by": "<GitHub login of the repo owner who performs the move>",
  "applied_at": "<commit sha of the owner's commit in the consumer repo>"
}
```

Its digest is added to `AUDITED_PIN_LINES` in
`src/change_harness/pin_lines.py` by the same merge. That is the whole
enforcement surface, and — critically — it is enforced in **two places with
two different powers**:

**A. A CLI refusal in *this* repository (`ch pin apply`).** The tool that
performs the move reads the record, checks the move is `from -> to` exactly as
written, checks `to` is in `AUDITED_REUSE_REFS`, checks the existence and
digest of `establishment_record`, and refuses on any mismatch. It never
invents a `to`. This is convenience and typo-prevention; it is not the
security boundary, because the owner can edit YAML by hand.

**B. A refusal in the *new* code, for every later reader of that pin.**
ADR 0030's floor means any audited commit may be the declared `reuse.ref`.
But ADR 0030's floor was written before a pin could *be* the thing that
changed. ADR 0034 adds the missing half:

> A deployment that used a pin-line record to move its pin carries the
> evidence of that record **in its own tree**, and any later audit — including
> this repository's `check_workflow_boundaries` and the consumer's own
> `ch doctor` — reads it and compares it against the committed `uses:` line.
> A mismatch is a refusal, not a warning.

That is what makes the move auditable *after the fact* by code, without
requiring the old code to understand the record at the time. The audit is
eventually consistent by construction; that is the honest consequence of "the
old code is the only code that runs", and it is the reason the record has to
be in this repository, under this repository's review.

### 3. What makes it "reviewed, auditable, once" and not "a bypass"

Four properties. Each has a mechanical check, not a promise.

| Property | How it is enforced |
| --- | --- |
| **Reviewed** | The record is merged to `main` here under this repository's C0 review, *before* the owner touches the consumer. A reviewer sees the exact `from -> to`, the reason, and the establishment record digest. The owner's move is then a mechanical application of a reviewed value. |
| **Auditable** | The record is append-only and stays in `establishments/`. The consumer's commit that applies the pin carries `pin_line: <record digest>` in `root/lightweight-policy.json` (or a `root/PIN-LINE` file if the policy cannot carry it), so any later reader can reconstruct the chain `record -> audit -> pin` from git alone. |
| **Once** | `applied_at` is a specific commit sha; the record is a single-use value. Re-applying or moving a second time needs a new record with a new `from` equal to the previous `to`. A record whose `from` is not what is currently pinned is a refusal. This is the same "installation-commit bound" shape ADR 0033 R1 uses, applied to the pin. |
| **Not a downgrade** | `to` must be in `AUDITED_REUSE_REFS` *as compiled into the record's own commit here*; `to` must be at or above `from` (ADR 0030's floor is not inverted); and the record must name an `establishment_record` whose digest is in `AUDITED_ESTABLISHMENT_REFS`. A pin-line record without an establishment record is meaningless and is refused. **A pin move never needed an establishment record; it is the establishment record that needs the move.** |

The last row is the one that answers "can this be used to downgrade?" —
because the answer has to be *no, and it must be impossible to make it yes by
choosing a different reason string*. The `reason` field is **not free text**.
It is an enum with exactly one member today:

```
root-establishment-attested
```

and adding a member is a change to this repository's `pin_lines.py` under C0
review, not a value a consumer can choose. A consumer that lacks an
establishment record has no pin-line path at all; it has the ordinary C0
approval path, which is closed for the same reason it always was.

### 4. Banning the "consumer downgrades `.github/`" path

The draft's option 2 is not only unbuildable, it must be **actively refused**,
because a future implementation could try to build it and a consumer could try
to use it. The rule is:

> **No rule in this repository may ever classify a change to `.github/workflows/**`
> as anything other than C0, may never add it to `ESTABLISHMENT_PATHS`, and may
> never let a consumer's overlay lower `default_risk` or remove a `c0` entry
> its base declared.**

That last clause is ADR 0030's "Known gap (not fixed here)" — `extends: ./default`
shadowing. It is promoted here from a known gap to a **required companion
change**, because ADR 0034 makes the exact path the gap exposes (`a consumer
that can write its own overlay can author a floor`) a route to moving the
pin. Closing it is not optional if a pin-line mechanism exists:

- `policy.py` must reject an overlay that lowers `default_risk` below its
  base's, or that drops a `c0` entry its base declared. The merge is a
  monotone meet, not a replacement.
- A test must fail if any audited `policies/*.policy.json` ever classifies
  `.github/workflows/change-harness-pr.yml` or `…-verdict.yml` as below C0.
  That test is the ban, in code, today.

## Why this is "humans act", defined, not "bypass"

The task asked for one of two answers. The honest one is: **there is no
in-rule route that the old code can see, so a person must act — and that fact
is now the design, not a failure of it.**

The person must:

1. **Be the repository owner**, and authenticate as themselves (not a bot, not
   the merger App). The `applied_by` field is a GitHub login, and `ch pin apply`
   refuses unless the token's actor matches `applied_by` in the record.
2. **Apply a reviewed value, not choose one.** The record names `from` and `to`;
   the tool refuses anything else, and refuses a `to` that is not audited.
3. **Leave one commit, which is its own audit trail.** The commit message is
   generated from the record; the commit sha is written back into a follow-up
   record or ledger entry. There is no second move without a second record.
4. **Not touch anything else.** The commit's diff is exactly the `uses:` line
   (two files, one line each) plus the pin-line marker. Anything else is outside
   the record and shows up in the next `ch doctor`.

This is the same shape as ADR 0028's ownership-derived authority: the root
principal's authority comes from repository ownership. The addition here is
that ownership acting is *bounded by a reviewed value and recorded as a
commit*, so "a person did it" is not the same as "a person decided it".

## Consequences

- **LegacyPilot can be unblocked**, but only in this order: (a) open the pin-line
  record here naming `4e1536c -> 260fe9e` with the LegacyPilot establishment digest,
  merge it; (b) the owner applies it in LegacyPilot with one commit; (c) LegacyPilot
  reopens the `root/recovery.json` PR, which now runs `260fe9e`'s code and
  reads the record. Step (b) is the only human action, and it is the action
  the system has no way to automate.
- **The pin-line record is not a general admin override.** It requires an
  establishment record whose digest is already audited. A deployment without
  one has no reason string that admits it.
- **The `.github/**` exclusion is reaffirmed** and the overlay-shadow gap is
  promoted from "known" to "must close with this ADR", because this ADR is the
  first feature for which that gap is a route to moving the pin.
- **ADR 0033's adoption procedure step 5 is amended** to: "and, where the
  executing commit does not carry the establishment code, the deployment's
  owner applies the reviewed pin-line record from `establishments/<slug>.pin.json`
  as described in ADR 0034."

## Implementation checklist

Code:

- [ ] `src/change_harness/pin_lines.py` (new): `PIN_LINE_SCHEMA`, `PIN_LINE_ROOT
  = "establishments"`, `PIN_LINE_SUFFIX = ".pin.json"`, `PIN_LINE_REASONS =
  frozenset({"root-establishment-attested"})`, and `AUDITED_PIN_LINES: frozenset[str]`
  (digests), mirroring `establishment_records.py`.
- [ ] `scripts/check_lightweight_trust.py`: re-export `AUDITED_PIN_LINES`;
  add the record-shape checks (from/to/reason/establishment digest) and a
  *refusal* when `pin_line` is present but its digest is not audited.
- [ ] `src/change_harness/policy.py`: monotone overlay merge — refuse an overlay
  that lowers `default_risk` or deletes a `c0` entry its base declared
  (closes ADR 0030's known gap; required by §4).
- [ ] `src/change_harness/cli/main.py` (`ch pin apply`): read record, refuse
  non-matching `from`/`to`, refuse unaudited `to`, refuse actor mismatch,
  write the marker, print the commit sha for write-back.
- [ ] `src/change_harness/root_establishment.py`: `ESTABLISHMENT_PATHS`
  **unchanged**; add a comment pointing at this ADR for why `.github/**` stays out.

Tests:

- [ ] A test that any audited `policies/*.policy.json` classifies the two
  change-harness workflows as C0 (the ban, in code).
- [ ] A test that `classify` never returns below the base's `default_risk` for
  any overlay in the test corpus (the monotone merge).
- [ ] A test that `ch pin apply` refuses: wrong `from`, unaudited `to`,
  `to` below `from`, a reason outside the enum, a missing establishment digest,
  and an actor that is not `applied_by`.
- [ ] A parity test that `check_lightweight_trust.AUDITED_PIN_LINES` **is**
  `pin_lines.AUDITED_PIN_LINES` (same shape as
  `tests/test_establishment_record_parity.py`).

Recovery / no downgrade:

- [ ] A test that a consumer without an establishment record cannot construct
  any pin-line record that passes, for every reason in `PIN_LINE_REASONS`
  (today: one, and it requires the recorded digest).
- [ ] A test that adding a reason to `PIN_LINE_REASONS` without a matching
  implementation fails (the enum is not free text).

Docs:

- [ ] ADR 0033, step 5, amended with the pointer to this ADR.
- [ ] `docs/adr/0030-reuse-ref-is-a-floor.md`, "Known gap": mark it closed by
  ADR 0034 §4.

## Alternatives rejected, one line each

- **One commit that moves the pin and declares the establishment.** The
  verdict is produced by the old code, which has no establishment branch; the
  new code is not what runs. Rejected on measurement.
- **Widen `ESTABLISHMENT_PATHS` to `.github/workflows/**`.** The bound would be
  enforced by the old code, which does not have the set entry either; and the
  PR would choose its judge. Rejected on measurement *and* on the red line.
- **A credential in the establishment record.** Same circularity: the reader
  of the credential is the old code.
- **Let the owner edit the pin through the host's admin bypass.** That is the
  bypass this system exists to replace; ADR 0028's "what it does not do"
  declines to defend it. Rejected — and what this ADR does is narrower: it
  leaves the owner's action but bounds it to a reviewed value and a recorded
  commit, which the admin bypass does not.
- **Delete `root/` and start over as genesis.** `root/**` is tracked; deleting
  it is a C0 change needing the same missing signature.
- **Tell LegacyPilot to pin an unaudited commit and verify anyway.** That is ADR
  0030's floor removed, not extended.

## Open question this ADR deliberately leaves open

`applied_at` names a commit in the consumer. How that commit is made (UI edit,
local clone, PR merged by the owner) is not constrained by this ADR, because
the constraint that matters — "the value is reviewed here and the diff is
exactly that value" — is checked after the fact by `ch doctor` and by the
consumer's own later audits. Whether that after-the-fact check is strong enough
to be called "enforced" is the next question, and it is the same question
ADR 0033 asks of establishment records, one layer out. This ADR does not
pretend to answer it.

## References

- [ADR 0033: An establishment is admitted only from a record outside the pull request](0033-establishment-only-from-an-external-establishment-record.md)
- [ADR 0030: `reuse.ref` is a floor, not a pin](0030-reuse-ref-is-a-floor.md)
- [ADR 0031: Recovery when the ledger predates `root_key_id`](0031-recovery-when-the-ledger-predates-root-key-id.md)
- [ADR 0028: Root recovery](0028-root-recovery.md)
- `src/change_harness/root_establishment.py:83` (`ESTABLISHMENT_PATHS`)
- `scripts/check_lightweight_trust.py:44-56` (`AUDITED_REUSE_REFS`), `:453-476` (`reuse-sha`)
- `src/change_harness/policy.py:81-126` (the overlay-shadow gap this ADR closes)
- `.github/workflows/change-harness-enforce.yml:356-370` (which policy classifies the diff)
