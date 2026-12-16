export const CI_GUIDANCE_SCHEMA = "change-harness/ci-guidance/v0.1";

const PREVIEW_ACTIONS = [
  { id: "generate_workflow", label: "生成推荐验证工作流", enabled: true },
  { id: "use_external_ci", label: "使用外部 CI", enabled: true },
  { id: "configure_later", label: "稍后配置", enabled: true }
];

export const CI_GUIDANCE_EXISTING = {
  schema: CI_GUIDANCE_SCHEMA,
  platform: "github",
  status: "existing",
  existing_checks: ["test (3.12)", "lint"],
  candidate: null,
  actions: [],
  reason: "检测到已有工作流检查；尚未绑定为必需检查。"
};

export const CI_GUIDANCE_MISSING_CANDIDATE = {
  schema: CI_GUIDANCE_SCHEMA,
  platform: "github",
  status: "missing",
  existing_checks: [],
  candidate: {
    id: "github-verify",
    path: ".github/workflows/change-harness-verify.yml",
    content: [
      "name: Verify",
      "on:",
      "  pull_request:",
      "jobs:",
      "  test:",
      "    runs-on: ubuntu-latest",
      "    steps:",
      "      - uses: actions/checkout@v4",
      "      - run: uv run pytest",
      ""
    ].join("\n"),
    prerequisites: ["仓库已启用 GitHub Actions", "测试命令可在本地运行"],
    requires: ["测试命令：uv run pytest", "检查名称：test"],
    write_supported: false
  },
  actions: PREVIEW_ACTIONS,
  reason: "未发现现有 CI 工作流。"
};

export const CI_GUIDANCE_GITLAB_PREREQUISITES = {
  schema: CI_GUIDANCE_SCHEMA,
  platform: "gitlab",
  status: "missing",
  existing_checks: [],
  candidate: {
    id: "gitlab-verify",
    path: ".gitlab-ci.yml",
    content: [
      "stages:",
      "  - test",
      "verify:",
      "  stage: test",
      "  script:",
      "    - npm test",
      ""
    ].join("\n"),
    prerequisites: [
      "确认 GitLab Runner 可用并带有可用标签",
      "在项目设置中确认合并请求流水线可运行"
    ],
    requires: ["测试命令：npm test", "在 GitLab 分支保护中手动绑定检查"],
    write_supported: false
  },
  actions: PREVIEW_ACTIONS,
  reason: "未发现现有 GitLab CI 配置。"
};

export const CI_GUIDANCE_GERRIT_UNSUPPORTED = {
  schema: CI_GUIDANCE_SCHEMA,
  platform: "gerrit",
  status: "unsupported",
  existing_checks: [],
  candidate: null,
  actions: [
    { id: "generate_workflow", label: "生成推荐验证工作流", enabled: true },
    { id: "use_external_ci", label: "使用外部 CI", enabled: true },
    { id: "configure_later", label: "稍后配置", enabled: true }
  ],
  reason: "Gerrit 不支持生成托管 CI 工作流，请绑定外部 CI。"
};

export const CI_GUIDANCE_MISSING_NO_TESTS = {
  schema: CI_GUIDANCE_SCHEMA,
  platform: "github",
  status: "missing",
  existing_checks: [],
  candidate: null,
  actions: [
    { id: "generate_workflow", label: "生成推荐验证工作流", enabled: true },
    { id: "use_external_ci", label: "使用外部 CI", enabled: true },
    { id: "configure_later", label: "稍后配置", enabled: true }
  ],
  reason: "未检测到测试命令或验证要求。"
};

export const CI_GUIDANCE_MISSING_WRITABLE = {
  ...CI_GUIDANCE_MISSING_CANDIDATE,
  candidate: {
    ...CI_GUIDANCE_MISSING_CANDIDATE.candidate,
    write_supported: true
  },
  actions: [
    { id: "generate_workflow", label: "生成推荐验证工作流", enabled: true },
    { id: "write_candidate", label: "写入推荐工作流", enabled: true },
    { id: "use_external_ci", label: "使用外部 CI", enabled: true },
    { id: "configure_later", label: "稍后配置", enabled: true }
  ]
};
