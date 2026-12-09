> **Quarantined in v0.1 (ADR 0040).** No establishment or pin-line record is
> audited or admitted. The former Zeren records were removed and
> `AUDITED_ESTABLISHMENT_REFS` / `AUDITED_PIN_LINES` are empty. This directory
> documents the deferred procedure only; it is not a v0.1 authority path.

# Establishment records (ADR 0033)

One file per deployment: `<owner>__<repo>.json`, where the slug is the
deployment's own repository name with `/` replaced by `__`.

A record is how a deployment whose root key **existed, signed a policy seal
once, and is gone** gets a new root admitted. It is read from the executing
commit's tree by `verify._attested_admission`, and only if its SHA-256 is a
member of `AUDITED_ESTABLISHMENT_REFS` in
`src/change_harness/root/establishment_records.py`. Adding a record is therefore a C0
change to *this* repository, under *this* repository's root approval.

The record is the claim; the pull request it admits is only a pointer. Nothing
the admitted pull request writes can make the record true.

## Adoption steps

1. Open a pull request to this repository adding
   `establishments/<slug>.json` and `establishments/<slug>.evidence.md`
   (the bundle, the ledger excerpt, and the output of
   `scripts/check_establishment_record.py --json`).
2. Run the checker against the deployment's checkout:

   ```
   python scripts/check_establishment_record.py \
       --record establishments/<slug>.json \
       --deployment-checkout /path/to/<repo> \
       --known-use-policy /path/to/root/lightweight-policy.json \
       --ledger /path/to/ledger/events.jsonl --json
   ```

   It runs R1-R6 and prints what it could and could not measure. R7 (the
   actor) is the merge's, not the script's.
3. The same pull request adds the record's digest to
   `AUDITED_ESTABLISHMENT_REFS`, so this repository's `main` and the literal
   cannot disagree. `tests/test_establishment_record_parity.py` and
   `tests/test_check_lightweight_trust.py` fail if they ever do.
4. The deployment advances its `reuse.ref` past that merge, then opens its own
   pull request with the usual recovery files and
   `kind: root-establishment-attested` in `root/recovery.json`.

## What the record may not say

* `claim.state` is exactly `believed-unused-since-last-signature`. Not
  `unused` (that is `RETIREMENT_WITHOUT_KEY`, which the ledger *proves*) and
  not `never-held` (that is `ROOT_NEVER_HELD`, which history proves). Each is a
  different fact with a different proof.
* `claim.outgoing.known_use` must name a real use of the outgoing key, and the
  named `policy_sha` must be a commit whose policy bytes equal the base tree's
  sealed policy. A deployment that cannot name one use belongs in
  `ROOT_NEVER_HELD`.
* `attested_by` is the login the adoption pull request merged under. It is
  copied by review, never taken from the record's own say-so.
