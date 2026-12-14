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
