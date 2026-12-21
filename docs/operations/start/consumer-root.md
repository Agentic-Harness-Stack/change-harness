# Consumer root onboarding

Status: manual runbook. The decision is [ADR 0007](../../adr/0007-root-is-per-deployment.md).

This runbook creates the root of trust for **your** repository. Change Harness ships
the templates, schemas, ceremony scripts, and validators; it does not ship a root you
can inherit. Copying this project's live `root/**` gives you a trust anchor whose
private key you do not hold.

The validator takes an explicit root directory. It no longer infers the repository
root from the location of `gates.lock`, and it fails closed when the directory is
missing or when `gates.lock` sits outside it:

```bash
python3 scripts/check_trust_policy.py --root-dir . ...
```

Pass `--root-dir` to the checkout you are validating. A consumer tree therefore keeps
any layout it likes; nothing depends on `root/gates.lock` being exactly two levels below
the working directory.

This validator's **code pins** - `verifier-pin`, `gate-scripts*`,
`gate-workflows*` and `schema-*` - describe the tree the gate code runs from, so they
are checked only where that tree is `--root-dir` itself: a deployment carrying
`root/self-hosted.json` and the harness's own `scripts/`, `spec/admission/schemas/*` and
`src/change_harness/`. On an ordinary consumer tree those pins are out of scope and
the report says `"code_pins_checked": false`; everything that describes *your*
deployment (evidence and permit keys, root fingerprint, permit TTL) is still
checked. See step 7 for what you get instead on the lightweight path.

## What you are creating

| Artifact | Owner | Committed | Contains |
|---|---|---|---|
| `root/trustees.public.pem` + `root/trustees.yaml` | your root principal | yes (public part only) | your public key, fingerprint, custody notes |
| `root/authority.yaml` | your root principal | yes | your seats, autonomy ceiling, risk classes |
| `root/apps.yaml` | your root principal | yes | your adjudicator and merger App ids |
| `root/gates.lock` | your root principal | yes | pins over your gate scripts, workflows, schemas, keys |
| `root/trust-policy.example.json` | the shipped template | yes | placeholder copy this step fills in; it is not signable |
| `root/trusted-evidence.pub`, `root/trusted-permit.pub` | your CI | yes (public only) | verifier keys; private halves in the `admission` environment |
| `root/trust-policy.json` + `root/trust-policy.bundle` | your root principal | yes | root-signed trust policy |
| `root/self-hosted.json` | nobody | **no** | factory marker; must be absent from your tree |

## Prerequisites

- Write access and rule-set bypass on your repository, as the root principal.
- An offline machine for the ceremony; the private key and passphrase never touch the
  repository, CI, logs, or an agent context.
- A GitHub App creation path (org owner or personal account).
- `cosign` 3.x for the evidence and permit key pairs.

## Step 1: scaffold from templates

Run the scaffolder against your repository root:

```bash
python3 scripts/init_consumer_root.py --out .
```

That is the full layout (the default). In a checkout with no `root/` yet, `ch onboard
--apply` scaffolds the lightweight layout instead (see the layout note below).

It writes placeholder templates and nothing else:

```text
root/trustees.example.yaml           → root/trustees.yaml
root/apps.example.yaml               → root/apps.yaml
root/authority.example.yaml          → root/authority.yaml
root/gates.example.yaml              → root/gates.lock
root/seat-registry.example.json      → root/seat-registry.example.json
root/standing-grants.example.json    → root/standing-grants.example.json
```

It does **not** write `root/trust-policy.example.json` (the scaffolded copy is meant to
be filled, not kept under its `.example` name). The template you fill in step 6 ships
inside the package, so a consumer repository never has a local copy to `cp` — reach for
it at the path step 6 gives you.

It never generates, reads, or writes key material, never creates a trust policy, and
never produces a signed artifact. `init_consumer_root.py` alone does **not** write
`root/trust-policy.json`; that file comes from step 6 (`ch onboard --apply`), which
scaffolds it from the template `root/trust-policy.example.json` shipped with the
package. It refuses to overwrite existing files without
`--force`, and it refuses any tree that already contains `root/self-hosted.json` — that
is a deployment instance, including this project's own repository.

The layout is an explicit input, not something inferred from `--mode` (ADR 0032). Two
commands take it, and they spell the flag differently:

