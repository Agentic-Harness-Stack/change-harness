# Offline receipt: watch `ch verify` judge real signatures, no network

This directory holds one signed receipt — an evidence bundle, the permit issued
over it, two cosign signature bundles and their public keys — plus
`make_demo.py`, which produces a fresh one on your machine. Nothing here needs a
GitHub App, a root key, or the transparency log.

You need a checkout of this repository and **cosign v3** (this repository pins
v3.1.6; a cosign v2 verifier cannot check a v3-signed bundle — see
[Compatibility](#compatibility)). Run the commands below from this directory
with the CLI on your `PATH` (`pip install .`), or prefix each with
`PYTHONPATH=../../src python3 -m change_harness.cli`.

## 60 seconds: the cold receipt

The checked-in receipt was generated at the `generated_at` in `digests.json`
and its permit expired ten minutes later, so it is late by the time anyone
reads it. Load the trusted public-key digests, then judge it:

```bash
d() { python3 -c "import json;print(json.load(open('digests.json'))$1)"; }
S="--signature-bundle evidence.sig.json --public-key evidence.pub \
   --public-key-digest $(d "['evidence']['public_key_digest']") \
   --permit-signature-bundle permit.sig.json --permit-public-key permit.pub \
   --permit-public-key-digest $(d "['permit']['public_key_digest']")"
C="--bundle evidence.bundle.json --permit permit.json --lightweight-policy lightweight-policy.json"

ch verify $C        # FAIL, exit 1 — "permit is expired"; signatures_verified: false
ch verify $C $S     # FAIL, exit 1 — every signature verified; the one error is still "permit is expired"
```

Both calls refuse, and the second is the interesting one: both cosign
signatures verify over the exact bytes on disk, the bundle, permit and live
anchor agree on every bound field, and the only error left is the clock. A
permit lives for ten minutes at most (the policy's `max_permit_ttl_seconds`),
so a receipt left on disk for later is correctly refused for being late. That
is the single-use, short-lived permit design, not a defect; the next section
mints a fresh one and shows the other exit codes. (`INCOMPLETE`, exit 3, is
what the first call returns while the permit is still inside its window: no
error, but no signature proven.)

Every tamper below is judged against the expired permit, so each row's errors
come with `permit is expired`; what the row lists is what the tamper adds:

| What you change | What `ch verify` says (all `FAIL`, exit 1) |
|---|---|
| One byte of the bundle: `sed 's/"passed": 1/"passed": 0/' evidence.bundle.json > /tmp/t.json`, verify `--bundle /tmp/t.json` | `permit evidence_bundle_digest does not match bundle`, `test counts are inconsistent`, and `evidence signature verification failed` |
| One field of the permit: change `"change_id": "1"` to `"2"` | `bundle change_id does not match permit`, and the permit signature fails |
| The anchor's epoch: `"epoch": 1` → `2` in a copy of `lightweight-policy.json` | `permit epoch does not match the live trust anchor`, `permit gate_digest does not match the live trust anchor` |
| Swap the evidence public key for the permit one (`--public-key permit.pub`) | `evidence signature verification failed: public key does not match the trusted digest` |
| Point `--cosign` at a binary that does not exist | `cosign is not available` — twice; absence of a verifier is a failure, not a pass |

The third and fourth rows are the two trust anchors worth internalising: the
permit binds to the **file digest and epoch of the live policy**, and a public
key is trusted only through its **digest**, never through the file itself.

## 2 minutes: issue a live one and consume it exactly once

```bash
python3 make_demo.py --out /tmp/receipt
```

The script generates two throwaway cosign key pairs in a temporary directory,
writes a frozen `lightweight-policy.json` as the live anchor, builds the R0
bundle, issues the permit with the real `scripts/permit_issue.py` against that
anchor, signs both files with `cosign sign-blob`, and prints the exact commands
below with the digests filled in. Private keys are destroyed with the
temporary directory unless you pass `--keep-keys`.

| Step | Command (as printed) | Outcome |
|---|---|---|
| 1 | `ch verify … --bundle … --permit … --lightweight-policy …` | `INCOMPLETE`, exit 3 — documents agree, no signature proven |
| 2 | `ch verify … --signature-bundle … --public-key … --public-key-digest … --permit-signature-bundle … …` | `PASS`, exit 4 — signatures verified, not yet consumed |
| 3 | `ch consume … --ledger-dir /tmp/receipt/ledger --request-id demo-1` | `CONSUMED`, exit 0 |
| 4 | the same `ch consume … --request-id demo-2` | `REPLAY: permit was already consumed`, exit 1 |
| 5 | `ch verify … --ledger-dir /tmp/receipt/ledger --request-id demo-1` | `PASS`, exit 0 — verified and accounted for |

The exit code is the contract. It never collapses two different outcomes into one.

| Exit | Verdict | Meaning |
|---|---|---|
| 0 | PASS | everything verified and the permit is recorded as consumed |
| 1 | FAIL | at least one concrete error; the list names it |
| 3 | INCOMPLETE | no error, but a signature has not been proven |
| 4 | PASS | signatures verified, consumption not checked |

Run the script again after step 2 and wait ten minutes before step 3 if you
want to see a fresh `consume` refuse an expired permit.

## What is real and what is synthetic

| Part | Status |
|---|---|
| cosign signatures over the exact bytes on disk | real |
| permit issuance (`scripts/permit_issue.py`, bound to the anchor's digest, epoch and revocation digest) | real |
| `ci_oidc` on the bundle | **synthetic**: the verified shape a GitHub-issued token yields, but no token was exchanged. `ci_evidence.py` never marks its own claims verified; only the real CI path can |
| `tests` counts on the bundle | **synthetic**: one placeholder case; nothing was executed |
| signing keys | throwaway; never shipped; `--keep-keys` keeps them under `keys/` |
| transparency log | disabled for signing (a demo key has no public identity); production signs keyless and publishes to Rekor |

The bundle says so itself in its `demo` block. Never put these public keys or
digests into a real trust policy: they prove nothing about any repository.

## Why a frozen anchor instead of `root/gates.lock`

`ch verify` compares the permit's `epoch`, `gate_digest` and
`revocation_digest` with the live anchor it is pointed at. This repository's
own `root/gates.lock` changes with every workflow pin; a receipt bound to it
would be refused after the next repin. The lightweight layout makes the signed
policy file itself the anchor, so the checked-in receipt stays valid (until the
permit expires) regardless of what happens to `root/`. Pass
`--lightweight-policy` and nothing under `root/` is read.

## Files

| File | Role |
|---|---|
| `make_demo.py` | produces a fresh receipt; never overwrites an existing one |
| `evidence.bundle.json` | the R0 evidence bundle the permit was issued over |
| `permit.json` | the permit, bound to bundle, anchor and window |
| `lightweight-policy.json` | the frozen live anchor (`lightweight-policy/v0.1`, demo placeholders) |
| `evidence.sig.json`, `evidence.pub` | bundle signature and its public key |
| `permit.sig.json`, `permit.pub` | permit signature and its public key |
| `digests.json` | the trusted public-key digests, every file's digest, `generated_at`, cosign version |

`tests/test_offline_receipt.py` guards the checked-in set without cosign: file
digests, the self-contained anchor, and the structural verdict inside and
outside the permit's window. With a cosign binary present it also runs the
producer end to end.

## Compatibility

* This checked-in receipt was signed with cosign v3.1.4; the current repository
  pin is v3.1.6. A v3-signed bundle fails under a cosign v2 verifier
  (`ecdsa: Invalid IEEE_P1363 encoded bytes`); a v2-signed bundle verifies under
  v3. The producer detects which signing flow the installed cosign supports
  (`signing-config` on v3, `--tlog-upload=false` on v2).
* Without a cosign binary, `ch verify` fails with `cosign is not available`,
  and `make_demo.py` exits 1 before writing anything.

Real trust starts in [docs/operations/start/consumer-root.md](../../docs/operations/start/consumer-root.md);
this example is the read-only rehearsal in front of it.
