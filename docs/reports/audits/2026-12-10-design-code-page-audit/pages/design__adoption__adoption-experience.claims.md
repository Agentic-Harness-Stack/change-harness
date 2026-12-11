# Page audit: docs/design/adoption/adoption-experience.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (2026-12-07 historical friction snapshot, 2026-12-10 current-state correction, target Tier 2/3/4 design)
Audit state: claims-extracted
Doc reader: batch3-doc-1 (Doc Reader)
Code verifier: pending

## Scope notes

- Header: design proposal, partially implemented, with Tier 0/1 not closed; v0.1 still does not implement a hosted control plane (ADR 0040); final-state target is a same-repository service package/runtime (ADR 0041/0043), not cut over.
- The top correction (2026-12-10) explicitly supersedes parts of Section 1 and says Section 1 is a historical 2026-12-07 friction snapshot; the Tier 2/3/4 plan remains target.
- Claim IDs are page-local (`A` prefix). No code agreement was assessed; evidence names candidate surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| A1 | "release workflows now exist, `ch ui` has previewed scaffold/workspace writes, and the CLI has additional commands (`ui`, `protection`, `reviewer setup`, `server`, `adopt`, `r3`, `pin`)." (L3) | status/commands | current (2026-12-10 correction) | candidate: `.github/workflows/`; `src/change_harness/cli/main.py` | pending | Verify each named CLI command and release workflows exist. |
| A2 | "状态：设计提案（部分实现；Tier 0/1 仍未闭环），2026-12-07。" (L6) "v0.1 仍不实现 hosted control plane（ADR 0040）" (L7) | status/authority | current | candidate: ADR 0040; Tier 0/1 implementation status | pending | Final-state target is same-repo service (ADR 0041/0043) but not cut over (L7-9). |
| A3 | "先克隆仓库，创建 Python 3.12 虚拟环境，`pip install .`；包不在 PyPI，根 `Dockerfile` 的未构建 proposal 已移除；唯一产品镜像是 [deploy/control-plane/Dockerfile]" (L19-21) | path/install | historical (2026-12-07 snapshot) | candidate: `pyproject.toml`; `deploy/control-plane/Dockerfile`; PyPI | pending | Correction says release workflows now exist; re-check install/distribution state. |
| A4 | "2 个 GitHub App 手工创建（10–15 分钟）、10 个 secret、离线 root ceremony、ruleset；`ch onboard` 只做 scaffold/audit，明确不联网、不创建 App、不碰 key（`src/change_harness/onboard.py:1-33`）。" (L26-28) | counts/behavior | historical (2026-12-07 snapshot) | candidate: `src/change_harness/onboard.py:1-33`; `docs/operations/start/github-app-setup.md`; `docs/operations/start/bootstrap.md` | pending | Counts: 2 Apps, 10 secrets. |
| A5 | "**G1**：60 秒内看见允许、拒绝、回执、篡改失败... **G2**：10 分钟内在真实 PR 上看见风险报告... **G3**：约 30 分钟完成 R0 enforce，只保留 2 次 App 安装点击 + 1 次 root 恢复确认" (L129-132) | timing/commands | target | candidate: `ch demo`; `ch observe`; `ch onboard --tier shadow`; `ch onboard` | pending | Tier table also maps Tier 0/1/2/3 to `ch demo`, `ch observe`/`ch doctor`, `ch onboard --tier shadow`, `ch onboard` (L35-38). |
| A6 | "`cli.py` 的子命令表：`verify/why/observe/self-review/runtime/profile/verify-profile/consume/consumer-apply/bootstrap/plan/apply/doctor/onboard/version/root`（`src/change_harness/cli/main.py`）" (L83) | commands/path | historical (2026-12-07 snapshot) | candidate: `src/change_harness/cli/main.py` | pending | Correction A1 adds `ui`, `protection`, `reviewer setup`, `server`, `adopt`, `r3`, `pin`. |
| A7 | "`ch observe` 只给风险摘要 \| `src/change_harness/audit.py`；在本仓库输出 `BLOCKED` + `risk C0`" (L84) | behavior/path | historical (2026-12-07 snapshot) | candidate: `src/change_harness/audit.py` | pending | Check current observe status output for this repo. |
| A8 | "现有 shadow 发布的是 `change-harness/verdict` success" (L86) | live status | historical (2026-12-07 snapshot) | candidate: `.github/workflows/change-harness-verdict.yml` 第 195–207 行 | pending | Target requirement A17 says shadow must never emit `change-harness/verdict` success. |
| A9 | "10 个 secret 由独立 operator 脚本上传" (L97) | count/path | historical (2026-12-07 snapshot) | candidate: `docs/operations/start/bootstrap.md` 第 46–57、66–99 行; `scripts/bootstrap.py` | pending | Ten-secret allowlist is enumerated in bootstrap.md. |
| A10 | "required check 名字不一致：代码是 `change-harness/verdict`，部分文档写 `<adjudicator-slug>/verdict`" (L114) | config/path | historical (2026-12-07 snapshot) | candidate: `gate/github/check_run.mjs:7`; `src/change_harness/github_settings.py` `REQUIRED_CHECK`; `docs/operations/start/consumer-root.md` 第 319–327 行 | pending | Consistency check across code and docs. |
| A11 | "`ch demo` 必须复用生产裁决模块（policy / verification / permit / ledger / verify），只把 forge、时钟、密钥合成化" (L54-56) | behavior/authority | target | candidate: `src/change_harness/demo.py`; `change_harness.policy`; `change_harness.verification`; `change_harness.permit`; `change_harness.ledger`; `change_harness.verify` | pending | Demo must not reimplement rules. |
| A12 | "`ch onboard` 是 `discover → scaffold → environment → apps → signing-keys → root → rules → canary → report` 的 plan/apply/verify 状态机，可恢复、幂等、每步有观测。" (L57-59) | order/behavior | target | candidate: `src/change_harness/onboarding/` (`state.py`, `stages.py`, `plan.py`); `src/change_harness/onboard.py` | pending | Verify stage set and order. |
| A13 | "状态文件：`.change-harness/state/onboard.json`（已在 `.gitignore` 的 `.change-harness/state/` 下），schema `change-harness/onboarding-state/v0.1`" (L480-482) | path/schema | target | candidate: `.change-harness/state/`; `.gitignore`; onboarding state writer | pending | None of this exists per page's own "new modules" framing. |
| A14 | "创建 `admission`（若不存在），`deployment_branch_policy` 只允许 `main`，`can_admins_bypass: false`。" (L602-603) | config | target | candidate: `src/change_harness/github_settings.py`; environment API client | pending | Existing mismatch must fail closed (L604). |
| A15 | "上传 4 个 secret：`CHANGE_HARNESS_EVIDENCE_KEY/PASSWORD`、`CHANGE_HARNESS_PERMIT_KEY/PASSWORD`。" (L614-616) "`apps` 阶段上传 6 个 App secret：`CHANGE_HARNESS_APP_ID`、`..._INSTALLATION_ID`、`..._APP_PRIVATE_KEY`，以及 `CHANGE_HARNESS_MERGER_*` 三个。" (L623-625) | count/permissions | target | candidate: `scripts/bootstrap.py` allowlist; onboarding signing-keys stage | pending | 4 signing + 6 App = 10 total. |
| A16 | "ch onboard apply --stage root --kit /media/usb/root-kit.json" (L642) "ch root ceremony --kit /media/usb/root-kit.json --out /secure/root" (L648) "ch onboard apply --stage root --import /media/usb/root-result.json" (L655) | command/order | target | candidate: `src/change_harness/onboarding/root_kit.py`; `src/change_harness/root/root_sign.py`; `ch root` CLI | pending | Three-step kit -> offline ceremony -> import order. |
| A17 | "**统一 required check 名字为 `change-harness/verdict`**。" (L672) | config | target | candidate: `gate/github/check_run.mjs:7`; `src/change_harness/github_settings.py` `REQUIRED_CHECK` | pending | Docs must stop using `<adjudicator-slug>/verdict`. |
| A18 | "\| 2 \| 用法错误 / 不可 onboard 的树（`root/self-hosted.json`） \|" (L843) | exit codes | target | candidate: `src/change_harness/onboarding/errors.py`; CLI exit handling | pending | Table also assigns 0 = satisfied/deferred, 1 = stage failure, 3 = unavailable/prerequisite missing, 4 = conflict (L841-845). |
| A19 | "`ch support-bundle --out support.zip`" (L969) "默认不自动上传；用户自己附到 issue。v0.1 不做遥测。" (L976) | command/status | target | candidate: support-bundle command; telemetry config | pending | Bundle contents at L970-974. |
| A20 | `"checks": "write", "contents": "read", "pull_requests": "read", "metadata": "read"` (L550-555) and `"checks": "read", "contents": "write", "pull_requests": "write", "actions": "read", "metadata": "read"` (L563-569) | permissions/schema | target | candidate: GitHub App manifest flow; adjudicator and merger permission validation | pending | Adjudicator and merger permissions are deliberately non-overlapping. |

## Findings

- The page is explicitly staged: A3, A4, A6-A10 come from the self-declared 2026-12-07 historical friction snapshot and are partly superseded by A1's 2026-12-10 correction; A5, A11-A20 are target design.
- A8 (shadow publishing `change-harness/verdict` success) directly motivates the target rule in A17 and the Tier 2 rule that shadow never occupies the verdict name; a verifier should check current workflow behavior separately from the target requirement.
- A10 records a doc/code required-check naming mismatch; A17 makes the unified name normative.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: A13-A16, A18-A20 describe modules and commands the page itself lists as not yet built.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to check the CLI subcommand table, release workflows, `ch demo` module reuse, onboarding state/schemas, exit codes, and required-check naming against A1-A20.
