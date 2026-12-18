# Bounded mutation audit: workspace, C0 approval, permit, roles and receipt

Status: reproducible bounded audit. This is **not** a whole-project mutation
score and it does not gate CI.

- Date: 2026-12-14
- Tool: mutmut 3.10.0, Python 3.12
- Modules:
  - `src/change_harness/local_ui/workspace.py`
  - `src/change_harness/root/c0_approval.py`
  - `src/change_harness/verification/permit.py`
  - `src/change_harness/policy/roles.py`
  - `src/change_harness/verification/receipt.py`
- Selected tests: `tests/unit/test_mutation_import_provenance.py`,
  `tests/unit/test_local_ui_workspace.py`,
  `tests/unit/test_local_ui_workspace_behavior.py`,
  `tests/unit/root/test_c0_approval.py`,
  `tests/unit/admission/test_permit.py`,
  `tests/unit/policy/test_roles.py`,
  `tests/unit/test_receipt.py`
- Production source, workflows and pins are unchanged. The C0 approval test
  file was extended for the rejection paths described below.

## Why this audit exists

The previous mutmut workspace run reported all survivors even though the
selected tests passed against the checkout. That is the classic mutation-audit
trust failure: the tests exercised the repository (or an installed wheel), not
the generated `mutants/` tree, so every mutant looked alive.

This proof closes that gap before any survivor is read:

1. mutmut copies the package and `tests/` into `mutants/` and runs pytest with
   its working directory there.
2. `tests/unit/test_mutation_import_provenance.py` asserts that all five selected
   modules are imported from the source beside the copied test file, and that
   they are inside `CHANGE_HARNESS_MUTATION_ROOT` when that variable is set. A
   checkout or installed-package import fails the guard.
3. A known-behavior mutant is killed before the survivor list is considered.

Mutation stays optional: `pyproject.toml` declares a `mutation` extra and the
focused `[tool.mutmut]` configuration. It is not part of the `test` extra and
normal tests neither import nor require mutmut.

## Commands

Use a virtual environment that has **only** mutmut; do not `pip install -e .` and
do not set `PYTHONPATH=src`, so a stray checkout import cannot masquerade as the
mutant tree.

```bash
python3.12 -m venv .mutation-venv
.mutation-venv/bin/python -m pip install "mutmut>=3.10,<4"

rm -rf mutants .mutmut-cache
CHANGE_HARNESS_MUTATION_ROOT="$PWD/mutants" \
  .mutation-venv/bin/mutmut run --max-children 8

.mutation-venv/bin/mutmut results
.mutation-venv/bin/mutmut show 'change_harness.local_ui.workspace.x__now__mutmut_9'
```

The selected tests and the mutated sources are pinned in `pyproject.toml`:

```toml
[tool.mutmut]
source_paths = ["src/change_harness"]
only_mutate = [
  "src/change_harness/local_ui/workspace.py",
  "src/change_harness/root/c0_approval.py",
  "src/change_harness/verification/permit.py",
  "src/change_harness/policy/roles.py",
  "src/change_harness/verification/receipt.py",
]
pytest_add_cli_args_test_selection = [
  "tests/unit/test_mutation_import_provenance.py",
  "tests/unit/test_local_ui_workspace.py",
  "tests/unit/test_local_ui_workspace_behavior.py",
  "tests/unit/root/test_c0_approval.py",
  "tests/unit/admission/test_permit.py",
  "tests/unit/policy/test_roles.py",
  "tests/unit/test_receipt.py",
]
```

## Proof mutant

`change_harness.local_ui.workspace.x__now__mutmut_9` changes:

```diff
-    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
+    return datetime.now(UTC).isoformat(timespec="seconds").replace("XX+00:00XX", "Z")
```

Targeted result: **killed** by `test_added_at_is_utc`. This is the same
behavior the earlier manual audit named, so the automated run is killing real
mutants before any survivor is reported.

## Results

Combined bounded run:

| Status | Count |
|---|---:|
| Generated mutants | 2819 |
| Killed | **2735** |
| Survived | **84** |
| No tests | 0 |
| Timeouts | 0 |
| Suspicious | 0 |

Per-module results:

| Module | Generated | Killed | Survived | Kill ratio |
|---|---:|---:|---:|---:|
| `local_ui/workspace.py` | 712 | 659 | 53 | 92.6% |
| `root/c0_approval.py` | 335 | 319 | 16 | 95.2% |
| `verification/permit.py` | 573 | 570 | 3 | 99.5% |
| `policy/roles.py` | 237 | 237 | 0 | 100% |
| `verification/receipt.py` | 962 | 950 | 12 | 98.8% |
| **Combined** | **2819** | **2735** | **84** | **97.0%** |

