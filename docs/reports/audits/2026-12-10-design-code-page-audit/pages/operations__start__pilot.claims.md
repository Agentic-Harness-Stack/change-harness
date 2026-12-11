# Page audit: docs/operations/start/pilot.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current
Audit state: claims-extracted
Doc reader: kilo (batch3-doc-3)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: runnable today for R0-only containment. R1+ stays blocked until the consumer signs its own seat registry and issues its first standing grant." L3-4 | status | current | candidate: pilot flow, root registry/grants | pending | - |
| C2 | "The root belongs to the consumer (ADR 0007). Nothing here inherits this project's keys, App ids, or gate pins." L6-7 | authority | current | candidate: `docs/adr/0007-root-is-per-deployment.md`, `scripts/init_consumer_root.py` | pending | - |
| C3 | "`python3 /path/to/change-harness/scripts/init_consumer_root.py --out /path/to/your-repo`" L14 | command/path | current | candidate: `scripts/init_consumer_root.py` | pending | - |
| C4 | "It writes placeholder `root/` files only: trustees, apps, authority, gate pins, seat-registry example, standing-grant example." L17-18 | behavior/paths | current | candidate: `scripts/init_consumer_root.py` | pending | - |
| C5 | "It refuses a tree that already carries `root/self-hosted.json`." L19 | behavior | current | candidate: `scripts/init_consumer_root.py` | pending | - |
| C6 | "`grep -rn REPLACE_WITH_ root/` must return nothing." L23 | command/behavior | current | candidate: `root/` placeholders | pending | - |
| C7 | "`root/trustees.yaml`: your trustee id, key id, public key, custody, backup." ... "`root/authority.yaml`: your root principal and seats; keep `autonomy.current_risk_ceiling: R0` and `default_risk: C0`" ... "`root/gates.lock`: schema digests, verifier digest, gate script and workflow digests for your tree, and your evidence/permit public key digests." L25-30 | path/schema/fields | current | candidate: `root/` templates, `scripts/init_consumer_root.py` | pending | - |
| C8 | "`powershell -File scripts/ceremony/root_ceremony.ps1` creates your root key pair." ... "Commit only `root/trustees.public.pem`." ... "`cosign generate-key-pair` twice for evidence and permit; commit only the `.pub` files." ... "`powershell -File scripts/ceremony/root_sign_policy.ps1`" ... verify with `cosign verify-blob --key root/trustees.public.pem --bundle root/trust-policy.bundle --insecure-ignore-tlog=true root/trust-policy.json` L36-42 | command/order/paths | current | candidate: `scripts/ceremony/`, `root/` | pending | - |
| C9 | "Environment `admission`: branch policy `main` only, admin bypass disabled." L46 | permissions | current | candidate: consumer-apply/admission environment | pending | - |
| C10 | "Upload the ten `CHANGE_HARNESS_*` secrets there, not at repository scope." L47 | count/permissions | current | candidate: `admission` environment, doctor secret checks | pending | - |
| C11 | "Create the adjudicator App (checks write; contents, metadata, pull requests read) and the merger App (contents and pull requests write; checks and actions read). Record both in `root/apps.yaml`." L48-50 | permissions/schema | current | candidate: `root/apps.yaml` template, app manifests | pending | - |
| C12 | "Required checks: `test` and `<your-adjudicator-slug>/verdict`." ... "Require a pull request, linear history; block force-push and deletion." ... "Bypass actor: your root principal only." ... "Enable delete-branch-on-merge." L54-58 | permissions/behavior | current | candidate: ruleset setup, gate workflows | pending | - |
| C13 | "`python3 /path/to/change-harness/scripts/pilot_preflight.py --repo /path/to/your-repo \| tee preflight.json`" L63 | command/path | current | candidate: `scripts/pilot_preflight.py` | pending | - |
| C14 | "Exit 0 means root files exist, no placeholders remain, the tree is not a self-hosting instance, the trust policy and gate pins match, and the doctor's root checks pass. Exit 1 lists what is wrong; exit 2 means the path is not a directory. It writes nothing and reads no private key." L66-69 | behavior/exit | current | candidate: `scripts/pilot_preflight.py` | pending | - |
| C15 | "Expect an `evidence` run, then a `verdict` run whose App check is `success`." ... "The merger App merges it; the ledger records `CONSUMED` then `MERGED`." L73-76 | order/timing/schema | current | candidate: gate workflows, ledger | pending | - |
| C16 | "`pilot_preflight.py` exits 0." ... "`doctor.py` reports no failures." ... "Two consecutive docs-only pull requests merge without a human merge click." ... "`git grep -n \"5871655\\|5875157\\|ralf003\\|Agentic-Harness-Stack\"` finds nothing." ... "`root/self-hosted.json` is absent." L80-84 | behavior/command | current | candidate: `scripts/pilot_preflight.py`, `scripts/doctor.py`, tree contents | pending | - |
| C17 | "R1 and above need a root-signed seat registry, one key per reviewing agent in its own environment, and a standing grant. Until then a non-R0 change fails closed at admission." L88-90 | status/authority | current | candidate: seat registry, grants, admission policy | pending | - |

## Scope notes

- Whole page is a current R0-only pilot runbook; R1+ is a current blocked state, not a target workflow.
- C7-C12 are the placeholder/root document, environment, App permission, and ruleset contract; C13-C14 are preflight command and exit semantics; C15-C16 are canary order and acceptance.
- No code verification performed; evidence column lists candidate surfaces only.
