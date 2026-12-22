# UI browser tests

Playwright + axe-core harness for three surfaces:

1. the UI v2 static prototype at
   [`docs/design/ui/product-system-v2/prototype/index.html`](../../docs/design/ui/product-system-v2/prototype/index.html);
2. the real local console started by `ch ui` against a temporary checkout;
3. the real server-rendered Remote UI from `services/control-plane`, served by a
   local authenticated test server.

This directory is self-contained. CI runs all three suites from the
`ui-browser` job in `.github/workflows/ci.yml` (Node 24.13.1, Python 3.12,
Chromium with system dependencies). It runs on every main push and on pull
requests touching Local UI, Remote UI, UI tests/contracts, or `ci.yml` (scoped
by `ui_scope`). The suites do not modify production UI, remote OAuth, release
automation, tags, PyPI, or other workflows.

## Setup

Requires Node.js 22.12 or newer and Python 3.12 or newer.

```bash
cd tests/ui
npm ci
npm run install:browsers
python3 -m pip install -e ../.. -e "../../services/control-plane[server]"
```

`npm ci` uses the committed `package-lock.json` and therefore the pinned
toolchain:

- `@playwright/test` 1.66.0
- `@axe-core/playwright` 4.14.1 (axe-core 4.x)

If the host lacks Chromium system libraries, run
`npx playwright install-deps chromium` once.

The production suites spawn Python fixture servers with `python3` by default.
Set `UI_PYTHON` to a specific interpreter when the one on `PATH` is not the
environment with `change-harness` and `change-harness-control-plane[server]`:

```bash
UI_PYTHON=/path/to/python3.12 npm test
```

## Scripts

| Script | Purpose |
| --- | --- |
| `npm test` | Run the prototype suite and both real production suites. |
| `npm run test:prototype` | Run only the static prototype specs. |
| `npm run test:production` | Run only the real local and remote production specs. |
| `npm run test:local` | Run only the real `ch ui` console specs. |
| `npm run test:remote` | Run only the real Remote UI specs. |
| `npm run test:headed` | Watch prototype interactions in a visible browser. |
| `npm run test:production:headed` | Watch the real production suites. |
| `npm run test:ui` | Open Playwright's interactive UI mode for the prototype. |
| `npm run test:debug` | Run the prototype with the Playwright inspector. |
| `npm run report` | Open the last prototype HTML report. |
| `npm run report:production` | Open the last production HTML report. |
| `npm run serve` | Serve the prototype alone at `http://127.0.0.1:4173`. |
| `npm run install:browsers` | Install the pinned Chromium build. |

Useful focused runs:

```bash
npm run test:prototype -- specs/overview.spec.ts
npm run test:production -- --grep "axe"
npm run test:local
npm run test:remote
```

`UI_PROTOTYPE_URL` overrides the prototype base URL. A prototype server already
listening there is reused outside CI.

## Coverage

### Static prototype

| Area | Spec |
| --- | --- |
| Overview protection status, capped blockers, next action | `specs/overview.spec.ts` |
| Setup stepper switches the visible step panel | `specs/setup.spec.ts` |
| Evidence table, filter controls, drawer open/close/Escape | `specs/evidence.spec.ts` |
| Local/remote context, read-only status, operator-only navigation | `specs/mode.spec.ts` |
| Dynamic reviewer seat addition and caption updates | `specs/seats.spec.ts` |
| No console errors or page errors during a full interaction pass | `specs/console.spec.ts` |
| axe serious/critical violations on every page, the drawer, and remote mode | `specs/accessibility.spec.ts` |

### Real local console (`ch ui`)

`production/local-console.spec.ts`, `production/local-empty.spec.ts`,
`production/local-detection.spec.ts`, `production/local-ci-guidance.spec.ts`,
`production/ci-binding.spec.ts`, `production/environment-sync.spec.ts`, and
`production/config-repair.spec.ts`
start the real CLI or local UI server against a throwaway git checkout and parse
the loopback URL and bearer token it prints:

```text
ch ui: http://127.0.0.1:<port>/#token=<token>
```