The workspace first run killed 252 / 594 with 311 survivors and 31 no-test
mutants; the behavior tests moved it to 546 / 594 with no no-test mutants. The
current workspace has newer `_remote_url`/`_display_path` code (712 mutants):
the new URL/display tests moved that extension from 151 survivors to 53. The C0
extension moved from 108 / 173 killed with 65 survivors to 169 / 173 killed.
Permit started at 447 / 553 killed with 106 survivors and finished at 550 / 553
with 3 survivors. Roles started at 173 / 237 killed with 64 survivors and
finished at 237 / 237 with no survivors. Receipt started at 610 / 962 killed
with 352 survivors and finished at 950 / 962 with 12 survivors after the exact
error/boundary matrix. All improvements are measured after the provenance guard
passed, so they are test-strength changes, not import-path artifacts.

## Survivor triage

### `local_ui/workspace.py` (53)

The 53 survivors were reviewed from the generated mutant bodies. The first 48
fall into four categories, all equivalent or unreachable on the covered paths:

- **29 default/fallback mutants** where the original and mutant are falsy in the
  same way (`None` vs `False`/`[]`/`""`) or read a key that `_load()` always
  normalizes (`repos`, `path`, `repo_id`, `workspace_id`, `preferences`).
- **12 equivalent argument/encoding mutants** (`"utf-8"` vs `"UTF-8"`, config
  inference arguments that cannot change the result once the config has a
  repository, `lstrip`/`rstrip` of path separators before an empty-part filter,
  and sanitization of `X`, which is already alphanumeric).
- **6 failure/cache-only mutants** in quarantine warning assignment when
  `Path.replace()` fails, temporary-file cleanup flags in a `finally` block that
  only runs while the file exists, and the post-update "unknown repo" branch
  that cannot be reached after a successful save.
- **1 timezone-semantics mutant** in the quarantine timestamp
  (`datetime.now(UTC)` to `datetime.now(None)`). It is the only survivor that can
  change visible output; the backup name format is unchanged and the difference
  is local-vs-UTC clock semantics on failure. It did not justify changing
  production source in this test-only change.

The five new `_remote_url` survivors are equivalent on the exercised scp form:
four `split("@")` maxsplit/rsplit/index variants differ only for a malformed
multi-`@` user-host, and `lstrip("XX/XX")` strips the same leading slash on the
covered paths. The audit does not claim all remaining mutants are proven
equivalent for every possible input, only that the bounded audit found no
actionable test gap on the exercised contracts.

### `root/c0_approval.py` (16)

Four survivors are `FileNonceStore` encoding variants in `consume` (`UTF-8` vs
`utf-8`, `encoding=None`, and default `fdopen` encoding): on the UTF-8 locale
under test they produce the same durable file content. Tests assert the 64-hex
hashed filename, `consumed\n` content, mode `0600`, nested-directory creation,
`fsync`, duplicate rejection, empty nonce rejection, and traversal-safe naming.
The other twelve (`x_verify_c0_approval__mutmut_13`, `21`, `73`, `74`, `113`,
`114`, `137`, `138`, `149`, `150`, `218`, `223`) are validation condition/message
mutants in the newly added format/registry/seat checks; they remain explicit
triage debt until an exact-message matrix and the next audit reduce them. The
module is a verifier primitive behind an explicit policy opt-in, so this audit
does not claim live admission coverage.


### `policy/roles.py` (0)

No survivors after the role validation/boundary tests. The added tests pin
exact validation messages, bool/negative counts, exact shortfall messages,
field normalization, direct `RolePlan` invariants and `Reviewer` seat
coercion. This module is provider-neutral routing only; no live admission claim
is implied.


### `verification/receipt.py` (12)

The twelve survivors are equivalent on the accepted contract or unreachable
through public calls: UTF-8 codec aliases (`utf-8-sig`/`UTF-8-SIG`, `utf-8`/
`UTF-8`), `required=None` for digest helpers that are always called with
`required=False`, a private `_digest_errors` branch never reached by public
shape checks, `event_pr` type branch after event validation, non-string optional
permit fields rejected earlier, change-id default variants when the key is
missing, and the UTC-naive `datetime.now(None)` variant on UTC test workers.
The exact shape/chain/build/binding/event/checkpoint matrix now asserts messages
and boundary values (`pr=1/True`, negative checkpoint seq, bad optional field
types, bundle/signature schema errors, BOM loading and chain continuation).

### `verification/permit.py` (3)

The three survivors are default-argument mutants in `_bundle_context`:

- `x__bundle_context__mutmut_12`, `14`, `17`.

They replace the default for `policy.get("risk_class", "")` with `None`/
`"XXXX"`. `_permit_document` indexes `policy["risk_class"]` unconditionally, so
a policy missing that key raises `KeyError` regardless of the intermediate
default; the mutants are equivalent on the accepted bundle contract. Permit is
a live admission document builder, and the added tests pin its exact wire
identity, timestamp/TTL boundaries, R0 behavior, authority/digest failure
messages, zero-valued audit fields, and admission/quorum shape rejection.


