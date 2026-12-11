# Prototype flows

## 1. Local first run

1. Repositories empty: “暂无仓库”; primary “添加仓库”.
2. Add repository modal: local path; optional owner/name.
3. Overview 未配置: reason, primary “开始接入”.
4. Setup step 1: verify local checkout/config/profile; scaffold preview.
5. Step 2: install App/browser handoff; create environment/secrets via terminal
   handoff; re-check.
6. Step 3: root and reviewer handoff; re-check.
7. Step 4: required check/canary/verify; generate protection snapshot.
8. Overview 保护已生效: evidence summary, next action “查看证据”.

Failure branches:

- Step verification fails → inline error, exact fix, retry.
- Secret/root required → handoff card, never a browser field.
- Snapshot expired → Overview 需要处理; re-verify.

## 2. Local blocked / fix

1. Overview 需要处理, top blocker.
2. Open blocker drawer: evidence, impact, fix.
3. Handoff to terminal/browser.
4. “I ran it, re-check”.
5. State returns to 待验证 or 保护已生效.

## 3. Extend reviewer seats

1. Trust page shows the minimum three seats.
2. “添加席位” tile/action opens the seat extension flow.
3. New seat requires name, owner, public key handoff, and test.
4. Update review policy/quorum; re-check trust evidence.
5. Do not remove a seat that is required by the current quorum without a policy update.

## 4. Local evidence audit

1. Evidence page: three summaries.
2. Filter by type/time/status.
3. Open evidence row drawer.
4. Inspect proof, source, freshness, limitation.
5. Move to Trust if the gap is reviewer/root-related.

## 5. Remote operator

1. Login with GitHub.
2. Tenant context bar: tenant/repository/operator.
3. Repositories (tenant-scoped, read-only).
4. Overview read-only; no setup writes.
5. Evidence read-only.
6. Instance Operations (operator capability): R3/canary/policy/health.
7. Trust read-only.

## 6. Remote errors

- Tenant denied/403: reason + contact path; no navigation.
- Expired session: re-login; preserve return target.
- Store/service unavailable: retry + diagnostic code; never a fake empty state.
- Unknown repository: no data; safe back link.

## Prototype links

Open `prototype/index.html`:

- Toggle 本地/远程 in the context bar.
- Use tabs for Overview/Setup/Evidence/Trust/Instance Operations.
- Use the stepper in Setup.
- Open blocker/evidence drawers.
- Add repository modal.

The prototype is data-mock and does not call a backend.
