# Page audit: docs/user-guide.md

Base: `74b3f6244283726798a613248e4259de9bccce66` (current main)
Lifecycle: current (task-oriented operator guide; some target prerequisites)
Audit state: code-verified
Doc reader: page-first audit (this pass)
Code verifier: page-first audit (same pass; CLI/parser and policy probes)

Verification basis: read the page, the `ch` CLI parser/dispatch
(`src/change_harness/cli/main.py`), bootstrap/scaffold code
(`scripts/consumer_init.py`, `scripts/init_consumer_root.py`), demo, doctor,
protection, local UI/server, reviewer, root, pin, and policy modules; probed
`classify()` on representative paths. No repository or GitHub setting was
changed.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | All commands start with `ch`; Python 3.12+; install from source with `pip install -e .`, then `ch --help`/`ch version`; runtime uses only the Python standard library. (L17, L61-74) | install/runtime | current | `pyproject.toml:7,10,35` (`requires-python >=3.12`, no runtime dependencies); `ch version` parser at `src/change_harness/cli/main.py:3104`; `ch --help` top-level parser. | verified | The "all commands start with `ch`" sentence is loose: the guide itself shows `git`, `pip`, `python`, `grep`, `export`, and the scaffold script. |
| C02 | Official releases provide native packages: Windows portable ZIP and Linux deb/rpm with an embedded runtime; Windows ZIP runs without admin; Linux installs via `dpkg -i`/`rpm -i` and provides a localhost-bound system service. (L84-91) | packaging | current | The v0.1.0.dev0 GitHub release has `change-harness-0.1.0.dev0-windows-x64.zip`, `.deb`, and `.rpm` assets (`gh release view`); `tests/package/` and `deploy/native/README.md` cover the packaging. Release channels still calls native CLI a preview/experimental, not a stable production claim (`docs/operations/release-channels.md:31-33`). | verified | "Official release" here should be read as the experimental v0.1 preview; no stable v0.1/v0.2 release exists. |
| C03 | `ch demo` runs an unkeyed local demo in a temporary directory, generates an example policy, does not network, and does not read keys. (L93-101) | command/behavior | current | `src/change_harness/demo.py:1-10,47` (temp dir; writes only a secret-free overlay/reviewer plan; no keys/App IDs/registry signatures); demo parser at `cli/main.py:2622`. | verified | — |
| C04 | `ch bootstrap` generates thin workflow callers, config, verification-profile scaffold, and ownership files; does not access the network, change GitHub settings, or touch key material; `--dry-run` previews; defaults are shadow/R0/lightweight; `--mode enforce --ref <verified>`; `--force` overwrites. (L103-129) | command/behavior | current | `scripts/consumer_init.py:1-18` (no GitHub/key/settings, thin callers); defaults `DEFAULT_LAYOUT = "lightweight"` (`:42`), parser `--mode` shadow default (`:2331`) and `--autonomy` R0 default (`:2350`); CLI parser flags at `cli/main.py:2083-2130`. | verified | — |
| C05 | Root scaffold: the bootstrap output gives a layout-specific scaffold command; default lightweight writes `root/lightweight-policy.json`, no version lock; `--mode full` writes the full layout; placeholders are `REPLACE_WITH_...`; no keys/signatures are generated. (L133-144) | command/path | current | `scripts/init_consumer_root.py:10-20,42-53,288-289,709-713`; lightweight template set `:49-54`; full set `:40-47`; `--mode` choices `full/lightweight`; no signing/key generation. | verified | The scaffold script uses `--mode`, while `ch bootstrap` uses `--layout`; the guide uses the scaffold command, so `--mode full` is correct in context. |
| C06 | Root key commands: `ch root keygen --store file --path <outside repo>/root-key.enc`, `ch root sign-doc --document ... --out ...`, `ch root verify-doc --public-key ... --document ... --signature ...`; passphrase via `CHANGE_HARNESS_ROOT_PASSPHRASE`; `.enc` stays outside the repo; PyNaCl via `.[bootstrap]`. (L159-181) | command/security | current | Parser `root keygen` / `sign-doc` / `verify-doc` and shared store/passphrase args (`cli/main.py:2860-2970`); `pyproject.toml:38-39` defines `bootstrap = ["PyNaCl>=1.5"]`; `root_sign.py`/`root_custody.py` implement the local path. | verified | The cosign/Node ceremony is a separate documented path; the pure-Python path is as shown. |
| C07 | `ch policy calibrate --plan <plan>` previews; `--write` writes the overlay; the command does not read private keys or sign. (L183-192) | command/behavior | current | Parser `policy calibrate` requires `--plan`, has `--out` default and `--write` (`cli/main.py:2639-2684`); calibration module validates only. | verified | — |
| C08 | `ch doctor` is read-only; local layer checks config/root/template/repo without a token; remote layer checks GitHub environment/branch policy/secret names and is `SKIP` (not pass) without a token; `--json` supported. (L203-214) | command/behavior | current | `scripts/doctor.py:9-18,82-90,627-710,765-773` (remote layer SKIP without token, never PASS); CLI `doctor` parser `--environment`, `--profile`, `--token-env`, `--json` (`cli/main.py:2150-2162`). | verified | — |
| C09 | "After the gate is working, it can currently auto-merge R0 changes, mainly documentation changes, test code, and dependency updates with provenance." (L233-237) | authority/classification | current | **Contradicted by the shipped policy.** `classify(["docs/guide.md"])` → R0, but `classify(["tests/unit/test_x.py"])` → R1 and `classify(["uv.lock"])` → R2; `policies/default.policy.json:230,299` sets `test_risk: R1` and `dependency_risk: C0`; `root/authority.yaml:19-24` keeps the live deployment at R0-only preview. | contradicted | Tests and dependency updates are not R0 and are not auto-merged in the current preview. This paragraph is stale. |
| C10 | R1+ prerequisites: R1 one registered reviewer + evidence; R2 two reviewers in different seats; R3 two independent reviewers + root-signed standing grant; C0 always root approval and never auto-merged. (L289-296) | authority/quorum | current/target | `src/change_harness/review/reviewer_config.py:308-317` (`RISK_FLOORS` R1=1, R2=2, R3=2, C0=3; `ROOT_REQUIRED_RISKS` R3/C0); `review/r3_seats.py:45-50` (R2 2-of-2, R3 2-of-3, C0 3-of-3 + root); `cli/main.py:2172-2180` (three seats). | verified | R3 standing grant/live registry is target; the guide correctly says R1+ is not auto-released until prerequisites exist (L291). |
| C11 | `ch reviewer setup` and `ch reviewer status` manage/view the three seats, key ids, and independence. (L298-303) | command | current | `reviewer status` exists, but `reviewer setup` requires `--plan PATH` (`cli/main.py:2230-2248`); running `ch reviewer setup` without `--plan` returns "the following arguments are required: --plan". | contradicted | The guide's command block is not runnable as shown; add `--plan <reviewer-plan.json>` (or use `status` first). |
| C12 | `ch protection status` reads the snapshot (supports `--json`); `ch protection refresh` observes local/remote, writes a snapshot with a default 24-hour validity, uses `--token-env` for a read-only token, and neither modifies GitHub nor authorizes a merge. (L250-265) | command/behavior | current | Parser `protection status/refresh` (`cli/main.py:2714-2738`); `refresh` default `max_age_hours=24`, `token_env="GITHUB_TOKEN"`; `src/change_harness/cli/protection.py:291-343`; local UI/console docs confirm read-only. | verified | — |
| C13 | `ch ui` starts a read-only local console on loopback, does not read a GitHub token, does not create Apps/keys/root keys, supports `--no-open`; `ch server --check` validates config without binding, `ch server` defaults to `127.0.0.1:8765`, and the control plane is single-tenant/read-only with the ledger as authority. (L252-256, L279-287) | command/behavior | current | `ui` parser `--repo/--root/--port/--no-open` (`cli/main.py:2742-2790`); `_run_ui` sets `open_browser=not args.no_open` (`:605`); `server` parser defaults `127.0.0.1:8765` and `--check` (`:2791-2810`); `_run_server_check` returns without binding (`:623-710`); `local_ui/api.py:5,335` says no token. | verified | The standalone `control_plane.__main__` image entrypoint defaults `0.0.0.0`, but the guide documents `ch server`, whose CLI default is 127.0.0.1. |
| C14 | `ch pin apply` applies a reviewed pin record; anything outside the record is refused. (L310) | command/authority | current | `pin apply` exists but requires `--root`, `--record`, and `--actor` (`cli/main.py:3111-3134`); `src/change_harness/root/pin.py` refuses unlisted targets. | verified | The guide's one-line reference is not a runnable command; add the required arguments or point to the pin runbook. |
| C15 | Emergency stop is manual: root bypass of rules, disabling Apps, rotating keys; automatic freeze is still in design. (L312) | status/procedure | current | No automatic freeze implementation; root lifecycle/freeze is target (ADR 0046 Proposed; `docs/design/authority/root-manifest-lifecycle.md` target). | verified | Target/design statement is correctly labeled; manual steps depend on the deployment's live root/App access. |

