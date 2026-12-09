# Pilot: adopt Change Harness in one repository

Status: runnable today for R0-only containment. R1+ stays blocked until the
consumer signs its own seat registry and issues its first standing grant.

The root belongs to the consumer (ADR 0007). Nothing here inherits this
project's keys, App ids, or gate pins.

## 1. Scaffold

Run the tools from a Change Harness checkout; pass your repository as the target.

```bash
python3 /path/to/change-harness/scripts/init_consumer_root.py --out /path/to/your-repo
```

It writes placeholder `root/` files only: trustees, apps, authority, gate pins,
seat-registry example, standing-grant example. It refuses a tree that already
carries `root/self-hosted.json`.

## 2. Replace every placeholder

`grep -rn REPLACE_WITH_ root/` must return nothing. Fill:

- `root/trustees.yaml`: your trustee id, key id, public key, custody, backup.
- `root/apps.yaml`: your adjudicator and merger Apps, installed on your repo only.
- `root/authority.yaml`: your root principal and seats; keep
  `autonomy.current_risk_ceiling: R0` and `default_risk: C0` for the pilot.
- `root/gates.lock`: schema digests, verifier digest, gate script and workflow
  digests for your tree, and your evidence/permit public key digests.

## 3. Root ceremony and signatures

On an offline machine:

1. `powershell -File scripts/ceremony/root_ceremony.ps1` creates your root key pair.
2. Commit only `root/trustees.public.pem`.
3. `cosign generate-key-pair` twice for evidence and permit; commit only the
   `.pub` files.
4. Fill `root/trust-policy.json` with your fingerprint and the two key digests.
5. `powershell -File scripts/ceremony/root_sign_policy.ps1`, then verify:
   `cosign verify-blob --key root/trustees.public.pem --bundle root/trust-policy.bundle --insecure-ignore-tlog=true root/trust-policy.json`

## 4. Environment and Apps

- Environment `admission`: branch policy `main` only, admin bypass disabled.
- Upload the ten `CHANGE_HARNESS_*` secrets there, not at repository scope.
- Create the adjudicator App (checks write; contents, metadata, pull requests
  read) and the merger App (contents and pull requests write; checks and actions
  read). Record both in `root/apps.yaml`.

## 5. Ruleset

- Required checks: `test` and `<your-adjudicator-slug>/verdict`. Add a second
  test job on your floor Python version if you keep one.
- Require a pull request, linear history; block force-push and deletion.
- Bypass actor: your root principal only.
- Enable delete-branch-on-merge.

## 6. Preflight

```bash
python3 /path/to/change-harness/scripts/pilot_preflight.py --repo /path/to/your-repo | tee preflight.json
```

Exit 0 means root files exist, no placeholders remain, the tree is not a
self-hosting instance, the trust policy and gate pins match, and the doctor's
root checks pass. Exit 1 lists what is wrong; exit 2 means the path is not a
directory. It writes nothing and reads no private key.

## 7. Canary

1. Open a docs-only pull request.
2. Expect an `evidence` run, then a `verdict` run whose App check is `success`.
3. The merger App merges it; the ledger records `CONSUMED` then `MERGED`.
4. Open a second docs-only pull request and confirm the same path.

## Acceptance

- `pilot_preflight.py` exits 0.
- `doctor.py` reports no failures.
- Two consecutive docs-only pull requests merge without a human merge click.
- `git grep -n "5871655\|5875157\|ralf003\|Agentic-Harness-Stack"` finds nothing.
- `root/self-hosted.json` is absent.

## What stays blocked

R1 and above need a root-signed seat registry, one key per reviewing agent in
its own environment, and a standing grant. Until then a non-R0 change fails
closed at admission.
