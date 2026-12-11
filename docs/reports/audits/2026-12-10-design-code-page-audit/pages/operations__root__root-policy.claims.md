# Page audit: docs/operations/root/root-policy.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (active runbook, pinned to a commit)
Audit state: claims-extracted
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page is a current runbook for `ch root policy`, explicitly verified against commit `25c3e1a`; flags and defaults are claimed to be read from `src/change_harness/custody/root_policy.py`.
- No code agreement is assessed; Evidence lists candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C01 | "Status: active (2026-12-07). The command is `ch root policy`; this page is its runbook. Verified against commit `25c3e1a` of this repository; the CLI flags and defaults below are read from `src/change_harness/custody/root_policy.py` at that commit." (L3-L5) | status/path | current | `src/change_harness/custody/root_policy.py` | — | pending | Runbook pin and source-of-flags claim. |
| C02 | "A tree is classified by the first policy the gate can discover, in this order:" ... "1. `policies/change-harness.policy.json`, if it is a file;" ... "2. otherwise the single `policies/*.policy.json`, if there is exactly one." (L13-L16) | behavior/order | current | policy discovery | — | pending | Two-step precedence; exact filename beats glob. |
| C03 | "`ch bootstrap` already writes `policies/consumer.policy.json` (an overlay that `extends: universal`, per ADR 0014) so that **a freshly bootstrapped consumer classifies out of the box** and does not need this command. No CLI verb prints the discovered path, so the check is the file list:" (L18-L21) | path/behavior | current | `ch bootstrap` policy overlay | — | pending | Bootstrapped tree classifies without `ch root policy`. |
| C04 | "ls policies/*.policy.json" (L24) ... "One file means discovery uses it. Zero means nothing classifies; more than one means discovery returns nothing" (L27-L28) | command/count | current | policy discovery via file listing | — | pending | 1/0/>1 behavior. |
| C05 | "You need `ch root policy` when **neither** of those is true of your tree, or when the shipped overlay is too coarse for the layout you actually have:" (L30-L31) | behavior/trigger | current | `ch root policy` use case | — | pending | Three example situations follow at L33-L38. |
| C06 | "Point the gate at what it wrote with the explicit override whenever discovery would not find it: `ch observe --repo <path> --policy <path>` and `ch why --policy <path>` both take the file directly (`--policy` is required for `why`)." (L40-L43) | command/flags | current | `ch observe`, `ch why` | — | pending | `--policy` optional for observe, required for why. |
| C07 | "`ch root policy` **drafts** a policy; it does not apply a decision on your behalf." ... "it takes the first two path components of the repository's own directories and buckets the conventionally named ones (`deploy`, `infra`, `migrations` → R3; `src`, `lib`, `api` → R2; `tests`, `docs` → R0)." (L47-L53) | behavior/classification | current | root policy drafter | — | pending | Shallow two-component discovery; three bucket mappings. |
| C08 | "It is checked against `spec/admission/schemas/policy-profile.schema.json` and then actually loaded through `load_policy()`. Either failure aborts with the offending field named and **nothing on disk**." (L56-L60) | behavior/path | current | schema validation and `load_policy()` | — | pending | Validate then load; abort before write. |
| C09 | "**Nothing is written without `--apply`.** Without the flag the draft is printed as JSON for review, which is what you want on the first run." (L61-L62) | behavior/flag | current | `ch root policy` default | — | pending | Print-only default. |
| C10 | "\| `--apply` \| off (print only) \| write the draft \|" ... "\| `--out PATH` \| `<root>/root/policy.json` \| where `--apply` writes \|" ... "\| `--default-risk {R0,R1,R2,R3,C0}` \| `R1` \| the class of a path no rule matches \|" ... "\| `--force` \| off \| replace an existing policy file (refused by default) \|" (L69-L73) | flags/defaults | current | `root_policy.py` CLI | — | pending | Full table L66-L75 also has `--root`, `--profile`, `--schema`, `--json`. |
| C11 | "`R1` is the strictest tier that still admits a review-only path. `C0` would make every path the drafter did not enumerate undefined-until-edited" ... "`R2` would block a typo fix in an unlisted file." (L79-L82) | behavior/rationale | current | default-risk semantics | — | pending | Rationale for default `R1`. |
| C12 | "ch root policy" ... "ch root policy --apply" ... "ch root policy --json" (L89, L95, L98) | command/order | current | `ch root policy` workflow | — | pending | Draft, apply, then confirm; order is explicit. |
| C13 | "The JSON form is the one to record: it reports `exists`, the `output` path, and the `policy` document it just validated (`\"ok\": false` with a `\"field\"` when validation fails)" (L101-L103) | schema/output | current | `ch root policy --json` output | — | pending | Three reported items; failure adds `ok`/`field`. |
| C14 | "`--force` is for the second and later drafts. The first `--apply` will not silently overwrite a policy someone reviewed, and the refusal names the file." (L106-L107) | behavior/flag | current | overwrite refusal | — | pending | First apply refuses to overwrite. |
| C15 | "write `policies/change-harness.policy.json` — discovery prefers that exact name over the overlay" ... "Do not leave two files that both match `policies/*.policy.json` with neither named `change-harness.policy.json`: discovery returns `None` in that case and nothing classifies, silently." (L113-L117) | behavior/path | current | discovery precedence | — | pending | Exact-name preference and silent `None` on ambiguous glob. |
| C16 | "**It does not sign, and it is not a root artifact.** `root/policy.json` is a policy document, validated by `load_policy()` at gate time. Signing is for `root/trust-policy.json` (`ch root sign`), which is a different file with a different job." (L121-L124) | authority/path | current | policy vs trust-policy distinction | — | pending | Two files with different jobs; do not sign `root/policy.json`. |
| C17 | "**It does not change the discovery order.** If `policies/change-harness.policy.json` or a single `policies/*.policy.json` exists, that is what the gate loads unless you pass `--policy`. Writing `root/policy.json` alongside one of those does nothing on its own" (L126-L129) | behavior/order | current | gate policy loading | — | pending | `root/policy.json` is inert when discovery finds another policy. |
| C18 | "**It does not cover paths you have not created.** A directory added later is classified by `default_risk` until a later `ch root policy --force` run picks it up." (L131-L132) | behavior/timing | current | re-draft behavior | — | pending | New directories use default until a later forced draft. |
| C19 | "The draft writes a fixed `autonomy: L5` and `risk_ceiling: R3`; it does not read a ceiling from the tree." ... "changing the draft after it is written is an authority change (`root/authority.yaml`)" (L134-L138) | schema/authority | current | draft defaults; `root/authority.yaml` | — | pending | Fixed autonomy/risk ceiling; later edits are authority changes. |
| C20 | "Decision 3 of ADR 0023 is why this file is absent from a fresh tree's audit set: `ch doctor` reports the scaffold's `REPLACE_WITH_` placeholders as FAIL, and `root/policy.json` is not one of them." ... "`ch observe --policy root/policy.json` is then the way to make it deliberate." (L142-L147) | behavior/cli | current | `ch doctor`; `ch observe --policy` | — | pending | Doctor does not flag absence; observe is the deliberate override. |

## Findings

- Not judged. All claims are current runbook/CLI behavior tied to a pinned commit.
- Doc-internal consistency: C02's discovery order and C15's exact-name preference agree; C04's zero/one/many behavior follows from C02.
- Design/implementation conflict (if any): not assessed here.
- Target claim that is correctly not implemented: not assessed here.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: none
- `owner_decision`: no
- Next action: code verifier checks `root_policy.py` flags/defaults, discovery order, validation-before-write, JSON output fields, and the doctor interaction.
