# Page audit: docs/operations/start/github-app-setup.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (manual GitHub App creation runbook)
Audit state: claims-extracted
Doc reader: batch3-doc-1 (Doc Reader)
Code verifier: pending

## Scope notes

- Status is current, manual: two Apps must exist before a repository can admit a change; GitHub has no API to install an App onto a repository, so each install needs a human click.
- The page is an operator task under ADR 0006 and deliberately distinguishes `ch bootstrap` (consumer scaffold, agent-safe) from `scripts/bootstrap.py` (secret provisioning, operator only).
- Claim IDs are page-local (`G` prefix). No code agreement was assessed.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| G1 | "Status: **current, manual**. Two Apps must exist before a repository can admit a change. This page covers the only step in onboarding that GitHub does not let you automate" (L3-5) | status/authority | current | candidate: onboarding flow; GitHub Apps | pending | Platform has no install API (L5-7). |
| G2 | "Budget **10–15 minutes** for both Apps, plus the two install clicks." (L8) | timing | current | candidate: operator procedure | pending | Two Apps + two clicks. |
| G3 | "**This is an operator task.** Do not run it from an agent session. The values produced here are signing and merge credentials; ADR 0006 puts them outside the agent boundary." (L10-12) | authority | current | candidate: ADR 0006; `scripts/bootstrap.py` boundary | pending | `ch bootstrap` (scaffold) is agent-safe; `scripts/bootstrap.py` is operator-only (L13-15). |
| G4 | "\| **adjudicator** \| `checks: write` on the consumer repository \| `contents: write`, or the ability to merge \|" (L21) "\| **merger** \| `contents: write` and the merge call \| `checks: write`, or the ability to produce a verdict \|" (L22) | permissions | current | candidate: GitHub App permission settings | pending | Two Apps hold non-overlapping authority. |
| G5 | "Keeping them separate is what makes the verdict trustworthy: the identity that decides whether a change may land is not the identity that lands it." (L24-26) | authority | current | candidate: adjudicator and merger identities; audit log | pending | Collapsing them would let a compromised agent write and merge its own verdict (L26-29). |
| G6 | "Open `https://github.com/settings/apps/new` (your user) or `https://github.com/organizations/<org>/settings/apps/new` (an org)." (L33-34) | path/URL | current | candidate: GitHub App creation UI | pending | User vs org creation URLs. |
| G7 | "GitHub App name \| `<repo>-change-harness-adjudicator`" (L39) "Webhook \| **uncheck Active**" (L41) "Repository permissions → Checks \| **Read and write**" (L42) "Contents \| **Read-only**" (L43) "Pull requests \| **Read-only**" (L44) "Metadata \| Read-only (mandatory)" (L45) | fields/permissions | current | candidate: adjudicator App settings | pending | Leave every other permission at No access (L48). |
| G8 | "note **App ID** (a number, not the client ID)" (L52) "**Private keys** → **Generate a private key**. A `.pem` file downloads. This is the only copy" (L53-54) "The URL after install ends in `/installations/<number>`. That number is the **installation ID**." (L57-58) | fields | current | candidate: GitHub App UI; installation URL | pending | App ID vs client ID; installation ID from URL. |
| G9 | "You now have three values for the adjudicator: APP_ID ... INSTALLATION_ID ... APP_PRIVATE_KEY" (L60-66) | fields | current | candidate: operator worksheet | pending | Three values per App. |
| G10 | "GitHub App name \| `<repo>-change-harness-merger`" (L74) "Checks \| **No access**" (L75) "Contents \| **Read and write**" (L76) "Pull requests \| **Read and write**" (L77) "Metadata \| Read-only (mandatory)" (L78) | permissions | current | candidate: merger App settings | pending | Everything else stays No access (L80). |
| G11 | "Put them in the `admission` environment, not in repository-wide secrets, and limit the environment to the `main` branch" (L84-86) | config/permissions | current | candidate: `admission` environment; environment secrets | pending | Six values as environment secrets. |
| G12 | "Two Apps × three values." (L84) `CHANGE_HARNESS_APP_ID` ... `CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY` (L90-95) | count/fields | current | candidate: GitHub environment secrets | pending | Six names; `CHANGE_HARNESS_*` prefix. |
| G13 | "The remaining four of the ten secrets (evidence and permit signing keys) are generated locally, not by GitHub. `bootstrap.md` lists all ten and is the authoritative source." (L97-99) | count/path | current | candidate: `docs/operations/start/bootstrap.md`; signing keys | pending | Six App secrets + four signing secrets = ten. |
| G14 | "There is **no automated check that an App exists, is installed, or carries the right permissions** at this HEAD. `ch doctor` reads `root/apps.yaml` only to confirm it carries no leftover factory placeholders; it does not contact GitHub or validate an installation." (L103-106) | status/behavior | current | candidate: `ch doctor`; `root/apps.yaml` | pending | Verify doctor behavior at the audit base. |
| G15 | "App exists with the right permissions \| Open the App's settings page and compare against the table above" (L112) "Private key is the one you uploaded \| `openssl rsa -in key.pem -pubout` and compare to the public half the signing tool reports" (L114) | verification/command | current | candidate: GitHub App settings; `openssl` | pending | Manual-only verification table. |
| G16 | "Record both App IDs and both installation IDs in `root/apps.yaml`. Run `scripts/init_consumer_root.py` first if that file does not exist yet; it scaffolds `root/apps.yaml` from `root/apps.example.yaml` with placeholders you replace." (L116-119) | path/command | current | candidate: `root/apps.yaml`; `root/apps.example.yaml`; `scripts/init_consumer_root.py` | pending | Four values recorded. |
| G17 | "If you skip this and move on, the first symptom is a `verdict` check-run that never appears" (L121-123) | behavior | current | candidate: adjudicator installation; verdict check-run | pending | No installation means no check-run. |
| G18 | "GitHub exposes `GET /app/installations` to list installs and `GET /app/installations/{id}` to read one, but **there is no endpoint that installs an App onto a repository**. `POST /app-manifests/{code}/conversions` returns `id`, `pem`, `webhook_secret`, and `client_secret`, and returns no installation." (L127-131) | API/behavior | current | candidate: GitHub API; manifest conversion | pending | Installation is a platform constraint. |
| G19 | "the options are an organisation-wide install with **All repositories** selected (one install, many repos) or a manifest-flow helper that still leaves the install click to a human. Neither removes the click." (L134-137) | behavior/options | current | candidate: org install; manifest-flow helper | pending | Neither option removes the human click. |

## Findings

- G4/G10 are the core permission split; the adjudicator must not hold `contents: write`/merge and the merger must not hold `checks: write`/produce a verdict.
- G14 is a current limitation claim about `ch doctor`: it reads `root/apps.yaml` only for leftover factory placeholders and does not contact GitHub. A verifier should confirm this at the audit base.
- G13 fixes the total at ten secrets, with `bootstrap.md` as the authoritative list.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: none; the page is current manual procedure.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to check `ch doctor`/`root/apps.yaml` behavior, `scripts/init_consumer_root.py`, secret names, and permission assumptions against G1-G19.