## Surviving mutant ids

Workspace ids use the prefix `change_harness.local_ui.workspace.` and the suffix
`__mutmut_<n>`:

```text
x__basename: 9
x__infer_full_name: 7, 8, 10, 11, 12, 16, 17, 25
x__remote_url: 65, 66, 68, 69, 74
x__repo_id: 5
xǁRepoEntryǁfrom_mapping: 29, 31, 64, 66
xǁWorkspaceǁ__init__: 8
xǁWorkspaceǁ_add_locked: 42, 44, 47, 82, 88, 89, 90, 91
xǁWorkspaceǁ_load: 4, 6, 46
xǁWorkspaceǁ_quarantine: 3, 11, 12
xǁWorkspaceǁ_save: 53, 54, 55
xǁWorkspaceǁ_set_active_locked: 28
xǁWorkspaceǁprune_missing: 13, 15, 18, 23, 25, 28
xǁWorkspaceǁsummary: 8, 9, 11, 12, 13, 14, 15, 24, 26
```

C0 approval ids use the prefix `change_harness.root.c0_approval.`:

```text
x_verify_c0_approval: 13, 21, 73, 74, 113, 114, 137, 138, 149, 150, 218, 223
xǁFileNonceStoreǁconsume: 7, 23, 26, 30
```

Permit ids use the prefix `change_harness.verification.permit.`:

```text
x__bundle_context: 12, 14, 17
```

## Tests added for real survivors

`tests/unit/test_local_ui_workspace_behavior.py` adds the ordinary suite tests
that the workspace audit needed; no production source was edited.

- Optional `RepoEntry` fields, aliases, path redaction and empty identities.
- `default_workspace_path()` fallback and no-argument environment behavior.
- `Workspace()` default path, config-repository inference and name sanitization.
- `change-harness.yaml` as a checkout marker, exact add/load/entry messages.
- Stable 12-hex `repo_id` and deterministic re-add behavior.
- Registry serialization: nested parents, sorted/indented JSON, one trailing
  newline, same-directory temporary file, UTF-8 + `\n` handle, no leftover temp.
- `get()`, `active()` fallback, `set_active()` timestamp/id update, remove/prune
  promotion of the next entry, non-object and no-repos quarantine.
- Update-path persistence of `repos` and `active_repo_id`, plus the existing
  entry's display name after re-add.
- `_remote_url` git command/arguments, SCP/SSH/HTTP normalization, stripping,
  length/return-code rejection, unsafe schemes/userinfo/query/fragment, and
  command exceptions; plus `_display_path` tilde formatting under home.

`tests/unit/root/test_c0_approval.py` adds the C0 rejection paths the audit
needed:

- exact compact, key-sorted canonical bytes;
- every missing payload field is named;
- invalid timestamps and expiry/issued boundary rules, including `Z` inputs;
- unknown proof roles and root/seat thresholds;
- duplicate root key ids/public keys, duplicate seat key ids/public keys/ids/
  principals, and a seat proof lacking seat/principal;
- a nonce store bound to the payload nonce, so two different approvals can both
  be consumed and a replay is still rejected;
- a durable `FileNonceStore` across instances, atomic duplicate rejection,
  hashed filenames, `0600` mode/content/fsync, nested directory creation, empty
  nonce rejection and path-traversal-safe naming;
- exact format/registry validation messages for base/head/candidate SHAs,
  sha256 digests, epoch/nonce and seat-registry version/epoch.

`tests/unit/admission/test_permit.py` adds the permit rejection/boundary paths:

- exact permit identity/wire fields, UUID/nonce/slot shapes, `Z` timestamps and
  `test_set_digest` default;
- missing audit fields and exact audit identity errors, zero audit/epoch/ledger
  values, TTL boundaries and non-int/bool `max_ttl_seconds`;
- exact validation messages for root key, candidate tree, authority, admission
  authority, digest mismatches and bundle section shapes;
- R0 skipping digest-format validation while R1 rejects malformed artifacts;
- admission authority defaults and mismatch behavior.

`tests/unit/policy/test_roles.py` adds the roles validation coverage described
above.

`tests/unit/admission/test_permit.py` pins the `decision_receipt_digest`
binding/required/format behavior introduced by #1129.

`tests/unit/test_receipt.py` adds the exact receipt shape/chain/build/binding/
ledger-event/checkpoint matrix and the BOM/optional-field/UTC timestamp cases.

`tests/unit/test_mutation_import_provenance.py` is the trust guard described
above and also stays in the normal suite, where it pins that all five checkout
modules are imported.

## Tool blocker

None for this bounded run. The earlier all-survivor result was not reproduced
when the tests were forced to import `mutants/`; the provenance guard makes that
failure mode loud. mutmut remains optional tooling, not a normal test dependency.
