# Structural audit: docs/design/research/authority-philosophy.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research (reviewed target philosophy; not an implementation claim)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; all relative links and ADR references checked; review
synthesis checked for a separate artifact; current status pages compared.

Labeling: **correct and explicit**. L3 says "reviewed target philosophy,
2026-12-10"; L8 says "It is not an implementation claim." The vision, competitor
claims, principles, and scenarios are presented as target philosophy, not live
capability.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Status: reviewed target philosophy, 2026-12-10. Base: origin/main at eb34c6e. Reviewed by six expert roles ... This document ... is not an implementation claim." (L3-9) | status/scope | target | `eb34c6e` is a real ancestor commit of base; the review synthesis is section 11 of this page. No separate review artifact was found. | verified / self-asserted review | "Reviewed" is author-recorded; it is not presented as an owner acceptance. |
| C02 | Ultimate vision: agents act, humans set rules, every gate-mediated landing carries a proof of authorization that is exact, separated, and honest about coverage (L11-29). | philosophy | target | Stated as a vision; page distinguishes gate-mediated landings from bypasses and cannot prove absence of bypasses. | verified as target | No current-capability claim. |
| C03 | "In v0.1 we say 'entrenched human-held policy root'; the stronger word 'constitutional' requires the root ceremony, #672's verdict/root check, and a C0 drill before it is claimed publicly." (L83-89) | status/claim gate | target/current rhetoric | `docs/program-status.md:3-10,68-80` says the reference deployment is R0-only and #672 was closed without the ruleset verdict/root control; ADR 0037 records no root private key. | verified gate / current wording needs care | The gate is correct; "In v0.1 we say" is target rhetoric, not a current reference-deployment claim. |
| C04 | Six principles: authorize the object not the intention; separate powers; evidence outside the change; state coverage; entrench the root; adjudicate deterministically with models drafting only (L116-151). | principles | target | Internal target design; consistent with ADR 0002/0040-0048 and the landing-authority design. | verified as target | Not an implementation claim. |
| C05 | "What this does not prove": not correctness/safety/completeness, not absence of bypasses, not reviewer independence unless verified, not forge honesty, not expired/unobserved evidence (L159-175). | limitation/coverage | target | Strong explicit non-claims; matches the "coverage honesty" principle. | verified | This is a model non-claim section. |
| C06 | Ceiling and scenarios A-D; leading indicators; category and buyer; "constitutional authority" is philosophy/internal narrative, not a budget line (L177-227). | strategy/positioning | target | Strategic research; no live-status assertion. | verified as research | Scenario percentages are qualitative, not status metrics. |
| C07 | Multi-role review synthesis: six roles all "APPROVE WITH CHANGES"; deferred/rejected list includes "constitutional" public claim, blanket "no model" claim, agents as principals, "every landing," budgeted contract, wholesale source reuse (L260-285). | review/decision | target | Self-contained review table; no separate signed review record. | self-asserted | Retains decisions, but should not be cited as independent approval. |
| C08 | References: competitor teardown, competitor design adoption, landing authority, prior art, upstream adoption; ADR 0002, 0040-0048 (L303-313). | dependency/reference | current links | All five Markdown links resolve; all named ADRs exist; ADR 0046-0048 are Proposed target. | verified | No broken dependencies. |

## Structural findings

- The page's target label is explicit in both the status line and the "not an
  implementation claim" sentence. No target capability is presented as live.
- The phrase "In v0.1 we say 'entrenched human-held policy root'" could be read
  as a current external claim. The reference deployment is currently R0-only
  with no root private key (ADR 0037/0040), so the page should be read as target
  rhetoric. The same paragraph already gates the stronger "constitutional"
  claim on the root ceremony, #672, and a C0 drill.
- The six-role "APPROVE WITH CHANGES" record is the page's own synthesis, not an
  independent or owner-signed review. That is acceptable for research status,
  but it should not be cited as authority approval.
- ADR 0046-0048 are Proposed target ADRs. The design-implications table correctly
  uses them as target designs; it does not claim they are accepted.
- No broken links or missing dependency pages.

## Dependencies

- All linked pages exist: `2026-12-10-competitor-teardown.md`,
  `competitor-design-adoption.md`, `landing-authority.md`, `prior-art.md`,
  `upstream-adoption.md`.
- All named ADRs exist; 0046-0048 are Proposed, matching their use as targets.
- Review synthesis has no separate artifact; that is a self-assertion, not a
  broken link.

## Disposition

**keep-labeled.** The page is explicitly target philosophy and not an
implementation claim. If it is quoted externally, add a one-line cross-reference
to `program-status.md` for the current R0-only/no-root state; no label change is
required in this batch.
