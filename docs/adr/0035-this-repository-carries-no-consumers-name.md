# ADR 0035: This repository carries no consumer's name

Status: Rejected as written by ADR 0040 (2026-12-09); `establishments/` has since been removed and `root/apps.yaml` carries only the reference repo, not a consumer name.
Date: 2026-12-08
Amends: ADR 0033 (`docs/adr/0033-establishment-only-from-an-external-establishment-record.md`) §1 and the adoption procedure, ADR 0034 (`docs/adr/0034-the-pin-that-reaches-the-establishment-path.md`) §"Where the record lives"
Baseline: `dc46e91c1c3f412fcc6d374b129c81138cb6d21c` (change-harness origin/main, 2026-12-08)

## Context

This repository is a mechanism. It is installed by deployments it has never
met, and it is meant to keep working for deployments that do not exist yet. A
consumer's name appearing in it is therefore not a cosmetic problem: it is the
mechanism acquiring a fact about one customer that every other customer then
has to live with.

Right now it has three of those facts, and they are load-bearing:

```
establishments/Agentic-Harness-Stack__LegacyPilot.json
establishments/Agentic-Harness-Stack__LegacyPilot.pin.json
```

ADR 0033 §1 put them there deliberately, and gave a reason that is still
correct as far as it goes: an establishment record cannot live inside the pull
request it admits, because then the pull request would be its own evidence. It
has to be reviewed somewhere the claimant cannot rewrite. So the record moved
to *this* repository's `main`, and the verifier reads it from the **executing**
mechanism commit.

The cost of that choice was never measured. Measured now:

| Layer | What names the consumer | What a second consumer requires |
| --- | --- | --- |
| Data | `establishments/<owner>__<repo>.json` | two more files in this repository |
| Code | `AUDITED_ESTABLISHMENT_REFS` (`establishment_records.py:87`) | a new digest literal in this file |
| Code | `AUDITED_PIN_LINES` (`pin_lines.py:102`) | a new digest literal in this file |
| Code | `AUDITED_REUSE_REFS` (`check_lightweight_trust.py:44`) | sometimes a new commit literal |

Admitting a second deployment therefore means **this repository ships a new
version**. The mechanism's release cadence becomes a function of how many
customers it has. Worse, each release is a C0 change under *this* repository's
root key (`root_policy.py:165-169` lists `establishments/**` as `RESERVED_C0`),
so the mechanism's own root must vouch for a customer it does not own, cannot
audit past the record it was handed, and cannot revoke without another release.

The failure this creates is not hypothetical. It is the current state of this
repository: `AUDITED_ESTABLISHMENT_REFS` holds exactly one entry, and that
entry is LegacyPilot's.

## Decision

**A consumer's identity does not appear in this repository — not in a path, not
in a literal, not in a comment.**

Three consequences, in order of how much they change:

### 1. `establishments/` leaves this repository

The requirement that survives from ADR 0033 is the one it was right about: a
record must be reviewed somewhere the admitted pull request cannot rewrite.
That requirement does **not** imply the reviewer is this repository. It implies
the record is anchored to a commit that cannot be rewritten by the claimant.

ADR 0033 already proved the tool for this and then did not use it: git's own
history. `verify.py:_walk_never_held` (ADR 0029, G1–G3) already treats a base
checkout's past as "a record outside the pull request in the only sense git can
give". The establishment record is the same shape of fact. It belongs in **the
consumer's own history**, at a commit before the one being admitted, and the
reviewer's job becomes proving that commit is immutable and unreachable from
the head being admitted — a property this repository can check without knowing
whose repository it is checking.

### 2. The three literal sets stop being literal sets

`AUDITED_ESTABLISHMENT_REFS`, `AUDITED_PIN_LINES` and `AUDITED_REUSE_REFS` are
the same mechanism: *a list of digests this repository vouches for, written in
Python*. They are replaced by one rule that reads its answer from the tree being
verified:

> A record is admitted when its digest is reachable from the deployment's own
> pinned history and the record's own claims are satisfied against the base
> tree. Nothing in this repository enumerates it.

`AUDITED_REUSE_REFS` is the one with a real second job — it is the floor that
stops a consumer pinning to a mechanism commit that predates a fix (ADR 0030).
That job is about **this** repository's own versions, which is legitimately this
repository's business. It may stay a literal set. The other two may not.

### 3. The repository's own vocabulary is spelled out

`R1` and `R3` are behaviour grades this repository defines. A reader can look
them up here. `r109`, `r111`, `#587` and `coo` are not: they are pointers into a
tracker and a working process that a reader of this repository has no access to.
The line is not "no numbers in names", it is **whether the token resolves to
something inside this repository**.

This ADR therefore also renames the six test modules that used a tracker id or a
round number as their topic, and adds `tests/contract/test_test_names_are_readable.py`
to keep them from returning.

## What this ADR does not decide

Where exactly the consumer-side record lives — inside the consumer's `root/`,
in a dedicated branch, or as a git note — is a design question this ADR
deliberately leaves to the implementation following it. The constraint it fixes
is the negative one: not in this repository.

It also does not decide whether the existing LegacyPilot records move in this change
or a later one. Removing them without a replacement breaks a deployment that is
currently mid-adoption, which is a live-availability question, not an
architecture one.

## Consequences

**Good.** A new deployment needs no release of this repository. This
repository's root key stops vouching for customers it does not own. The
mechanism's identity no longer depends on who uses it, which is the only basis
on which it can be handed to someone outside the process that built it.

**Bad.** The verifier gets harder: proving a record is unreachable from the head
is more logic than looking a digest up in a frozenset. A bug there is a bug in
admission itself.

**Migration.** This ADR and the rename ship together and are revertible. The
`establishments/` removal ships after a replacement path exists, in its own
change, with the LegacyPilot deployment checked against it first.

## Alternatives considered

**Directory or Merkle hash in place of per-record literals.** Cheaper: one
literal per release instead of one per consumer. Rejected because it still puts
consumer data in this repository and still couples releases to consumer count —
it reduces the frequency of the problem without changing its shape.

**A dedicated establishment registry repository.** This repository stays clean.
Rejected because it invents a second mechanism to trust, with its own root key
and its own availability, to hold facts whose natural anchor (git history)
already exists in the consumer.

**Do nothing.** Correct in that the current mechanism is tested and works for
LegacyPilot. Rejected because the cost is not paid by LegacyPilot — it is paid by every
later consumer, in full, at the moment they arrive.