- `ch bootstrap --layout full|lightweight` records your choice in
  `change-harness.yaml` as `layout:`. A fresh tree with no `root/` defaults to
  `lightweight`.
- The scaffolder itself takes it as `--mode`, not `--layout`:
  `python3 scripts/init_consumer_root.py --out . --mode lightweight` writes
  `root/lightweight-policy.json` and no `root/gates.lock`; `--mode full` (the default)
  writes `root/gates.lock` and expects `root/trust-policy.json`.

`ch bootstrap`'s `next_steps` prints the exact `init_consumer_root.py --mode <layout>`
command for the layout it recorded, so copy that line rather than assembling it. On the
scaffolder, `--mode` only chooses the layout; the gate's blocking decision is
`ch bootstrap --mode shadow|enforce`, a separate flag (ADR 0032).

Do **not** copy any of these from Change Harness:

```text
root/trustees.public.pem   root/trust-policy.json    root/trust-policy.bundle
root/trusted-evidence.pub  root/trusted-permit.pub   root/gates.lock
root/apps.yaml             root/authority.yaml       root/self-hosted.json
```

Every file the scaffolder writes contains `REPLACE_WITH_…` placeholders. Replace them
with your own identities before running the ceremony.

## Step 2: run the root ceremony (offline)

There are **two parallel ways** to produce your root key. Pick one. Path B prints all three values (`key_id`, `fingerprint`,
`public_key`) for `root/trustees.yaml`; Path A produces a cosign-compatible
public PEM and bundle but does not emit a `key_id`.

| Path | Needs | Produces | Sign with | Use when |
|---|---|---|---|---|
| **A. Ceremony script** | Node + the `cosign` binary | a cosign-compatible encrypted PEM (`root/trustees.public.pem`) + a `.bundle` sidecar; **no `key_id`** | `ch root sign` / `cosign` | you want **cosign compatibility**: the `cosign verify-blob` check in step 8, a hardware token flow, or an auditor that reads PEM/cosign bundles |
| **B. `ch root keygen`** | only Python (change-harness, plus the optional `PyNaCl`) | an **encrypted JSON envelope** (`ciphertext`/`nonce`/`salt`/`version`), *not* a PEM | `ch root sign-doc` | you only need to sign **on this machine**; no Node, no cosign |

The ceremony script depends on Node and `cosign` (`scripts/ceremony/root_ceremony.ps1`
shells out to `scripts/ceremony/root_keygen.mjs`). A machine without those cannot run
it — for that machine, path B is the supported route. If you will verify with
`cosign verify-blob` (step 8) or need a PEM the cosign toolchain reads, use path A;
path B's envelope is read by `ch root sign-doc`, while `ch root verify-doc` takes the public key printed by `keygen`; neither is cosign-readable.

### Path A: the ceremony script (Node + cosign)

