# Page audit: docs/design/ui/product-system-v2/validation.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: target (prototype validation plan; parent README says target/not live)
Audit state: design-judged
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: the page is a validation method and acceptance plan, not a claim that
validation passed. The method explicitly says "No claim of user research unless
real users participate" (L5-7) and the known limitations repeat that no real
users were involved (L62-65). That label is correct. The open acceptance gates
(Penpot/clickable signoff, six-page IA approval) have no recorded signoff.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | Method: desktop-only heuristic review and task walkthrough on the clickable prototype; no user-research claim; if three internal participants are available, run a moderated 15-minute walkthrough (L3-7). | method | target | Page L3-7; no user-research record found; validation itself is the plan | verified | Correct method/non-claim. |
| C2 | Tasks: first run, explain blocked, evidence freshness, Trust, Remote operator R3 readiness (L9-15). | method/tasks | target | Page L9-15; tasks map to the v2 prototype pages (Repositories/Overview/Setup/Evidence/Trust/Instance Operations) and the IA questions (`information-architecture.md:31-66`) | verified | Task set matches the v2 product structure. |
| C3 | Success criteria: protected answer within 10 seconds; one next action without a secondary page; evidence/freshness without raw logs; sensitive actions happen outside the UI; no internal stage name above the fold; no dead end; remote mode unmistakably read-only (L17-26). | acceptance | target | Page L17-26; also stated in the product brief (`product-brief.md:44-51`); no measured results | not-applicable | Target criteria, unmeasured. |
| C4 | Heuristic checklist: one primary action; status not color-only; configured/verified/protected distinct; blockers capped at three; setup shows current step; handoff copy; no secrets/paths/keys; empty/loading/error/403 next action; 1280/1440 no horizontal scroll; contrast >=4.5, focus, keyboard; remote hides mutations (L28-40). | acceptance/checklist | target | Page L28-40; the checklist is unchecked; current local UI and remote UI implement many of these, but no per-item signoff | not-applicable | Plan only; not a claim that every item passes. |
| C5 | Acceptance: three high-fidelity pages pass the task walkthrough; six-page IA and capability matrix approved; design tokens and component inventory complete; Remote read-only/error states specified; Penpot or clickable reference signed off by the owner (L52-60). | acceptance/gates | target | Page L52-60; v2 README identifies Overview/Setup/Evidence as high fidelity and the prototype/screenshots exist; IA/capability matrix exists (`information-architecture.md:31-66`); Penpot file exists but is private and not signed off (`penpot.md:3-12`); no owner signoff record found | not-applicable | Acceptance gates are not met/recorded; the page says "ready when", not "ready now". |
| C6 | Known limitations: no real users; Remote UI has no live OAuth/HTTPS instance and visual behavior is `unverified`; prototype is static and does not validate API latency/error codes/data edge cases (L62-68). | status | current | Page L62-68; Remote UI is experimental/no live instance (`docs/design/ui/remote-ui.md:3,247-249`); prototype README says static data-mock (`prototype/README.md:1-12`) | verified | Accurate. |
| C7 | "The three high-fidelity pages" (L56) — Overview, Setup, Evidence are the high-fidelity set. | count/scope | target | `product-system-v2/README.md:9-19` names Overview/Setup/Evidence as high fidelity and Repositories/Trust/Instance Operations/Remote login as mid fidelity; screenshots exist for Overview/Setup/Evidence (`prototype/screenshots/README.md:1-12`) | verified | Counts match. |
| C8 | "The six-page IA and capability matrix are approved" (L57). | acceptance/approval | target | `information-architecture.md` defines six product pages plus Help and a capability matrix (`:31-66`); no approval/signoff record found in the page, `decisions/`, or the workspace | not-found | The IA exists; "approved" is not evidenced. |
| C9 | "Design tokens and component inventory are complete" (L58). | acceptance/inventory | target | v2 `product-design-system.md` defines tokens/components; the older `docs/design/ui/design-system.md` defines a conflicting token set (`--ch-*` vs `--bg`), so "complete" is ambiguous until the owner chooses one | contradicted | There are two target token/component systems; completeness cannot be true for both. |
| C10 | "Remote read-only behavior and error states are specified" (L59). | acceptance/spec | target | `docs/design/ui/remote-ui.md` specifies the read-only/error pages; `services/control-plane/.../remote_ui/web.py:1547-1832` implements fixed error pages; no live instance | verified | Specified and partly implemented; live visual acceptance remains unverified. |
| C11 | "Penpot or the clickable reference is signed off by the owner" (L60). | acceptance/owner | target | `penpot.md:3-12` says the Penpot file exists and is private; the clickable prototype exists; no owner signoff record was found | not-found | A clickable reference exists, but the signoff gate is open. |
| C12 | Acceptance implies the heuristic checklist (including "no internal stage name above the fold (R3, canary, seat registry)") (L23-24). | acceptance/wording | target | The prototype Trust add-seat tile says "新增席位后需更新评审策略和 seat registry" (`prototype/index.html:217`); the rule is about above-the-fold internal names, and Trust is a detail page, so this is a scope ambiguity rather than a direct contradiction | not-applicable | Clarify whether "above the fold" applies to every page or only Overview/Setup. |

## Findings

- The method and limitations are honest: no real users, Remote UI unverified,
  static prototype. The page does not claim validation passed.
- `C5`/`C8`/`C11`: the acceptance gates are open. The IA, capability matrix,
  tokens, prototype, and Penpot file exist, but "approved" and "signed off by
  the owner" have no evidence. That is a pending owner gate, not a page
  contradiction.
- `C9` is the material inconsistency: the page assumes one complete token and
  component inventory, but there are two target systems: this v2 document and
  the older `docs/design/ui/design-system.md` (`--ch-*`, dark-first, 15px) vs
  `product-design-system.md` (`--bg`, light-first, 14px). "Complete" cannot be
  satisfied until the owner chooses.
- `C7`/`C10`: the high-fidelity count and Remote read-only/error specification
  are consistent with the v2 README and Remote UI docs.
- `C12`: the "no internal stage name above the fold" checklist could be read to
  forbid "seat registry" anywhere; the prototype uses it in the Trust add-seat
  tile. Clarify that the rule is for top-level status/overview copy, not the
  Trust detail page.
- `C6`/`C8`: no live Remote instance or manual accessibility/user session was
  found; the page's limitation statement is current, not stale.
- No design/implementation conflict except the ambiguous "complete
  tokens/components" claim (C9). The rest is a target acceptance plan.

## Proposed disposition

- `drift_type`: `valid-unimplemented` (acceptance plan not yet executed) plus
  `design-conflict` for C9's "tokens/components complete" while two target
  design systems disagree.
- `design_disposition`: keep the validation plan. Do not mark it passed. Resolve
  the design-system ownership first; then record the IA/capability approval and
  owner signoff as evidence when they happen. Clarify the "above the fold"
  scope.
- `repair_target`: doc (minor clarification) and owner/design decision for
  token-system ownership and signoff. No implementation change is needed for
  the validation method.
- `owner_decision`: yes for the acceptance signoff and for choosing the
  canonical design system behind C9.
- Next action: owner reviews the v2 IA/capability matrix and prototype/Penpot
  reference; record approval; reconcile `design-system.md` vs
  `product-design-system.md`; then run the walkthrough and check the boxes with
  evidence.