The specs never call the API directly and never mock it, except
`local-ci-guidance.spec.ts`, which intercepts the optional `ci-guidance` read
(and its detection context) with contract fixtures until that backend endpoint
lands. They assert:

| Area | What is exercised |
| --- | --- |
| Overview | Real `GET /api/v1/workspace`, `/overview`, and `/evidence` results; status, blockers, summary, next action. |
| Setup | Real four-phase stepper and task text; no credential inputs in the page. |
| Evidence | Real evidence rows from readiness/trust/admission data; drawer open and Escape close; no freshness claim or time filter the local console cannot prove. |
| Trust | Real reviewer, root, policy, and credential panels; handoff drawer and Escape close. |
| Instance Operations | Real `GET /api/v1/meta` and R3 checks; bind/network/read-only boundary. |
| Detection / verification | Read-only automatic “验证配置（自动）” summary on detection and Prepare: populated/missing fields, `ready:false`, missing test (`R0/shadow` guidance), runner unbound/incompatible, local-unhosted, source badges, collapsed advanced details, and no branch/input duplication. |
| CI 验证 guidance | Read-only “CI 验证” summary on detection and Prepare: existing checks with `待绑定`/`已有候选` and no protection claims; missing CI actions `生成推荐验证工作流`/`使用外部 CI`/`稍后配置`; missing without tests shows `R0/shadow，R2 不启用` and offers no workflow; GitLab candidate prerequisites/requires; Gerrit unsupported guidance with no fake generate button; preview drawer shows path/full YAML/warning `预览不会写入任何文件`, copy without writes, and write action only when `write_supported` and a backend write action are present. |
| CI binding and observation | `ci-binding.spec.ts` starts the real server with offline CI/env fakes: candidate checks stay separate from observed checks with exact repo/branch/head SHA; preview→confirm uses a token and local state only; observation shows real fake check-run evidence; no-auth shows Chinese `等待 GitHub 认证` without claiming observed; transport errors are Chinese without raw codes/markers; GitLab and no-candidate states hide bind and show concrete blockers; no protection/R2 claims. |
| Admission environment sync | `environment-sync.spec.ts` starts the real server with offline CI/env fakes and markers: secret names show available/missing/synced; local GitHub CLI auth is `预览时检查` then `可用`/`不可用`; preview→confirm uses a token, reruns idempotently, handles missing signing secrets as `部分同步`, disables confirm when a required App secret is missing, disables preview on GitLab, and never leaks secret values or claims protection/R2. |
| Config repair | `config-repair.spec.ts` starts the real server against temporary placeholder checkouts: the repair plan preview shows exact before/after commands and remaining root/apps blockers without writing; confirm posts the preview token, writes only the profile phase command fields, preserves root/apps files, refreshes detection/setup, and leaves blockers/R2 gated; no verified suggestion disables the action with a Chinese reason; tampered tokens return a Chinese error with no write; no token/secret inputs or protection claims. |
| Repositories and Help | Real `/api/v1/workspace` table and `/api/v1/meta` help/terms page, with no checkout path or session token in the rendered view. |
| Empty repository | A valid git checkout with no `change-harness.yaml`; real `unconfigured` state and empty-page behavior. |
| Keyboard | Skip link, Enter navigation, Escape dialogs, restored focus; sidebar controls keep accessible names when collapsed. |
| Fatal recovery | A real failed workspace load renders the fatal state and its retry control recovers the view. |
| Layout | No horizontal overflow at 1440×1024 and true 1280×800. |
| Console health | The auto console fixture fails any test that emits a browser console error or uncaught page error. |
| axe | Strict serious/critical gate on every page, the evidence drawer, and a dark-mode pass at 1280×800. |

### Real Remote UI (`services/control-plane`)

`production/remote-console.spec.ts` imports the production `RemoteUI` router and
page renderers and serves them with the production FastAPI app on loopback. It
injects deterministic read-only data through the same provider seams used by
`services/control-plane/tests/test_control_plane_web.py`, and issues a real
signed session through the production OAuth adapter. The browser receives that
session as the real `__Host-ch_session` cookie.

The specs cover:

| Area | What is exercised |
| --- | --- |
| Login | Real `/ui/login` landing page, the real `/ui/login/start` redirect to GitHub OAuth, and dark-mode layout. |
| Dashboard | Protection conclusion, status badges, publication summary, evidence summary. |
| Protection honesty | Good reviewer/grant/verification statuses with an empty evidence set render `待验证`, never `保护已生效`. |
| Config | Read-only configuration table with no text inputs or textarea; secret-looking keys, token values, private-key markers, and absolute paths are redacted. |
| Evidence | Evidence records, hrefs, digests, summary cards, and the empty state. |
| Audit | Tenant-scoped audit events. |
| Publication | Publication requests, publisher outcome, digests, and recent decisions. |
| Context | Tenant, repository, operator, read-only badge, and `aria-current` navigation on every page. |
| Error pages | Real 401, tenant-denied 403, and store-unavailable 503 pages in dark mode. |
| Layout | No horizontal overflow at 1440×1024 and true 1280×800. |
| Console health | The auto console fixture fails any test that emits a browser console error or uncaught page error. |
| axe | Strict serious/critical gate on every page, the login/error pages, and a dark-mode pass at 1280×800. |


## Live-auth boundary

A live authenticated Remote UI cannot be started in this repository's CI
without a real GitHub OAuth app, an HTTPS callback, and real client secrets.
The browser suite therefore stops at the real server-rendered fixture path
described above:

- the login **page** and login **start** route are the production routes;
- the session is a real signed production session, not a fake cookie;
- the OAuth authorization-code **exchange** with GitHub and the HTTPS callback
  are not exercised;
- no fake login page or fake authentication endpoint is added to the product.

Everything after authentication is rendered by the real `RemoteUI` code from
injected read-only data, so dashboard, config, evidence, audit, publication,
tenant/repository/operator visibility, and accessibility are covered against
production rendering.

## axe gate

The accessibility specs are strict: any `serious` or `critical` violation fails
the test, including violations in shared shell chrome that appears on every
page. There is no baseline, allowlist, or disabled rule.

Against the current prototype all seven prototype specs pass. The prototype fix
`3f6ebc1` replaced the invalid `role="tablist"`/plain-button combination with a
labelled navigation and moved the light `--faint` token to `#667069`, clearing
the critical `aria-required-children` and serious `color-contrast` findings.

The real local and remote suites are also strict. They run the same
serious/critical gate in light and dark (`prefers-color-scheme: dark`) mode, at
both 1440×1024 and 1280×800. If a violation returns, fix the production UI or
its tokens rather than adding a baseline, allowlist, or disabled rule.

Remote primary buttons now use the `--accent-ink` token, so dark-mode axe is
clean on `/ui/login`, `/ui/`, and the 503 retry page.

## Console gate

Both `fixtures/ui.ts` and `fixtures/production.ts` install an **auto** fixture
that listens for `console` error messages and `pageerror` events on every test.
The fixture asserts the captured list is empty during teardown, so a test cannot
opt out by not naming the fixture. A browser regression fails the test even when
the test's own assertions pass.

## Prototype evidence filtering

The prototype filters the evidence table by the four visible types (全部, 就绪,
验证, 信任) and exposes `aria-pressed` on the chips. The browser spec asserts the
visible row count after each selection, so a chip that does nothing fails.

## Layout

```text
tests/ui/
  package.json
  package-lock.json
  playwright.config.ts             # prototype, static server
  playwright.production.config.ts  # real local + remote, no static server
  fixtures/
    static-server.mjs              # dependency-free server for the prototype
    ui.ts                          # prototype console guard/nav/viewport/axe helpers
    production.ts                  # Python fixture launcher + production helpers
    local_ui_fixture.py            # temp checkout + real `ch ui` subprocess
    remote_ui_fixture.py           # real RemoteUI + local authenticated server
  specs/                           # prototype specs
    accessibility.spec.ts
    console.spec.ts
    evidence.spec.ts
    mode.spec.ts
    overview.spec.ts
    seats.spec.ts
    setup.spec.ts
  production/                      # real production specs
    local-console.spec.ts
    local-empty.spec.ts
    remote-console.spec.ts
  README.md
```

`node_modules/`, `test-results/`, `playwright-report/`, and `blob-report/` are
ignored and must not be committed.