On the offline machine, in a checkout of your repository:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ceremony/root_ceremony.ps1
```

The script refuses to write the private key inside the repository and prints only paths
and the fingerprint. Commit `root/trustees.public.pem`, then set in `root/trustees.yaml`:

- `trustees[].id`: your trustee id;
- `trustees[].key_id`: your key id;
- `trustees[].fingerprint`: the printed fingerprint;
- `key_custody` and `backup`: how you actually store them.

Keep the encrypted private key and passphrase offline and separate.

### Path B: `ch root keygen` (pure Python, no Node, no cosign)

`ch root keygen` generates an Ed25519 root key in-process and writes **only the
encrypted private half** to an **AES/SecretBox + scrypt** JSON envelope (the fields are
`ciphertext`, `nonce`, `salt`, `version`) — it is *not* a cosign PEM. The same envelope
is read by `ch root sign-doc`; `ch root verify-doc` takes the public key directly.

```bash
export CHANGE_HARNESS_ROOT_PASSPHRASE='<long passphrase>'
ch root keygen --store file --path /secure/offline/root-key.enc
```

It prints JSON with `public_key`, `key_id`, and `fingerprint` (and `path`):

```json
{
  "fingerprint": "7627…5724",
  "key_id": "7627…5724",
  "ok": true,
  "path": "/secure/offline/root-key.enc",
  "public_key": "yKla81KPTD6UV…ZsSc=",
  "store": "file"
}
```

Details that are easy to get wrong:

- **`--path` is required** with `--store file` (the default). `--store keychain` uses the
  OS keychain instead and needs the optional `keyring` package
  (`pip install keyring`); it takes `--service`/`--account` instead of `--path`.
  A same-user OS keychain is a convenience seal, not a boundary against a local
  agent (ADR 0006/0042); production roots use offline/HSM or an external signer.
- **The passphrase comes from the environment variable** named by `--passphrase-env`,
  default `CHANGE_HARNESS_ROOT_PASSPHRASE`. It is **never read interactively** and there
  is no prompt: with the variable unset the command fails rather than ask. Use
  `--passphrase-env` to name a different variable if you prefer.
- **`PyNaCl` is required** for the local-custody path (the cryptography behind the
  envelope). Without it `keygen` exits `2` with an install hint; install it with
  `pip install 'PyNaCl>=1.5'` (or `pip install 'change-harness[bootstrap]'`).
- **Do not put the `.enc` file in the repository.** See the box below — this
  project's `.gitignore` excludes `*.enc`, but a consumer repository does not
  inherit that rule.

**Signing with it is a ceremony, not a service call (ADR 0006).** `ch root sign-doc`
loads the envelope, then requires an interactive confirmation at a terminal:

```bash
ch root sign-doc --store file --path /secure/offline/root-key.enc \
  --document root/trust-policy.json --out root/trust-policy.signature.json
```

On a non-terminal stdin it is **refused** with exit code **3** — this is the control
working, not a failure you should script around:

```
refused: refusing to sign: stdin is not a terminal (this command requires an
interactive ceremony; there is no --yes bypass)
```

At the terminal it asks `Sign this document with the locally stored root key? [y/N]`;
anything but `y`/`yes` declines and exits `3`. It refuses to sign bytes that are not a
JSON object. Verify the result with a full `ch root verify-doc` (all three flags are required;
`--public-key` takes the base64 value from `keygen`, the signature is the file
`sign-doc` wrote):

```bash
ch root verify-doc --public-key <public_key> \
  --document root/trust-policy.json --signature root/trust-policy.signature.json
```

Exit `0` means valid, `1` invalid, `2` usage (for example a missing flag) —
verification uses only the public key.

If the deployment also needs the local key to sign the seat registry or a
root-signature sidecar, the same ceremony applies:

```bash
ch root sign-registry --store file --path /secure/offline/root-key.enc \
  --registry root/seat-registry.json --out root/seat-registry.signed.json
mv root/seat-registry.signed.json root/seat-registry.json
ch root sign-bundle --store file --path /secure/offline/root-key.enc \
  --document root/standing-grants.json --out root/standing-grants.bundle