## Findings

- `C09` is the main contradiction. The guide tells operators the gate currently
  auto-merges documentation, test code, and dependency updates at R0. The
  shipped universal policy classifies `tests/**` as R1 and dependency lockfiles
  as R2 (`policies/change-harness.policy.json`), while the default consumer
  policy sets `test_risk: R1` and `dependency_risk: C0`
  (`policies/default.policy.json:230,299`). The live deployment is R0-only
  preview (`root/authority.yaml:19-24`), so tests/dependency updates are not
  auto-merged. Only documentation changes are R0 in the probe.
- `C11` is a concrete command error: `ch reviewer setup` requires `--plan`
  (`cli/main.py:2243-2248`). The guide's bare `ch reviewer setup` exits with a
  usage error. `ch reviewer status` is valid.
- `C14` is an incomplete command reference: `ch pin apply` requires
  `--root`, `--record`, and `--actor`. The guide's authority claim ("only the
  record is applied") is true; the command as written is not runnable.
- `C02` is accurate for the experimental v0.1.0.dev0 assets but should not be
  read as a stable release claim; release channels still calls native CLI a
  preview. The page's own target/status links make the boundary partly clear.
- `C01`'s "all commands start with `ch`" is hyperbole: the guide itself uses
  `git`, `pip`, `python`, `grep`, `export`, and the scaffold script. It is not a
  load-bearing claim.
