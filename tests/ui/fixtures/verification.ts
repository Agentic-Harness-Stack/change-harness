export const DETECTION_BASE = {
  schema: "change-harness/repo-detection/v0.1",
  repo: { id: "ui-fixture", full_name: "acme/demo", path: "demo", source: "hosted" },
  host: "github.com",
  visibility: "public",
  default_branch: "main",
  current_branch: "feature/verification-config",
  dirty: true,
  language: "Python",
  test_command: "python -m pytest",
  ci_checks: ["test", "lint"],
  change_harness: {
    configured: false,
    root: false,
    reviewer_count: 0,
    apps: [],
    protected_branch: "main"
  },
  next_action: "start_setup"
};

export const VERIFICATION_DETECTION = {
  ...DETECTION_BASE,
  verification: {
    runtime: { language: "python", versions: ["3.11", "3.12"], source: "pyproject" },
    dependency_manager: "uv",
    lockfiles: [
      {
        path: "uv.lock",
        digest: "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
      }
    ],
    commands: { test: "uv run pytest", build: "uv build", static: "uv run ruff check ." },
    matrix: [{ python: "3.11" }, { python: "3.12" }],
    ci_checks: ["test (3.11)", "test (3.12)"],
    ready: true,
    reason: null
  },
  runner: { status: "unbound", selector: [], reason: null }
};

export const VERIFICATION_MISSING_TEST = {
  ...VERIFICATION_DETECTION,
  verification: {
    ...VERIFICATION_DETECTION.verification,
    commands: { test: null, build: "uv build", static: "uv run ruff check ." },
    ready: false,
    reason: "no test command found in config, CI workflows, or project files"
  }
};

export const VERIFICATION_NOT_READY = {
  ...VERIFICATION_DETECTION,
  verification: {
    ...VERIFICATION_DETECTION.verification,
    ready: false,
    reason: "Python version not found in pyproject.toml, .python-version, or CI matrix"
  }
};

export const VERIFICATION_RUNNER_INCOMPATIBLE = {
  ...VERIFICATION_DETECTION,
  runner: {
    status: "incompatible",
    selector: ["linux", "python-3.10"],
    reason: "runner 的 Python 版本不满足要求"
  }
};

export const VERIFICATION_LOCAL_UNHOSTED = {
  ...VERIFICATION_DETECTION,
  repo: { ...VERIFICATION_DETECTION.repo, full_name: "local/demo", source: "local" },
  host: null
};

export const PPT_FORGE_PLACEHOLDER_DETECTION = {
  ...DETECTION_BASE,
  repo: { id: "ui-fixture", full_name: "ralf003/PPTForge", path: "PPTForge", source: "hosted" },
  default_branch: "main",
  current_branch: "main",
  dirty: false,
  language: "Python",
  test_command: "REPLACE_WITH_TEST_COMMAND",
  ci_checks: ["quality (3.11)", "quality (3.12)", "quality (3.13)", "change-harness/verdict"],
  change_harness: {
    configured: true,
    root: true,
    reviewer_count: 0,
    apps: ["REPLACE_WITH_YOUR_ADJUDICATOR_SLUG", "REPLACE_WITH_YOUR_MERGER_SLUG"],
    protected_branch: "main",
    template_issues: [
      {
        field: "profiles/change-harness.json",
        message: "profile contains REPLACE_WITH_STATIC_COMMAND and REPLACE_WITH_TEST_COMMAND"
      },
      {
        field: "root/lightweight-policy.json",
        message: "root policy contains REPLACE_WITH_ROOT_FINGERPRINT"
      },
      {
        field: "root/apps.yaml",
        message: "apps template contains REPLACE_WITH_YOUR_ADJUDICATOR_SLUG"
      },
      {
        field: "root/authority.yaml",
        message: "authority template contains REPLACE_WITH_ROOT_PRINCIPAL"
      },
      {
        field: "root/trustees.yaml",
        message: "trustees template contains REPLACE_WITH_TRUSTEE_KEY"
      }
    ]
  },
  verification: {
    runtime: { language: "python", versions: ["3.11", "3.12", "3.13"], source: "ci-matrix" },
    dependency_manager: "pip",
    lockfiles: [],
    commands: {
      test: "REPLACE_WITH_TEST_COMMAND",
      build: null,
      static: "REPLACE_WITH_STATIC_COMMAND"
    },
    matrix: [{ python: "3.11" }, { python: "3.12" }, { python: "3.13" }],
    ci_checks: ["quality (3.11)", "quality (3.12)", "quality (3.13)"],
    ready: false,
    reason: "test command contains placeholder; static command contains placeholder",
    missing: [
      {
        code: "command_placeholder",
        field: "commands.test",
        message: "test command still contains REPLACE_WITH_TEST_COMMAND"
      },
      {
        code: "command_placeholder",
        field: "commands.static",
        message: "static command still contains REPLACE_WITH_STATIC_COMMAND"
      },
      {
        code: "runner_unbound",
        field: "runner",
        message: "execution environment is not bound"
      }
    ],
    suggestions: {
      static: "ruff check src tests && mypy src",
      test: "pytest",
      build: "pptforge build examples/sample_spec.yaml -o build/sample.pptx",
      source: ".github/workflows/ci.yml"
    }
  },
  runner: { status: "unbound", selector: [], reason: null }
};

export const VERIFICATION_CLEAN_CONFIG = {
  ...VERIFICATION_DETECTION,
  change_harness: {
    configured: true,
    root: true,
    reviewer_count: 3,
    apps: ["adjudicator", "merger"],
    protected_branch: "main",
    template_issues: []
  },
  verification: {
    ...VERIFICATION_DETECTION.verification,
    commands: {
      test: "pytest",
      build: "python -m build",
      static: "ruff check src tests && mypy src"
    },
    ready: true,
    reason: null,
    missing: [],
    suggestions: { static: null, test: null, build: null, source: null }
  },
  runner: {
    status: "compatible",
    selector: ["linux", "python-3.12"],
    reason: null
  }
};

export const VERIFICATION_MISSING_SUGGESTIONS = {
  ...VERIFICATION_DETECTION,
  change_harness: {
    configured: true,
    root: true,
    reviewer_count: 0,
    apps: [],
    protected_branch: "main",
    template_issues: []
  },
  verification: {
    ...VERIFICATION_DETECTION.verification,
    commands: { test: null, build: null, static: null },
    ready: false,
    reason: "no test command found in config, CI workflows, or project files",
    missing: [
      {
        code: "missing_test_command",
        field: "commands.test",
        message: "no test command found in config, CI workflows, or project files"
      },
      {
        code: "missing_static_command",
        field: "commands.static",
        message: "no static command found in config, CI workflows, or project files"
      },
      {
        code: "runner_unbound",
        field: "runner",
        message: "execution environment is not bound"
      }
    ]
  },
  runner: { status: "unbound", selector: [], reason: null }
};

export const ROOT_APPS_PLACEHOLDER_DETECTION = {
  ...VERIFICATION_CLEAN_CONFIG,
  change_harness: {
    ...VERIFICATION_CLEAN_CONFIG.change_harness,
    apps: ["REPLACE_WITH_YOUR_ADJUDICATOR_SLUG", "REPLACE_WITH_YOUR_MERGER_SLUG"],
    template_issues: [
      {
        field: "root/lightweight-policy.json",
        message: "root policy contains REPLACE_WITH_ROOT_FINGERPRINT"
      },
      {
        field: "root/apps.yaml",
        message: "apps template contains REPLACE_WITH_YOUR_ADJUDICATOR_SLUG"
      }
    ]
  }
};