```

Both commands refuse non-interactive stdin and are only for a root document
whose verifier accepts this local sidecar; the lightweight policy bundle is
cosign-specific. The registry output must be a new path; move it into place only
after the signature exists.

Record the three printed values in `root/trustees.yaml`:

- `trustees[].id`: your trustee id;
- `trustees[].key_id`: the printed `key_id`;
- `trustees[].fingerprint`: the printed `fingerprint`;
- `key_custody` and `backup`: how you actually store the envelope.

> **Keep the private key out of the repository.** Both paths write an encrypted
> private key that must live **outside** the checkout. This project's `.gitignore`
> excludes `*.pem`, `*.key`, `*.enc`, and `root/private/`. That rule only protects
> **this** repository: your own consumer repository does not inherit it. Put the
> `ch root keygen` output somewhere outside your tree (e.g. `/secure/offline/root-key.enc`,
> `$HOME`, a removable offline medium), or add your own `.gitignore` rule (`*.enc`)
> **in your repository** before generating one inside it. Never commit the envelope
> or the passphrase.

> **Which one does step 8 use?** Path A + `cosign verify-blob` is the path step 8 shows.
> If you took path B, sign with `ch root sign-doc` and verify with `ch root verify-doc`
> (or publish the `public_key` and check it with `cosign verify-blob` only if you also
> exported it in a cosign-readable form — the `public_key` printed by `keygen` is
> base64 raw bytes, not a PEM; the envelope itself has no public key).

## Step 3: create your own Apps

Adjudicator (writes verdict checks, never merges):

| Permission | Access |
|---|---|
| Checks | write |
| Contents | read |
| Metadata | read |
| Pull requests | read |

Merger (merges only, cannot write verdict checks):

| Permission | Access |
|---|---|
| Actions | read |
| Checks | read |
| Contents | write |
| Metadata | read |
| Pull requests | write |

Install both on your repository only. Record `slug`, `app_id`, `client_id`, and
`installation_id` in `root/apps.yaml`, and replace the `repositories` list with yours.
Private App keys belong in the protected environment, never in the repository.

## Step 4: set authority

Start conservative and let the wiring raise the ceiling, not the other way around:

- `authority.autonomy.current_risk_ceiling: R0`
- `authority.risk.classes.C0.requires_root: true`
- `authority.seats.root.principals`: your trustee id, not someone else's
- `authority.seats.*`: your own agents, or leave the seats unused

`default_risk` stays `C0` so an unrouted path fails closed.

## Step 5: generate verifier keys

```bash
cosign generate-key-pair --output-key-prefix /secure/ci/evidence
cosign generate-key-pair --output-key-prefix /secure/ci/permit
```

Copy only the `.pub` files into `root/trusted-evidence.pub` and
`root/trusted-permit.pub`. Upload the private keys and their passwords as secrets in the
`admission` environment (branch policy `main`, `can_admins_bypass: false`). Provision
them with your own operator session; `scripts/bootstrap.py` expects the documented
`CHANGE_HARNESS_*` names and fails on unknown entries.

## Step 6: create the trust policy from the template

**Run `ch onboard --apply` and let it write the file.** That is the stage that copies the
shipped `root/trust-policy.example.json` template to `root/trust-policy.json`, so you
only have to fill in the placeholders. You do not need a change-harness checkout: the
template ships in the package (`pip install` puts it under
`<python-prefix>/share/change-harness/root/`), so this works the same whether you
installed from PyPI or cloned the repository.

It never overwrites `root/trust-policy.json` when that file already exists, so re-running
is safe. On `--apply`, `root-scaffold` restores a deleted policy from the shipped
template; it does not leave a missing `root/trust-policy.json` absent.

```bash
ch onboard --apply --repo local/<your-repo>
```

`root/trust-policy.json` should now exist and be full of `REPLACE_WITH_*` placeholders.
If it does not, see the checklist below before falling back to copying by hand.

> **Fallback, if you must copy by hand.** The template is never written into *your* tree
> under its `.example` name, so a copy from `root/` in your own repository fails. Take
> it from wherever the package is installed:
>
> ```bash
> python -c "import sysconfig, pathlib; print(pathlib.Path(sysconfig.get_path('data')) / 'share' / 'change-harness' / 'root' / 'trust-policy.example.json')"
> ```
>
> (A source checkout is the other valid source: `<checkout>/root/trust-policy.example.json`.)

> **Lightweight layout.** A tree scaffolded with `ch bootstrap --layout lightweight` (and
> then `init_consumer_root.py --mode lightweight`) does not write `root/trust-policy.json`;
> it writes `root/lightweight-policy.json` from `root/lightweight-policy.example.json` and
> expects you to sign *that* document (step 8 signs whichever document you pass). The
> choice is `--layout` at bootstrap and `--mode` at the scaffolder — the same choice,
> spelled differently on each command — and it is independent of what blocks: a
> lightweight tree can run `ch bootstrap --mode enforce`. This step (full layout) is
> skipped there; fill the lightweight template's
> placeholders
> (`root_fingerprint`, `valid_from`, `valid_until`, `reuse.repository`, `reuse.ref`, the
> `apps.*` ids, `evidence.digest`, `permit.digest`) and sign it instead.
>
> A tree from before ADR 0032 has a `change-harness.yaml` with no `layout:` key. Neither
> `ch bootstrap` nor `ch onboard` will guess it: add `layout: full` or `layout:
> lightweight` to match the policy document your `root/` actually carries, and if the tree
> has *both* documents, decide which is signed and meant and delete the other.

Exactly four fields must change; every other key is correct as shipped:

1. `root_fingerprint`;
2. `valid_from`;
3. `valid_until`;
4. `evidence.digest` **and** `permit.digest`.

`reuse.ref` needs a change only when the consumer is *newer* than a bare-name
floor: it is a **floor, not a pin** (ADR 0030). It must name one of the audited
harness commits compiled into `scripts/check_lightweight_trust.py`, and the
verify job requires that commit to be an ancestor of the workflow commit the
job is running from. A policy signed for an older audited commit keeps working
after the harness ships a fix that does not change the audited floor; a policy
naming an unknown commit, or a commit from a side branch, fails closed.

In `root/trust-policy.json`:

- `root_fingerprint`: the fingerprint printed by the ceremony in step 2, identical to
  `trustees[].fingerprint` in `root/trustees.yaml`;
- `valid_from` / `valid_until`: the validity window you intend, as ISO-8601 UTC
  (`2026-11-22T00:00:00Z`);
- `evidence.digest` / `permit.digest`: `sha256:` plus the SHA-256 of
  `root/trusted-evidence.pub` / `root/trusted-permit.pub`. You can compute them up front;
  a wrong value is reported by the check in step 8 as failed `evidence-policy` /
  `permit-policy` and as the computed `evidence` / `permit` digests in its `ok` output.
- `constraints.max_permit_ttl_seconds`: leave at `600`. The check pins that value, so a
  different number fails closed by design.

The template is a placeholder file: committing it unchanged is safe (it is not read by
any check), but `root/trust-policy.json` must never be committed while it still carries
`REPLACE_WITH_…` text. If you run step 7 before filling `valid_from` / `valid_until`,
the check stops with a `ValueError: Invalid isoformat string:
'REPLACE_WITH_ISO8601_TIMESTAMP'` — that means the window is still a placeholder, not a
bug in the check.

## Step 7: recompute gate pins

`root/gates.lock` must describe **your** tree. `scripts/check_trust_policy.py` is
shaped for a **self-hosted** tree, meaning one that carries `root/self-hosted.json`
and the harness's own `scripts/`, `spec/admission/schemas/*` and `src/change_harness/` alongside
`root/`. It resolves every pinned file **relative to `--root-dir`**.

On a tree without `root/self-hosted.json` the code pins (`verifier-pin`,
`gate-scripts*`, `gate-workflows*`, `schema-*`) are reported as out of scope -
`"code_pins_checked": false` - instead of being compared against files your tree is
not supposed to contain. The remaining checks still run and still fail on a wrong
key or a stale fingerprint, so an `"ok": true` there means *your identity material
is consistent*, not that gate code was verified. Where the gate code lives on that
path is the gap recorded in
[`docs/design/history/lightweight-enforce.md`](../../design/history/lightweight-enforce.md).

On a self-hosted tree, run it and read the computed values from its output:

```bash
python3 scripts/check_trust_policy.py \
  --root-dir . \
  --policy root/trust-policy.json \
  --gates root/gates.lock \
  --trustees root/trustees.yaml \
  --evidence-pub root/trusted-evidence.pub \
  --permit-pub root/trusted-permit.pub
```

Copy the reported `gate_scripts` and `gate_workflows` values into
`root/gates.lock`. The checker does not print `verifier_digest` or the `schema-*`
digests; take those from `root/gates.lock`/compute them explicitly and record them
together with your evidence and permit public-key digests. It fails until every
value matches; that failure is the check working.

`verifier_digest` pins `src/change_harness/verification/verify.py` in the tree the gate runs from.
On the lightweight path the gate runs from the reusable workflow's `.change-harness-runtime/`
checkout, not from your repository, so this pin is the harness's, not yours: take it
from the pinned reusable workflow rather than computing it against your own tree.

`digest mismatch` for the evidence or permit key means the digest in
`root/trust-policy.json` is stale: copy the reported `evidence` / `permit` values back
into the policy (step 6) and re-run. A *placeholder* digest cannot be repaired that
way: a failed `evidence-policy` / `permit-policy` pair with `sha256:REPLACE_WITH_...`
still in the file means step 6 was skipped.

## Step 8: sign the trust policy

`root/trust-policy.json` must carry your root fingerprint and your verifier key digests.
Sign it with your offline root key:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ceremony/root_sign_policy.ps1 `
  -Repo . `
  -RootKey <path to the encrypted root key from step 2>
```

Both PowerShell scripts take parameters instead of assuming a machine layout:

| Parameter | Default | Meaning |
|---|---|---|
| `-Repo` | current directory | checkout of your repository |
| `-KeyOut` (ceremony only) | `$HOME\change-harness-root.pem` | where the encrypted private key is written; must be outside the repository |
| `-RootKey` (signing only) | `$HOME\change-harness-root.pem` | the encrypted private key to sign with |
| `-Cosign` | `cosign` on `PATH` | cosign executable |

Pass `-Cosign` explicitly if `cosign` is not on `PATH`.

Verify before pushing:

```bash
cosign verify-blob --key root/trustees.public.pem \
  --bundle root/trust-policy.bundle --insecure-ignore-tlog=true root/trust-policy.json
```

## Step 9: rulesets and environment

- Required checks: `change-harness/verdict`; add `test` only if your repository uses it. Bind the verdict to the adjudicator App ID (`integration_id` in the ruleset, not only the context name) and record the same non-secret `app.app_id` in `change-harness.yaml`; a context-only check is not App-bound. Onboarding does not create a bypass actor; configure the root principal separately.
- Required linear history; block force-push and branch deletion.
- Bypass actor: your root principal only.
- `delete_branch_on_merge: true`.
- Environment `admission`: branch policy `main` only, admin bypass disabled, and the ten
  `CHANGE_HARNESS_*` secrets.
- Repository-scoped copies of those secrets: none.

## The risk-policy overlay: which policy your `extends` names

`root/trust-policy.json` (step 6) is about *authority*: who may approve. Which
paths of **your** repository land in which risk class is the other input, the
`risk_policy` the reusable workflows take (`change-harness-enforce.yml`,
`change-harness-pr.yml`). It is a policy overlay:

```json
{
  "schema": "change-harness/policy-overlay/v0.1",
  "profile": "<your-project>",
  "extends": "universal",
  "demotions": [],
  "risk_overrides": {
    "src/**": "R2",
    "tests/**": "R1"
  }
}
```

`scripts/consumer_init.py` writes the first version of this file as
`policies/consumer.policy.json`; `ch onboard --apply` does not write it. Commit it and pass its path as
`risk_policy`.

**Extend `universal`, never `change-harness`.** A bare `extends` name resolves
against the overlay's directory, the working directory and the harness package's
built-in policies, as `<name>.policy.json`:

| Name | What it is | For |
|---|---|---|
| `universal` | The floor: the C0 paths whose weakening would let a verdict be forged (`root/**`, `gate/**`, `spec/**`, the permit, admission, verify, signature, receipt, attestation, policy, registry and merge-queue modules). Additive: an overlay cannot remove or demote its C0 entries. | Consumers |
| `default` | An adopter-oriented tiering (`src/**` R2, `tests/**` R1, `deploy/**` R3, agent configuration and build files C0). | A source of paths to copy into your overlay |
| `change-harness` | This repository's **own** self-restraint. | The harness only |

Extending `change-harness` from a consumer repository inherits the harness's
opinion about its own tree: `.kilo/settings.json` and `Makefile`, which the floor
leaves at C0, classify **R2** there (#353, #573).

**`default_risk` is `C0`; an overlay cannot lower it.** Any path you do not name
is the strictest class. Name the paths you own under `risk_overrides`; `c0` is
additive, so a pattern there makes paths C0. A value that would take a path below
what the floor allows is **held, not applied**: an overlay that writes
`"default_risk": "R0"` or `"root/**": "R0"` loads without an error, and the merged
policy still reports `C0` for every one of those paths. Check a file without a
workflow:

```bash
PYTHONPATH=<checkout>/src python3 -c "from change_harness.policy import load_policy, classify; print(classify(['src/x.py', 'Makefile'], load_policy('policies/consumer.policy.json')))"
```

To change this file without hand-editing it, use
[`ch policy calibrate`](../policy-calibration.md): it accepts a JSON plan
(`profile`, `risk_overrides`, `demotions`), previews representative paths, and
writes `policies/consumer.policy.json` only with `--write`.

**Pass `risk_policy` every time.** When a caller passes none, the reusable
workflows now fall back to `universal.policy.json` (#573), with the R2
result above for agent configuration and build files.

Authority is not a workflow input: `root/trust-policy.json` or
`root/lightweight-policy.json`, `root/gates.lock` and the seat registry are read
from *your* checkout so their digests can be bound into every permit.

## Acceptance checklist

- [ ] `python3 scripts/check_trust_policy.py --root-dir . ...` exits 0. On a
  **self-hosted** deployment (a tree carrying `root/self-hosted.json`) that includes
  the code pins: `GATE_SCRIPT_FILES`, `spec/admission/schemas/*` and
  `src/change_harness/verification/verify.py` are resolved under `--root-dir`. On an ordinary
  consumer tree the output carries `"code_pins_checked": false` and only the identity
  checks run (see step 7) - read it as "my keys and fingerprint agree", not as
  "gate code verified" (one more reason to read
  [`docs/design/history/lightweight-enforce.md`](../../design/history/lightweight-enforce.md)).
- [ ] `python3 scripts/doctor.py` reports `PASS` with no failures.
- [ ] A canary R0 documentation pull request merges through the gate.
- [ ] The ledger records `CONSUMED` then `MERGED` for that request.
- [ ] `git grep -n "c6:6f:23:29"` finds nothing (no factory fingerprint).
- [ ] `git grep -n "5871655\|5875157\|ralf003"` finds nothing (no factory App or trustee).
- [ ] `root/self-hosted.json` is absent.

## Common failures

| Symptom | Cause |
|---|---|
| `root-fingerprint` check fails | `trust-policy.json` and `trustees.yaml` disagree; re-sign after editing |
| `evidence-policy` / `permit-policy` fails | trust policy digest does not match the committed `.pub` files |
| `gate-scripts` / `gate-workflows` fails | pins were copied from another tree; recompute (step 7) |
| `root_fingerprint` in the policy is still `REPLACE_WITH_ROOT_FINGERPRINT` (or the evidence/permit digest is `sha256:REPLACE_WITH_COMPUTED_DIGEST`) | step 6 was skipped or only half-filled; copy `root/trust-policy.example.json` and replace every placeholder before running the check |
| `unknown secret source entry` | stray key files in the secret directory; only the ten documented names are accepted |
| verdict check `action_required` | signatures verified but the permit was not consumed |

## Related

- [ADR 0007: The root of trust belongs to each deployment](../../adr/0007-root-is-per-deployment.md)
- [Root key ceremony (T0)](../root/root-ceremony.md)
- [Operations runbooks](../README.md)

## `ch onboard`: the mechanical half of the new-adopter path

Status: active (2026-11-30). `ch onboard` automates the mechanical part of the
root path and reports what is still open; it does not finish the path. It runs
five staged probes in a fixed order, is re-entrant (a re-run is a no-op), and
plans by default. It does **not** replace `ch bootstrap` (wiring the workflows),
the GitHub App creation/copy step, the offline root ceremony, or `ch root sign`
-- it scaffolds and audits around them, then hands those steps back to you.

```bash
ch onboard            # plan: print each stage, the files it would write, and what is still open
ch onboard --apply    # write the scaffold and the placeholder profile
ch onboard            # again: every writing stage reports satisfied
```

### Which tree `--repo` names

`ch onboard` and `ch doctor` accept the **same** `--repo` argument with the
same two meanings:

| `--repo` value | The tree touched |
|---|---|
| an existing directory | **That directory**, and only that directory. It is the root; nothing is searched upward from it. |
| a missing path (contains a separator and is not an `owner/name`) | Error (`rc=2`), `--repo '<value>' does not exist`. No tree is touched. |
| `owner/name` | That repository; the tree is the cwd (or its nearest marked ancestor). |
| omitted | The cwd, or its nearest ancestor carrying `.git` or `change-harness.yaml`. |

An explicit directory is an instruction about which tree to touch, so it is
never widened to an ancestor: pointing `--repo` at a vendored directory inside
your own checkout scaffolds *that directory* and leaves your checkout
byte-identical. A directory does **not** need `.git` or `change-harness.yaml`
to be accepted as a root (an explicit root needs no marker); a missing marker
only means the repository name cannot be read from the tree, so it falls back
to `local/<dirname>` with a loud warning (see below). Pointing `--repo` at an
existing non-directory path is an error, not a slug; so is pointing it at a
path that does not exist. A value is read as a path only when it carries a
separator and is not already a valid `owner/name`, which is decided from the
argument as typed -- never from the platform's resolved absolute path, so a
missing path fails the same way on Linux and Windows.

**Contract note (the `local/<dirname>` fallback).** When a directory `--repo`
tree has no `change-harness.yaml` and no GitHub-ish git remote, the repository
name is a placeholder and the command still succeeds (`rc=0`) with a
`repository not inferable` warning on stderr. This is deliberate -- a freshly
`git init`-ed tree must be onboardable without a remote -- but it is a reversal
of the earlier behaviour (which failed, `rc=2`, when no name could be inferred).
Set `repo: owner/name` in `change-harness.yaml` to silence the warning.

For each stage it probes the tree first and reports the outcome:

| Stage | What it does | Writes? |
|---|---|---|
| `root-scaffold` | Copies every `root/*.example.*` to its live name when none exist, plus the layout's policy template the scaffolder itself skips (`root/trust-policy.example.json` → `root/trust-policy.json` on the full layout, `root/lightweight-policy.example.json` → `root/lightweight-policy.json` on the lightweight one) so step 6 has a file to fill. This stage reads its templates from a change-harness checkout; it needs that checkout and `init_consumer_root.py` on the path (see Step 1). | `--apply` only |
| `profile` | Writes `profiles/change-harness.json` (placeholder commands) when absent. | `--apply` only |
| `placeholders` | Lists every `REPLACE_WITH_...` token still open **in the files a fresh scaffold owns**, counted once per file: a token repeated inside one file is reported once there, and files are then added together without deduplicating across them. Three numbers describe the same pristine tree and all are right: `placeholders` says **22** (the four per-file counts summed: `apps.yaml` 4, `authority.yaml` 10, `trustees.yaml` 3, `lightweight-policy.json` 5 — deduplicating across files instead gives **21**, because `REPLACE_WITH_YYYY-MM-DD` is in both `apps.yaml` and `authority.yaml`), the top-level `open` list holds **24** (22 + the two placeholder profile command tokens in `profiles/change-harness.json`), and `grep -rn REPLACE_WITH_ root/` counts **26 occurrences**. The four repeats that file-level counting collapses are `REPLACE_WITH_YOUR_CLIENT_ID` and `REPLACE_WITH_ISO8601_TIMESTAMP` plus `sha256:REPLACE_WITH_COMPUTED_DIGEST` and `REPLACE_WITH_YYYY-MM-DD`, which appears three times across two files. Use the stage number when asking "how much `root/` work is left"; use the top-level `open` list when asking "how many values do I invent in total". | never |
| `policy-bundle` | Says whether `root/trust-policy.json` (or the lightweight policy) has a sidecar bundle. | never |
| `readiness` | Runs the local layer of `ch doctor` off the network. | never |

The command only sequences the offline-scaffolding and audit half of the
runbook. It does **not** wire the workflows, create GitHub Apps, run the root
ceremony, or sign the policy -- those remain the adopter's own steps. It also
has no `ch status`, `ch app`, or `ch secrets` subcommands; the only command it
is a helper for is the onboard walk itself.

Exit codes: `0` when no stage failed, `1` when a stage failed (including a
readiness `FAIL`), and `2` when the tree cannot be onboarded -- which is what
`root/self-hosted.json` means: this project's own repository is a deployment
instance, not a consumer, and `ch onboard` refuses to modify it. Exit `2` is
also returned when `--repo` names an existing non-directory path, or when the
repository cannot be resolved to an `owner/name` at all (no directory root
was named and no name was inferable).

What it deliberately does **not** do:

- generate, read, or write any private key;
- run the offline root ceremony, record the fingerprint, or sign anything
  (that stays `scripts/ceremony/root_ceremony.ps1`, then `ch root sign`);
- create GitHub Apps or invent their ids (the ids are yours to copy over);
- reach GitHub. A token is not needed and not used; the remote readiness layer
  is skipped rather than reported as passed.

The open-placeholder list is the answer to "what is left before `ch doctor`
passes": fill those, run the ceremony, sign the policy, commit the bundle, and
re-run `ch onboard` until only `satisfied` stages remain and the
open-placeholder list is empty.