- `C13` is accurate for `ch server`; do not generalize the 127.0.0.1 default to
  the standalone control-plane image entrypoint, which defaults to `0.0.0.0`.

## Proposed disposition

- `drift_type`: `sync-drift` for C09 (risk tiers/auto-merge), C11 (reviewer
  setup command), and C14 (pin apply args); `none` for the rest.
- `design_disposition`: `update-doc` — correct the R0 auto-merge paragraph to
  "docs at R0; tests at R1; dependency updates at R2/C0 per policy, not
  auto-merged in the R0 preview", add the required `--plan` to reviewer setup,
  and show the required `pin apply` arguments or link the pin runbook.
- `repair_target`: doc.
- `owner_decision`: no for the doc corrections; yes if the intended product
  behavior is to auto-merge tests/dependencies at R0 (that would require a
  policy/authority change, not a doc edit).
- Next action: correct L235, L301, and L310; re-check the guide after the next
  policy/version change.

---

## Coverage-2 supplement (2026-12-13)

Two additional current-command probes found defects not covered by the 15 claims
above. They are findings, not separate claims, so the page stays within the
8-15 claim budget.

- **Bootstrap mode upgrade (L123-129).** The guide shows
  `ch bootstrap --mode enforce --ref <ref>` as the next step after a bootstrap.
  `scripts/consumer_init.py:1768-1782` skips every existing file that differs
  unless `--force` is passed. In a temporary checkout, a second run with
  `--mode enforce --ref v0.1.0.dev0` reported `0 create, 0 update, 5 skip, 6
  unchanged`; `change-harness.yaml` remained `mode: shadow` with the old ref.
  The command does not change mode/ref without `--force`; the guide must add
  `--force` or state that the second run only previews/skips.
- **`ch why` example (L243-248).** The example passes `<变更路径>` as the first
  positional. `cli/main.py:1748-1764` passes that value to `explain_decision`
  as a **change id**; `cli/audit.py:274-295` treats it as an id, and
  `_collect_paths` (`:134-159`) requires `--path` or `--repo/--base/--head`.
  Running the shown form with a file path returned `INVALID_INPUT: no changed
  paths`, exit 2. Use a change id plus `--path`, or a repo/base/head diff.

These do not change the proposed disposition: `update-doc` / `doc`, with no
owner decision. Add them to the same L235/L301/L310 repair batch, and fix the
`ch why` example.

## Dependencies (coverage-2 supplement)

- `pyproject.toml`, `scripts/consumer_init.py`, `scripts/init_consumer_root.py`,
  `scripts/doctor.py`, `src/change_harness/cli/main.py`,
  `src/change_harness/cli/audit.py`, `src/change_harness/demo.py`,
  `src/change_harness/hosts/protection.py`, and the shipped policies all exist.
- The command syntax is enforced by argparse; the guide's examples are not
  validated by docs tooling, which is why the bare `reviewer setup`, path-as-id
  `why`, and no-`--force` bootstrap examples survived.

## Repair applied 2026-12-13T03:15Z

Doc-only repair applied: C09 now limits the R0 auto-merge claim to documentation
and names tests (R1) and dependency updates (R2/C0) as requiring their own
review/root path; C11 adds `--plan` to `ch reviewer setup`; C14 shows the
required `ch pin apply --root/--record/--actor` arguments. Coverage-2 fixes add
`--force` for a mode/ref upgrade and change the `ch why` example to a change ID
plus `--path`. No source, design, or ledger change.
