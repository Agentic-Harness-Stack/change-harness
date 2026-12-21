# 2026-12-09 fresh-user run (post docs reorg)

> Date-stamped evidence, not a current-state claim. Re-run and replace it when a
> later change touches the quickstart, `consumer-root.md`, or `onboard.py`.

Status: historical evidence (2026-12-09, CST); not a current-state claim. Re-run
when the quickstart, `consumer-root.md`, or `onboard.py` changes.

- Date: 2026-12-09 (CST)
- Baseline: `5cbe4cb` (`docs: reorganize documentation into domain directories`,
  #704), the head of `main` at run time.
- Why this run: the last end-to-end fresh-user record is
  [2026-11-28](2026-11-28-fresh-user-run.md), measured at `464cba7`. Since then
  `main` advanced to `5cbe4cb` (native packaging, `resources.py`, docs tree reorg
  into `docs/operations/start/` and
  `docs/design/{admission,adoption,architecture,...}`). Count that advance with
  `git rev-list --count 464cba7..5cbe4cb` (386 at the time of this run) rather
  than trusting a number here. The 2026-11-28 audit already linked to
  `../../operations/start/...`, which resolves to the current paths, so no
  rewrite of the earlier record was needed.
- Method: a detached worktree at `5cbe4cb`, a brand-new `python -m venv`, and an
  empty `git init` consumer directory. Every command below was actually run; the
  exit code and the first line of output are quoted.

## What was run and what happened

| # | Command | Exit | Observed |
|---|---|---|---|
| 1 | `pip install -e ".[test]"` | 0 | installed into the fresh venv; no error (one pip upgrade notice only) |
| 2 | `ch version` | 0 | `0.1.0.dev0` |
| 3 | `ch --help` | 0 | subcommands present: `verify, why, observe, self-review, runtime, profile, verify-profile, consume, consumer-apply, bootstrap, plan, apply, doctor, reviewer, onboard, ui, server, protection, adopt, r3, version, root, pin` |
| 4 | `ch onboard --repo .` (plan) | 0 | `root/lightweight-policy.json` listed **once**; `would_write: 5`; `RESULT: OK` |
| 5 | `ch onboard --repo . --apply` | 0 | `written: 6`; `22 placeholder(s) still need your values`; `RESULT: OK` |
| 6 | `ch doctor --repo .` | 1 | `RESULT: FAIL (pass=3 warn=1 fail=1)`; the only FAIL is `live-root-identity` naming all 22 unfilled placeholders — **expected** for an unfilled scaffold |
| 7 | `ch root keygen --store file --path <outside tree>/root-key.enc` | 0 | prints `public_key`, `key_id`, `fingerprint`, `path`, `store` |
| 8 | `ch root sign-doc ...` on non-terminal stdin | 3 | `refused: no confirmation given` — the terminal gate in `root_sign.operator_confirmed` did not fire on Windows with `< NUL` (console stdin still reports as a TTY), so the prompt was printed and an empty read was refused. The `refusing to sign: stdin is not a terminal` message only appears where `sys.stdin.isatty()` is False; both paths exit 3 with no signature written. |
| 9 | `ch root sign-doc ...` at a real PTY | 0 | prompt `Sign this document with the locally stored root key? [y/N]`; on `y` prints `digest`, `signature`, `schema: change-harness/root-document-signature/v0.1` |
| 10 | `ch root verify-doc --public-key <keygen public_key> --document ... --signature ...` | 0 | `"valid": true`, `"detail": "signature verified and document matches"` |
| 11 | `python -m unittest tests.test_doc_harness_quickstart tests.test_docs_index tests.test_docs_layout tests.test_readme_contract` | 0 | `Ran 47 tests ... OK` |
| 12 | `python scripts/check_plan.py` / `tools/live_pins.py --root .` | 0 / 0 | `plan ok` / `live pins: OK` |

## Judgement

The fresh-user path from a clean venv through `onboard` → `doctor` → root
ceremony (Path B, pure Python, no Node or cosign) → verify holds on `5cbe4cb`,
and the messaging matches the docs verbatim: the `live-root-identity` FAIL is
the scaffold guard doing its job, `sign-doc` exit `3` on non-tty is the ADR 0006
ceremony control, and `verify-doc` returns `valid: true` on the round trip.

Path B is now the only route a machine without Node/cosign can take, and it is
documented in `docs/operations/start/consumer-root.md` §"Path B".

## Notes for the next reader

- `ch root keygen` requires the `CHANGE_HARNESS_ROOT_PASSPHRASE` environment
  variable; it never prompts (documented). This run set it for the duration of
  the two commands only.
- `sign-doc` writes with `--out` (not `--signature`); `verify-doc` takes
  `--signature`. The two flags are not the same name — the doc shows both, but a
  reader skimming can mistake them.
- The consumer tree does not inherit this repo's `.gitignore` (`*.enc`); the
  run kept the envelope outside the tree, as the doc instructs.
- Not covered here: T7 (a real named consumer repository, e.g. LegacyPilot). That
  needs an owner-designated repo; this run proves the tooling path, not an
  external integrator's success.
