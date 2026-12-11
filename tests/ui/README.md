# UI v2 browser tests

Playwright + axe-core harness for the UI v2 product design. It drives the
static prototype at
[`docs/design/ui/product-system-v2/prototype/index.html`](../../docs/design/ui/product-system-v2/prototype/index.html)
served on `127.0.0.1:4173` and runs at the design frame size, 1440×1024.

This directory is self-contained. CI runs it from the `ui-browser` job in
`.github/workflows/ci.yml` (Node 24.13.1, Chromium with system dependencies);
that job is not a required check. It does not modify production UI, release
automation, tags, PyPI, or other workflows.

## Setup

Requires Node.js 22.12 or newer.

```bash
cd tests/ui
npm ci
npm run install:browsers
```

`npm ci` uses the committed `package-lock.json` and therefore the pinned
toolchain:

- `@playwright/test` 1.66.0
- `@axe-core/playwright` 4.14.1 (axe-core 4.x)

If the host lacks Chromium system libraries, run
`npx playwright install-deps chromium` once.

## Scripts

| Script | Purpose |
| --- | --- |
| `npm test` | Run all specs headlessly. Starts the prototype server automatically. |
| `npm run test:headed` | Watch the interactions in a visible browser. |
| `npm run test:ui` | Open Playwright's interactive UI mode. |
| `npm run test:debug` | Run with the Playwright inspector. |
| `npm run report` | Open the last HTML report. |
| `npm run serve` | Serve the prototype alone at `http://127.0.0.1:4173`. |
| `npm run install:browsers` | Install the pinned Chromium build. |

Useful focused runs:

```bash
npm test -- specs/overview.spec.ts
npm test -- --grep "evidence"
npm test -- --grep-invert "axe serious"   # functional specs only
```

`UI_PROTOTYPE_URL` overrides the base URL. A server already listening there is
reused outside CI.

## Coverage

| Area | Spec |
| --- | --- |
| Overview protection status, capped blockers, next action | `specs/overview.spec.ts` |
| Setup stepper switches the visible step panel | `specs/setup.spec.ts` |
| Evidence table, filter controls, drawer open/close/Escape | `specs/evidence.spec.ts` |
| Local/remote context, read-only status, operator-only navigation | `specs/mode.spec.ts` |
| Dynamic reviewer seat addition and caption updates | `specs/seats.spec.ts` |
| No console errors or page errors during a full interaction pass | `specs/console.spec.ts` |
| axe serious/critical violations on every page, the drawer, and remote mode | `specs/accessibility.spec.ts` |

The shared fixture (`fixtures/ui.ts`) fails any test that emits a browser
console error or uncaught page error. It also provides the 1440×1024 viewport
assertion, horizontal-overflow check, page navigation helper, and strict axe
gate.

## axe gate

The accessibility specs are strict: any `serious` or `critical` violation fails
the test, including violations in shared shell chrome that appear on every
page. There is no baseline, allowlist, or disabled rule.

Against the current prototype all seven specs pass. The prototype fix
`3f6ebc1` replaced the invalid `role="tablist"`/plain-button combination with a
labelled navigation and moved the light `--faint` token to `#667069`, clearing
the critical `aria-required-children` and serious `color-contrast` findings.

Keep the gate strict: if a violation returns, fix the prototype or its tokens
rather than adding a baseline, allowlist, or disabled rule.

## Evidence filtering

The prototype filters the evidence table by the four visible types (全部, 就绪,
验证, 信任) and exposes `aria-pressed` on the chips. The browser spec asserts the
visible row count after each selection, so a chip that does nothing fails.

## Layout

```text
tests/ui/
  package.json
  package-lock.json
  playwright.config.ts
  fixtures/
    static-server.mjs   # dependency-free server for the static prototype
    ui.ts               # console guard, navigation, viewport, axe helpers
  specs/
    accessibility.spec.ts
    console.spec.ts
    evidence.spec.ts
    mode.spec.ts
    overview.spec.ts
    seats.spec.ts
    setup.spec.ts
  README.md
```

`node_modules/`, `test-results/`, `playwright-report/`, and `blob-report/` are
ignored and must not be committed.
