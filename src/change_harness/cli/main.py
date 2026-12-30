"""Minimal CLI surface for the design-stage skeleton."""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import importlib.util
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from .. import __version__
from . import repo_root
from .. import resources
from .audit import AuditError, error_document, explain_decision, observe_repo
from ..verification.ledger import (
    LocalLedger,
    check_ledger_text,
    load_signing_key,
    parse_trusted_keys,
)
from ..policy import PolicyError
from ..report import build_report, write_report
from ..verification.runtime import run_runtime
from ..review.self_review import check_self_review, load_agent_email_map
from ..verification.signature import CosignVerifier
from ..verification.verification import load_profile, plan as plan_verification
from ..verification.verify_profile import failure_errors, run_profile
from ..verification.verify import (
    load_live_bindings,
    load_live_bindings_lightweight,
    strict_json_loads,
    verify_documents,
)


def _read(path: Path) -> tuple[bytes, dict]:
    data = path.read_bytes()
    # Fail closed on ambiguous JSON: duplicate keys and non-finite constants
    # make the signed bytes and the parsed object mean different things to
    # different readers. A ValueError here must be caught by the caller and
    # surfaced as a structured refusal, never as a last-wins decision.
    return data, strict_json_loads(data.decode("utf-8-sig"))


def _live_trust_bindings(args: argparse.Namespace) -> tuple[dict | None, list[str]]:
    """Load the live anchors, failing closed as a verification error.

    A missing or unreadable anchor set means the permit cannot be shown to be
    current, so the report must carry that error rather than silently skipping
    the comparison.
    """

    try:
        if args.lightweight_policy is not None:
            return load_live_bindings_lightweight(args.lightweight_policy), []
        return load_live_bindings(args.gates, args.revocations), []
    except (ValueError, OSError, TypeError, AttributeError) as exc:
        # A malformed lightweight policy fails closed in more ways than a
        # missing file: `load_live_bindings_lightweight` raises TypeError for a
        # non-int epoch and AttributeError when the JSON top level is not an
        # object (`policy.get(...)`). Both are trust-anchor failures, so the
        # report must carry them as a verification error rather than let the
        # traceback escape before any report is written.
        return None, [f"live trust anchors unavailable: {exc}"]


def _verify_signature(
    payload: bytes,
    bundle: Path | None,
    public_key: Path | None,
    key_digest: str | None,
    cosign: str,
    label: str,
) -> tuple[bool, list[str]]:
    if bundle is None:
        return False, []
    if public_key is None:
        return False, [f"{label} signature bundle requires a public key"]
    if not key_digest:
        return False, [f"{label} signature bundle requires a trusted public key digest"]
    result = CosignVerifier(public_key, cosign, key_digest).verify_bytes(payload, bundle)
    if result.ok:
        return True, []
    return False, [f"{label} signature verification failed: {result.detail}"]


def _parse_ledger_trusted_keys(values: Sequence[str]) -> dict[str, str]:
    return parse_trusted_keys(values)


def _ledger_key_material(
    args: argparse.Namespace, *, require_signing: bool
) -> tuple[Any | None, dict[str, str] | None]:
    """Load the optional ledger signing key and the trusted key set.

    The signing key is a passphrase-encrypted file in the same envelope as the
    local root key. It is deliberately separate from the root key: consuming a
    permit must not require the offline root. The signer's public key is always
    trusted; additional keys cover records written by earlier signers.
    """

    trusted = _parse_ledger_trusted_keys(
        getattr(args, "ledger_trusted_key", []) or []
    )
    path = getattr(args, "ledger_key_file", None)
    if path is None:
        if require_signing:
            raise ValueError("--ledger-key-file is required for a signed ledger")
        return None, trusted or None
    name = getattr(
        args, "ledger_passphrase_env", "CHANGE_HARNESS_LEDGER_PASSPHRASE"
    )
    passphrase = os.environ.get(name) if isinstance(name, str) else None
    if not passphrase:
        raise ValueError(
            f"ledger passphrase environment variable {name} is not set or empty"
        )
    key = load_signing_key(path, passphrase)
    trusted.setdefault(key.key_id, key.public_key_b64)
    return key, trusted


def _open_ledger(
    args: argparse.Namespace,
    ledger_dir: Path,
    *,
    require_signing: bool = False,
) -> tuple[LocalLedger, dict[str, str] | None]:
    key, trusted = _ledger_key_material(args, require_signing=require_signing)
    if key is not None and trusted:
        ledger = LocalLedger(ledger_dir, signing_key=key, trusted_keys=trusted)
    elif key is not None:
        ledger = LocalLedger(ledger_dir, signing_key=key)
    elif trusted:
        ledger = LocalLedger(ledger_dir, trusted_keys=trusted)
    else:
        ledger = LocalLedger(ledger_dir)
    return ledger, trusted


def _ledger_epoch_floor(
    ledger_dir: Path | None, trusted_keys: Mapping[str, str] | None = None
) -> int | None:
    if ledger_dir is None:
        return None
    if trusted_keys:
        return LocalLedger(ledger_dir, trusted_keys=trusted_keys).max_epoch()
    return LocalLedger(ledger_dir).max_epoch()


_SCRIPT_MODULES: dict[str, ModuleType] = {}
_REPOSITORY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
# verify-profile defaults: the file bootstrap writes and a report beside it.
# They are resolved at execution time against the working directory, so the
# familiar `ch verify-profile --risk R0` runs in a bootstrapped consumer.
DEFAULT_PROFILE_PATH = "profiles/change-harness.json"
DEFAULT_REPORT_PATH = "verification-report.json"
# Printed with a usage error so the fix is one copy, not a documentation hunt.
VERIFY_PROFILE_EXAMPLE = (
    "ch verify-profile --file profiles/change-harness.json "
    "--cadence verify --risk R0 --out verification-report.json"
)


def _resource_anchor() -> Path:
    """A path at the historical flat-module depth for data-root resolution.

    ``resources.module_root`` assumes a top-level module under
    ``src/change_harness``. The command implementation moved one directory
    deeper into the ``cli`` package, so pass a synthetic historical path to
    keep checkout, installed-share, and frozen lookup semantics unchanged.
    """

    return Path(__file__).resolve().parents[1] / "cli.py"


def _scripts_dir(name: str) -> Path:
    """Locate ``scripts/`` in a checkout, an install, or a frozen bundle.

    Kept in lock-step with ``onboard._scripts_dir``: all three layouts are
    answered by :mod:`change_harness.resources`, so a packaged ``ch`` finds the
    scripts it execs without a source checkout. ``CHANGE_HARNESS_SCRIPTS``
    remains an explicit override for an embedding host. The error names every
    path that was tried.
    """
    found, tried = resources.locate_dir(
        "scripts",
        module_file=_resource_anchor(),
        marker=f"{name}.py",
        override=os.environ.get(resources.SCRIPTS_ENV),
    )
    if found is not None:
        return found
    raise FileNotFoundError(
        f"cannot find {name}.py; run from a change-harness source checkout "
        "or set CHANGE_HARNESS_SCRIPTS; looked in "
        + ", ".join(str(path) for path in tried)
    )


def _load_script(name: str) -> ModuleType:
    cached = _SCRIPT_MODULES.get(name)
    if cached is not None:
        return cached
    path = _scripts_dir(name) / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"change_harness_scripts_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    _SCRIPT_MODULES[name] = module
    return module


def _bootstrap_argv(args: argparse.Namespace) -> list[str]:
    argv: list[str] = []
    for value, flag in (
        (args.repo, "--repo"),
        (args.mode, "--mode"),
        (getattr(args, "layout", None), "--layout"),
        (args.autonomy, "--autonomy"),
        (args.author, "--author"),
        (args.reviewers, "--reviewers"),
        (args.profile, "--profile"),
        (args.root_mode, "--root"),
        (args.app_mode, "--app"),
        (args.runner, "--runner"),
        (args.ref, "--ref"),
        (getattr(args, "distribution_repo", None), "--distribution-repo"),
        (getattr(args, "distribution_ref", None), "--distribution-ref"),
    ):
        if value:
            argv.extend([flag, str(value)])
    trusted_runner = getattr(args, "trusted_runner", None)
    if trusted_runner is not None:
        argv.extend(["--trusted-runner", str(trusted_runner)])
    if getattr(args, "public_action", False):
        argv.append("--public-action")
    if args.dry_run:
        argv.append("--dry-run")
    if args.force:
        argv.append("--force")
    return argv


def _settings_config_from_file(path: Path):
    from ..hosts.github_settings import (
        REQUIRED_CHECK,
        ConfigError,
        load_config,
        parse_yaml,
    )

    try:
        return load_config(path)
    except ConfigError as original:
        # Fail closed: the fallback exists only to bridge a valid settings file
        # whose ``required_checks`` omit the harness verdict check. Add that
        # check to the parsed document and run it through the *same strict
        # loader* from a temporary file. Matching the original error text is
        # not enough: required_checks is validated before several other fields,
        # so a config with both a missing verdict and (for example) admin
        # bypass would otherwise be silently rebuilt with defaults. Re-running
        # strict validation preserves every legal field and still refuses
        # unknown keys, bad slugs, bad merge methods, and bypass attempts.
        text = path.read_text(encoding="utf-8-sig")
        try:
            raw = parse_yaml(text)
        except ConfigError:
            raise original
        if not isinstance(raw, Mapping):
            raise original
        checks = raw.get("required_checks")
        if not isinstance(checks, (list, tuple)) or REQUIRED_CHECK in checks:
            raise original
        corrected = dict(raw)
        corrected["required_checks"] = [*checks, REQUIRED_CHECK]
        with tempfile.TemporaryDirectory() as tmp:
            corrected_path = Path(tmp) / path.name
            corrected_path.write_text(
                json.dumps(corrected, ensure_ascii=False), encoding="utf-8"
            )
            return load_config(corrected_path)


def _settings_argv(mode: str, args: argparse.Namespace) -> list[str]:
    argv = [mode, "--config", str(args.config), "--token-env", args.token_env]
    if args.api_base:
        argv.extend(["--api-base", args.api_base])
    if args.json:
        argv.append("--json")
    return argv


def _consumer_config(root: Path) -> Mapping[str, object]:
    from ..hosts.github_settings import ConfigError, parse_yaml

    path = root / "change-harness.yaml"
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return {}
    try:
        raw = parse_yaml(text)
    except ConfigError:
        return {}
    return raw if isinstance(raw, Mapping) else {}


def _doctor_profile(
    root: Path,
    args: argparse.Namespace,
    raw: Mapping[str, object],
    repo: str,
) -> Path:
    if args.profile:
        candidate = Path(args.profile)
        if not candidate.is_absolute():
            candidate = root / candidate
        return candidate
    configured = raw.get("profile")
    if isinstance(configured, str) and configured and configured != "auto":
        return root / configured
    name = repo.split("/", 1)[-1] if "/" in repo else "change-harness"
    candidates = (
        root / "profiles" / f"{name}.json",
        root / "profiles" / "change-harness.json",
        root / "change-harness.profile.json",
        root / ".change-harness" / "profile.json",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[1]


def _run_bootstrap(args: argparse.Namespace) -> int:
    return _load_script("consumer_init").main(_bootstrap_argv(args))


# Files that mark a directory as a checkout root. Used only by the
# ``ch onboard --repo`` / ``ch doctor --repo`` cwd search; this is not the
# ``ch root policy`` cwd search.
CHECKOUT_MARKERS: tuple[str, ...] = (".git", "change-harness.yaml")


def _walk_up_for_marker(start: Path) -> Path | None:
    """Return ``start`` or its nearest ancestor that carries a marker.

    This upward search is only ever reached for an *implicit* request (no
    ``--repo``), where the cwd is the starting point: an agent running
    ``ch onboard`` from a subdirectory of its checkout means that checkout.
    """
    candidate = start.resolve()
    while True:
        if any((candidate / name).exists() for name in CHECKOUT_MARKERS):
            return candidate
        if candidate.parent == candidate:
            return None
        candidate = candidate.parent


def _classify_repo_value(explicit: str) -> Path | None:
    """Return the directory ``explicit`` names, or ``None`` if it is a name.

    One rule for both callers, so ``--repo`` cannot mean "a tree" in one place
    and "a bad owner/name" in another. A value that is an existing directory
    names that tree. A non-directory that exists, and a missing value carrying
    a separator, are both bad paths and are refused as paths. Everything else
    is the historical ``owner/name`` and returns ``None``.

    The separator test reads the argument *as typed*: judging it from the
    resolved absolute path made the same argument exit 1 on POSIX CI and 2 on
    Windows, because only one of them put a separator in the string.
    """
    candidate = Path(explicit)
    if candidate.is_dir():
        return candidate.resolve()
    if candidate.exists():
        raise RepoPathError(
            f"--repo {explicit!r} exists but is not a directory; pass a checkout "
            "directory or an owner/name"
        )
    if not _REPOSITORY_RE.fullmatch(explicit):
        has_separator = any(
            sep and sep in explicit for sep in (os.sep, os.altsep, "/", "\\")
        )
        if has_separator:
            raise RepoPathError(
                f"--repo {explicit!r} does not exist; pass an existing checkout "
                "directory or an owner/name"
            )
    return None


def _root_from_repo_argument(explicit: str | None) -> tuple[Path, str | None]:
    """Return ``(root, owner/name-or-None)`` from a ``--repo`` argument.

    The two commands share this resolution so ``ch onboard --repo`` and
    ``ch doctor --repo`` cannot disagree about which tree an argument names.

    * ``None`` -- the cwd *is* the starting point, and the upward marker search
      is allowed because the caller never named a tree.
    * an existing directory -- that directory *is* the root, full stop. An
      explicit ``--repo <dir>`` is the user's instruction about which tree to
      touch, so it must never be widened to an ancestor: a vendored drop inside
      somebody's checkout must not silently scaffold that checkout. No marker
      is required here either (ADR-less trees are legal roots); a missing one
      only means the tree's own ``change-harness.yaml`` cannot supply a repo
      name, and the name resolution warns about that instead.
    * any other string -- the historical ``owner/name`` form, rooted at the cwd.
    """
    if not explicit:
        return _walk_up_for_marker(Path.cwd()) or Path.cwd().resolve(), None
    directory = _classify_repo_value(explicit)
    if directory is not None:
        return directory, None
    # The owner/name form names a repository, not a tree: the tree has to come
    # from where the command runs. Rooting it at an unrelated cwd would onboard
    # whatever directory happened to be current, so the same marker rule the
    # implicit case uses applies here, and its refusal is reported as such.
    return _walk_up_for_marker(Path.cwd()) or _refuse_marker_free_cwd(), explicit


def _refuse_marker_free_cwd() -> Path:
    """Refuse to treat a marker-free cwd as the repository for ``owner/name``."""
    raise RepoPathError(
        "no repository root found in the current directory or any parent: "
        "an owner/name --repo needs a tree to onboard, so run it from inside a "
        "checkout (one with change-harness.yaml or .git) or pass --root"
    )


def _onboard_root(
    explicit: str | None, root_flag: Path | None = None
) -> tuple[Path, str | None]:
    """Return ``(root, explicit_repo)`` for ``ch onboard``.

    ``--root`` names the tree outright when given, so it wins and ``--repo``
    is then free to be the historical ``owner/name``. Without ``--root``:
    an existing ``--repo`` directory is the root itself and is never searched
    upward; a non-directory value is the owner/name form; and with neither
    flag the cwd is the starting point, where the upward marker search is
    allowed because the caller never named a tree. See
    ``_root_from_repo_argument`` for the shared rule.
    """
    if root_flag is not None:
        # An explicit --root is an instruction, not a scan. Reuse the shared
        # resolver rather than re-implementing the exists/is-a-directory checks
        # here; ``ch root policy`` and ``ch onboard`` must not drift apart about
        # what a valid ``--root`` is.
        root = repo_root.resolve_root(explicit=root_flag, required_for="ch onboard")
        if explicit:
            # With the tree already named by --root, --repo may only be a
            # repository name. Same classifier as the standalone form, so a
            # directory here is refused as a path rather than as a bad
            # owner/name -- two commands must not describe one argument two
            # contradictory ways.
            if _classify_repo_value(explicit) is not None:
                raise RepoPathError(
                    f"--repo {explicit!r} is a directory and --root already names "
                    f"{str(root)!r}; pass --repo owner/name or drop --root"
                )
        return root, explicit
    return _root_from_repo_argument(explicit)


class RepoPathError(Exception):
    """``--repo`` named a path that cannot be used as a tree."""


class OnboardPathError(RepoPathError):
    """``ch onboard --repo`` named a path that cannot be onboarded."""


def _repo_from_directory_name(root: Path) -> str:
    """Placeholder ``owner/name`` for a tree whose repository cannot be inferred.

    A tree that was just ``git init``-ed has no remote and no
    ``change-harness.yaml``, so there is nothing to read the repository name
    from. Failing closed here would make ``ch onboard --repo <dir>`` unusable
    for exactly the new-user case the directory form exists for, so the
    directory name becomes the placeholder and the caller warns loudly.
    """
    name = root.name or "change-harness"
    return f"local/{name}"


def _resolve_onboard_repo(root: Path, raw: Mapping[str, object]) -> tuple[str, str | None]:
    """Resolve the repository for a directory-shaped ``ch onboard --repo``.

    Returns ``(repo, warning)``. The repository name is its own question with
    its own sources -- the tree's ``change-harness.yaml`` first, then the
    tree's git remotes -- and never the directory argument itself, which only
    names the *root* to onboard.
    """
    value = raw.get("repo") or raw.get("repository")
    if isinstance(value, str) and _REPOSITORY_RE.fullmatch(value.strip()):
        return value.strip(), None
    try:
        return _load_script("consumer_init").infer_repo(root), None
    except Exception:
        repo = _repo_from_directory_name(root)
        warning = (
            f"repository not inferable from {root}; using {repo.split('/', 1)[-1]!r}; "
            "set repo in change-harness.yaml"
        )
        return repo, warning


def _run_onboard(args: argparse.Namespace) -> int:
    """Run ``ch onboard``; plan by default, write only with ``--apply``."""
    from . import onboard as onboard_module
    from . import repo_root

    try:
        root, explicit_repo = _onboard_root(args.repo, getattr(args, "root", None))
    except (RepoPathError, repo_root.RepoRootError) as exc:
        print(f"ch onboard: error: {exc}", file=sys.stderr)
        return 2
    raw = _consumer_config(root)
    if explicit_repo is None:
        # A directory (or the cwd) named the root. The repository name is
        # resolved independently and degrades to a warning, not a failure.
        repo, warning = _resolve_onboard_repo(root, raw)
        if warning:
            print(f"ch onboard: warning: {warning}", file=sys.stderr)
    else:
        # owner/name form: the argument *is* the repository.
        repo = explicit_repo
    if not isinstance(repo, str) or not _REPOSITORY_RE.fullmatch(repo):
        print(
            f"ch onboard: error: repository must be owner/name, got {repo!r}; "
            "pass --repo owner/name or run from a checkout with a GitHub origin",
            file=sys.stderr,
        )
        return 2
    try:
        document = onboard_module.run(
            root,
            apply=args.apply,
            repo=repo,
            strict=args.strict,
        )
    except onboard_module.OnboardError as exc:
        print(f"ch onboard: error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        print(_onboard_human(document))
    if document.get("refused") is not None:
        # The tree cannot be onboarded at all, which is a different outcome
        # from "a stage failed": onboard.py's exit-code table calls this 2.
        return 2
    return 0 if document["ok"] else 1


def _run_ui(args: argparse.Namespace) -> int:
    """Start the read-only local console; it never writes or reads a token."""
    from ..local_ui import serve

    try:
        root, explicit_repo = _onboard_root(args.repo, getattr(args, "root", None))
    except (RepoPathError, repo_root.RepoRootError) as exc:
        print(f"ch ui: error: {exc}", file=sys.stderr)
        return 2
    raw = _consumer_config(root)
    if explicit_repo is None:
        repo, warning = _resolve_onboard_repo(root, raw)
        if warning:
            print(f"ch ui: warning: {warning}", file=sys.stderr)
    else:
        repo = explicit_repo
    if isinstance(repo, str) and repo.startswith("local/"):
        # A directory named "my repo" has no GitHub slug. The console is
        # read-only and only uses the slug as a label, so sanitize the
        # placeholder rather than refusing a checkout with a space in its name.
        repo = "local/" + (
            re.sub(r"[^A-Za-z0-9_.-]+", "-", repo[len("local/"):]).strip("-")
            or "repo"
        )
    if not isinstance(repo, str) or not _REPOSITORY_RE.fullmatch(repo):
        print(
            f"ch ui: error: repository must be owner/name, got {repo!r}; "
            "pass --repo owner/name or run from a checkout with a GitHub origin",
            file=sys.stderr,
        )
        return 2
    try:
        return serve(
            root,
            repo,
            port=args.port,
            open_browser=not args.no_open,
            workspace_path=getattr(args, "workspace", None),
        )
    except OSError as exc:
        print(f"ch ui: error: cannot start the local console: {exc}", file=sys.stderr)
        return 1


def _server_unavailable() -> int:
    """Report an absent optional server dependency without leaking paths."""
    print(
        "ch server: error: the control-plane server is not available; install "
        'it with `pip install "change-harness-control-plane[server]"`',
        file=sys.stderr,
    )
    return 2


def _run_server_check() -> int:
    """Validate the control-plane configuration without starting a server."""

    try:
        settings_module = importlib.import_module("control_plane.settings")
        readiness_module = importlib.import_module("control_plane.readiness")
    except ImportError:
        return _server_unavailable()
    settings_type = getattr(settings_module, "Settings", None)
    readiness = getattr(readiness_module, "remote_ui_readiness", None)
    if not callable(settings_type) or not callable(readiness):
        return _server_unavailable()
    try:
        config = settings_type.from_env()
    except ValueError as exc:
        print(
            json.dumps(
                {"ok": False, "check": "server", "error": str(exc)},
                indent=2,
                sort_keys=True,
            )
        )
        return 2
    except Exception:
        print(
            json.dumps(
                {
                    "ok": False,
                    "check": "server",
                    "error": "configuration is invalid",
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 2
    try:
        remote_ui = readiness(_server_check_environ())
    except ValueError as exc:
        print(
            json.dumps(
                {"ok": False, "check": "server", "error": str(exc)},
                indent=2,
                sort_keys=True,
            )
        )
        return 2
    except Exception:
        print(
            json.dumps(
                {
                    "ok": False,
                    "check": "server",
                    "error": "the Remote UI configuration is invalid",
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 2
    providers = getattr(config, "enabled_providers", None)
    enabled = list(providers()) if callable(providers) else []
    print(
        json.dumps(
            {
                "ok": True,
                "check": "server",
                "providers": enabled,
                "check_name": getattr(config, "check_name", None),
                "publish_enabled": bool(getattr(config, "publish_enabled", False)),
                "remote_ui": remote_ui,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


_NATIVE_STORE_ENV = (
    "CHANGE_HARNESS_STORE",
    "CHANGE_HARNESS_STORE_PATH",
    "CONTROL_PLANE_STORE",
)


def _server_check_environ() -> dict[str, str]:
    """Mirror the server's native store default without creating anything."""

    env = dict(os.environ)
    if any((env.get(name) or "").strip() for name in _NATIVE_STORE_ENV):
        return env
    if resources.is_frozen():
        env["CHANGE_HARNESS_STORE"] = str(resources.default_store_path(env))
    return env


def _apply_native_store_default(
    environ: MutableMapping[str, str] | None = None,
) -> str | None:
    """Give a frozen bundle its per-user SQLite store when none is configured.

    A pip install keeps today's explicit-only behavior; a native package must
    not write beside the executable and should not require the operator to set
    a path just to open the Remote UI. The directory is created lazily here,
    only for the server path (never for ``--check``), and an explicit store
    variable always wins.
    """

    env = os.environ if environ is None else environ
    if not resources.is_frozen():
        return None
    if any((env.get(name) or "").strip() for name in _NATIVE_STORE_ENV):
        return None
    path = resources.default_store_path(env)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    env["CHANGE_HARNESS_STORE"] = str(path)
    return str(path)


def _run_server(args: argparse.Namespace) -> int:
    """Start the optional control-plane app with uvicorn.

    Both the application factory and uvicorn are imported here, not at module
    load, so the ordinary CLI keeps working when the server extra is absent.
    Nothing is read from the network and no settings or secrets are echoed.
    """

    if getattr(args, "check", False):
        return _run_server_check()
    _apply_native_store_default()
    try:
        app_module = importlib.import_module("control_plane.app")
    except ImportError:
        return _server_unavailable()
    create_app = getattr(app_module, "create_app", None)
    if not callable(create_app) or getattr(app_module, "FASTAPI_AVAILABLE", True) is False:
        return _server_unavailable()
    try:
        app = create_app()
    except ImportError:
        return _server_unavailable()
    except Exception as exc:  # noqa: BLE001 - report a bounded, non-secret error
        unavailable = getattr(app_module, "FastAPIUnavailableError", None)
        if isinstance(unavailable, type) and isinstance(exc, unavailable):
            return _server_unavailable()
        # The exception text can carry configuration values or a filesystem
        # path, so only a fixed message is printed.
        print(
            "ch server: error: the control-plane application could not be "
            "created; check its configuration and dependencies",
            file=sys.stderr,
        )
        return 1
    try:
        uvicorn = importlib.import_module("uvicorn")
    except ImportError:
        return _server_unavailable()
    run = getattr(uvicorn, "run", None)
    if not callable(run):
        return _server_unavailable()
    try:
        if args.reload:
            # Reload needs an import string rather than an application object;
            # uvicorn imports the factory in its own reloader subprocess.
            run(
                "control_plane.app:create_app",
                factory=True,
                host=args.host,
                port=args.port,
                reload=True,
            )
        else:
            run(app, host=args.host, port=args.port, reload=False)
    except OSError:
        print(
            "ch server: error: the control-plane server could not start",
            file=sys.stderr,
        )
        return 1
    return 0


def _run_protection(args: argparse.Namespace) -> int:
    from . import protection

    try:
        root, explicit_repo = _onboard_root(args.repo, getattr(args, "root", None))
    except (RepoPathError, repo_root.RepoRootError) as exc:
        print(f"ch protection: error: {exc}", file=sys.stderr)
        return 2
    raw = _consumer_config(root)
    if explicit_repo is None:
        repo, warning = _resolve_onboard_repo(root, raw)
        if warning:
            print(f"ch protection: warning: {warning}", file=sys.stderr)
    else:
        repo = explicit_repo
    if not isinstance(repo, str) or not _REPOSITORY_RE.fullmatch(repo):
        print(f"ch protection: error: repository must be owner/name, got {repo!r}", file=sys.stderr)
        return 2
    repo_id = protection.repo_key(root, repo)
    if args.protection_command == "refresh":
        try:
            result = protection.refresh(
                root,
                repo,
                token_env=args.token_env,
                canary_report=args.canary_report,
                max_age_hours=args.max_age_hours,
            )
        except (protection.ProtectionError, OSError) as exc:
            print(f"ch protection: error: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(result, indent=2, sort_keys=True))
        else:
            snapshot = result["snapshot"]
            print(f"change-harness protection: repo={repo} snapshot={repo_id}")
            for check in snapshot["checks"]:
                print(f"{check['status']:<5} {check['id']}: {check['detail']}")
            print(f"expires: {snapshot['expires_at']}")
        return 0
    snapshot = protection.read_snapshot(repo_id)
    document = protection.state_for((root / "change-harness.yaml").is_file(), snapshot)
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        print(f"change-harness protection: repo={repo} state={document['state']}")
        print(document["reason"])
        if document["fresh"] and snapshot:
            print(f"checked: {snapshot['checked_at']} expires: {snapshot['expires_at']}")
    return 0


def _run_adopt(args: argparse.Namespace) -> int:
    from . import adoption
    from ..hosts import consumer_config

    if args.adopt_command != "plan":
        print("ch adopt: error: unsupported command", file=sys.stderr)
        return 2
    try:
        workflow_jobs = adoption.scan_repository(args.repo)
    except adoption.AdoptionError as exc:
        print(f"ch adopt: error: {exc}", file=sys.stderr)
        return 2
    runs = []
    for item in args.check:
        name, _, conclusion = item.partition(":")
        name = name.strip()
        if not name:
            continue
        runs.append(
            adoption.CheckRun(
                name=name,
                conclusion=(conclusion.strip() or "completed"),
            )
        )
    try:
        repo_slug = consumer_config.infer_repository(args.repo)
    except consumer_config.ConsumerConfigError:
        repo_slug = f"local/{args.repo.resolve().name}"
    document = adoption.plan(
        adoption.AdoptionInput(
            repo=repo_slug,
            branch=args.branch,
            required_checks=tuple(args.required),
            check_runs=tuple(runs),
            workflow_jobs=workflow_jobs,
            profile_digest=args.profile_digest,
        )
    )
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
        return 0
    print("change-harness adoption plan")
    print("required:")
    for item in document["required"]:
        print(f"  + {item['name']}: {item['reason']}")
    print("retire from required:")
    if not document["retire_from_required"]:
        print("  (none)")
    for item in document["retire_from_required"]:
        print(f"  - {item['name']}: {item['reason']}")
    print("advisory:")
    if not document["advisory"]:
        print("  (none)")
    for item in document["advisory"]:
        print(f"  ~ {item['name']}: {item['reason']}")
    print("conflicts:")
    if not document["conflicts"]:
        print("  (none)")
    for item in document["conflicts"]:
        print(f"  ! {item['name']}: {item['reason']}")
    return 0


def _r3_input_error(command: str, message: str) -> int:
    print(f"ch r3 {command}: error: {message}", file=sys.stderr)
    return 2


def _r3_roster(path: Path) -> object:
    """Read a roster JSON file without echoing its path or parse fragment."""

    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        raise ValueError("cannot read the --roster file") from None
    try:
        return json.loads(text)
    except ValueError:
        raise ValueError("the --roster file is not valid JSON") from None


def _r3_scope_values(values: Sequence[str]) -> list[object]:
    """Parse each ``--scope`` as JSON text or a path to a JSON file."""

    scopes: list[object] = []
    for value in values:
        candidate = Path(value)
        if candidate.is_file():
            try:
                text = candidate.read_text(encoding="utf-8-sig")
            except OSError:
                raise ValueError("cannot read a --scope file") from None
            try:
                parsed: object = json.loads(text)
            except ValueError:
                raise ValueError("a --scope file is not valid JSON") from None
        else:
            try:
                parsed = json.loads(value)
            except ValueError:
                raise ValueError(
                    "--scope must be a JSON value or a path to a JSON file"
                ) from None
        if isinstance(parsed, list):
            scopes.extend(parsed)
        else:
            scopes.append(parsed)
    return scopes


def _run_r3_provision(args: argparse.Namespace) -> int:
    from ..review import r3_provision
    from ..review.r3_seats import R3SeatsError

    missing = [
        flag
        for flag, value in (
            ("--repo", args.repo),
            ("--roster", args.roster),
            ("--grant-id", args.grant_id),
            ("--valid-from", args.valid_from),
            ("--valid-until", args.valid_until),
        )
        if not value
    ]
    if missing:
        return _r3_input_error(
            "provision", "missing required input(s): " + ", ".join(missing)
        )
    root = Path(args.root) if args.root is not None else Path.cwd()
    if not root.is_dir():
        return _r3_input_error("provision", "--root must be an existing directory")
    try:
        kit = r3_provision.build_kit(
            repo=args.repo,
            seats=_r3_roster(Path(args.roster)),
            grant_id=args.grant_id,
            valid_from=args.valid_from,
            valid_until=args.valid_until,
            scopes=_r3_scope_values(args.scope or []),
            forbidden_paths=args.forbidden_path or [],
        )
    except (r3_provision.R3ProvisionError, R3SeatsError, ValueError) as exc:
        return _r3_input_error("provision", str(exc))
    if args.confirm:
        try:
            document = r3_provision.write_kit(
                root, kit, confirm=True, force=bool(args.force)
            )
        except r3_provision.R3ProvisionError as exc:
            print(f"ch r3 provision: error: {exc}", file=sys.stderr)
            return 1
        except OSError:
            # OSError text can carry the absolute target path; report only that
            # the write failed so no filesystem path leaks into CLI output.
            print(
                "ch r3 provision: error: the candidate kit could not be written",
                file=sys.stderr,
            )
            return 1
    else:
        try:
            document = r3_provision.preview_kit(root, kit)
        except (r3_provision.R3ProvisionError, R3SeatsError) as exc:
            return _r3_input_error("provision", str(exc))
    print(json.dumps(document, indent=2, sort_keys=True))
    return 0


def _evidence_human(report: Mapping[str, object]) -> str:
    lines = [
        "hidden evidence: " + ("OK" if report.get("ok") else "FAILED"),
        f"binding digest: {report.get('binding_digest') or '(invalid)'}",
        "expected: {expected} actual: {actual}".format(
            expected=report.get("expected_count"),
            actual=report.get("actual_count"),
        ),
    ]
    for key in ("missing", "failed", "extra"):
        values = report.get(key)
        if isinstance(values, list) and values:
            lines.append(f"{key}: " + ", ".join(str(item) for item in values))
    errors = report.get("errors")
    if isinstance(errors, list):
        for error in errors:
            lines.append(f"error: {error}")
    return "\n".join(lines)


def _run_r3_evidence(args: argparse.Namespace) -> int:
    from ..verification import hidden_evidence, hidden_tests

    if args.binding is None or args.results is None:
        return _r3_input_error(
            "evidence", "missing required input(s): --binding, --results"
        )
    try:
        binding_document = json.loads(
            args.binding.read_text(encoding="utf-8-sig")
        )
    except OSError:
        return _r3_input_error("evidence", "the --binding file is unreadable")
    except ValueError:
        return _r3_input_error("evidence", "the --binding file is not valid JSON")
    try:
        results_document = json.loads(
            args.results.read_text(encoding="utf-8-sig")
        )
    except OSError:
        return _r3_input_error("evidence", "the --results file is unreadable")
    except ValueError:
        return _r3_input_error("evidence", "the --results file is not valid JSON")
    report = hidden_evidence.verify_evidence(
        binding_document, results_document, pinned_digest=args.pinned_digest
    )
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_evidence_human(report))
    if report["ok"]:
        return 0
    if hidden_tests.validate_binding(binding_document):
        return 2
    return 1


def _run_r3(args: argparse.Namespace) -> int:
    from ..hosts import consumer_config
    from ..review import r3

    if args.r3_command == "provision":
        return _run_r3_provision(args)
    if args.r3_command == "evidence":
        return _run_r3_evidence(args)
    if args.r3_command != "preflight":
        print("ch r3: error: unsupported command", file=sys.stderr)
        return 2
    root = args.repo.resolve()
    if not root.is_dir():
        print(f"ch r3: error: not a directory: {root}", file=sys.stderr)
        return 2
    if args.slug:
        slug = args.slug
    else:
        try:
            slug = consumer_config.infer_repository(root)
        except consumer_config.ConsumerConfigError:
            slug = f"local/{root.name}"
    document = r3.preflight(root, slug)
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        print(f"R3 preflight: {document['repo']}")
        print("READY" if document["ready"] else "BLOCKED")
        for item in document["checks"]:
            print(f"{item['status']:<4} {item['id']}: {item['detail']}")
            if item["status"] != "pass" and item["fix"]:
                print(f"     fix: {item['fix']}")
    return 0 if document["ready"] else 1


def _onboard_list(key: str) -> Callable[[Mapping[str, object]], list[Any]]:
    """The producer always fills these keys with lists; the JSON typed them ``object``."""
    def read(document: Mapping[str, object]) -> list[Any]:
        return cast(list[Any], document.get(key, []))
    return read


_onboard_errors = _onboard_list("errors")
_onboard_stages = _onboard_list("stages")
_onboard_files = _onboard_list("files")
_onboard_open = _onboard_list("open")


def _onboard_human(document: Mapping[str, object]) -> str:
    lines = [
        f"ch onboard ({document.get('mode')}) for {document.get('repo')}",
        f"root: {document.get('root')}",
    ]
    if document.get("refused"):
        lines.append(f"  REFUSED: {document['refused']}")
        for error in _onboard_errors(document):
            lines.append(f"  error: {error}")
        return "\n".join(lines)
    for stage_raw in _onboard_stages(document):
        stage = cast(Mapping[str, object], stage_raw)
        lines.append(
            f"  {stage['name']}: {stage['action']} - {stage['detail']}"
        )
        for path in _onboard_files(stage):
            lines.append(f"    {path}")
        for item in _onboard_open(stage):
            lines.append(f"    open: {item}")
    key = "written" if document.get("mode") == "apply" else "would_write"
    written = cast(list[Any], document.get(key, []))
    lines.append(f"{key}: {len(written)}")
    for path in written:
        lines.append(f"  {path}")
    next_actions = cast(list[Any], document.get("next", []))
    if next_actions:
        lines.append("next:")
        for action in next_actions:
            lines.append(f"  - {action}")
    lines.append("RESULT: " + ("OK" if document.get("ok") else "FAILED"))
    return "\n".join(lines)


def _run_settings(mode: str, args: argparse.Namespace) -> int:
    from ..hosts.github_settings import GitHubSettingsError, main as settings_main

    try:
        config = _settings_config_from_file(args.config)
    except (OSError, GitHubSettingsError, ValueError) as exc:
        print(f"ch {mode}: error: {exc}", file=sys.stderr)
        return 2
    return settings_main(_settings_argv(mode, args), settings_config=config)


def _add_workflow_drift_check(result: dict[str, Any], root: Path) -> None:
    from change_harness.local_ui import detection as ui_detection

    drift = ui_detection._workflow_drift(root)
    if drift.get("state") not in {"stale", "legacy_inline"}:
        return
    findings = drift.get("findings") or []
    details = [str(item.get("message") or item.get("code") or "") for item in findings if isinstance(item, dict)]
    reason = (
        f"workflow template {drift.get('state')}: "
        + "; ".join(item for item in details if item)[:500]
        + "; run consumer_init --check-upgrade"
    )
    checks = result.setdefault("checks", [])
    if not isinstance(checks, list):
        return
    checks.append(
        {
            "name": "workflow-template",
            "status": "WARN",
            "reason": reason,
            "layer": "local",
        }
    )
    counts = result.get("counts")
    if isinstance(counts, dict):
        counts["warn"] = int(counts.get("warn") or 0) + 1
    if result.get("local_status") == "PASS":
        result["local_status"] = "WARN"
    if result.get("status") == "PASS":
        result["status"] = "WARN"


def _run_doctor(args: argparse.Namespace) -> int:
    # ``--repo`` has the same two meanings as in ``ch onboard``: an existing
    # directory names the tree to inspect and is the root itself (never
    # searched upward into a caller's checkout), while any other value is the
    # historical ``owner/name`` slug, rooted at the cwd. The two questions are
    # answered separately so a path can never be handed to the slug check.
    try:
        root, explicit_repo = _root_from_repo_argument(args.repo)
    except RepoPathError as exc:
        print(f"ch doctor: error: {exc}", file=sys.stderr)
        return 2
    raw = _consumer_config(root)
    try:
        if explicit_repo is None:
            # A directory (or the cwd) named the root. The repository name is
            # resolved independently, with the same sources and the same loud
            # placeholder fallback ``ch onboard`` uses.
            repo, warning = _resolve_onboard_repo(root, raw)
            if warning:
                print(f"ch doctor: warning: {warning}", file=sys.stderr)
        else:
            # owner/name form: the argument *is* the repository.
            repo = explicit_repo
    except Exception as exc:
        print(f"ch doctor: error: {exc}", file=sys.stderr)
        return 2
    if not isinstance(repo, str) or not _REPOSITORY_RE.fullmatch(repo):
        print(
            f"ch doctor: error: repository must be owner/name, got {repo!r}; "
            "pass --repo owner/name or run from a checkout with a GitHub origin",
            file=sys.stderr,
        )
        return 2
    profile = _doctor_profile(root, args, raw, repo)
    token = os.environ.get(args.token_env)
    module = _load_script("doctor")
    # scripts/doctor.py is gate-pinned; override its checkout root for the
    # consumer instead of editing the pinned script. The module is loaded
    # dynamically, so getattr/setattr express the same runtime behaviour
    # without mypy assuming ModuleType has a REPO_ROOT attribute.
    previous_root = getattr(module, "REPO_ROOT")
    setattr(module, "REPO_ROOT", root)
    try:
        result = module.run_doctor(
            repo,
            args.environment,
            profile,
            token=token,
            token_env=args.token_env,
        )
    finally:
        setattr(module, "REPO_ROOT", previous_root)
    _add_workflow_drift_check(result, root)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(module.render_human(result))
    # Exit on the worst layer that ran, through the same helper the script
    # uses. A SKIP remote layer (no token) is not a failure; a FAIL in either
    # layer is. This keeps `ch doctor` and scripts/doctor.py in agreement.
    return module.exit_code(result)


def _add_root_approval_arguments(parser: argparse.ArgumentParser) -> None:
    """ADR 0013 §4c: the C0 approval pair, plus the trust anchors it needs.

    The approval is read only when the permit's ``risk_class`` is ``C0``. The
    other arguments are the trust anchors the approval is checked against: the
    base tree the digests are recomputed from, the trustee key id, and the
    cosign binary. There is no default for any of them that would make an
    unapproved C0 change pass.
    """

    parser.add_argument(
        "--root-approval",
        type=Path,
        help="root-approval document (required for a C0 permit)",
    )
    parser.add_argument(
        "--root-approval-bundle",
        type=Path,
        help="ch root sign sidecar for --root-approval (required with it)",
    )
    parser.add_argument(
        "--base-tree",
        type=Path,
        help="base-tree checkout; digests and the schema are read from here",
    )
    parser.add_argument(
        "--root-key-id",
        help="trusted root key id from root/trustees.yaml (required for C0)",
    )
    parser.add_argument(
        "--head-tree",
        type=Path,
        default=None,
        help=(
            "checkout of the change being verified. Required for the root "
            "establishment path, which compares base against head; without it "
            "the establishment path declines to judge and every C0 change fails "
            "exactly as before"
        ),
    )
    parser.add_argument(
        "--mechanism-dir",
        type=Path,
        default=None,
        help=(
            "the executing mechanism's checkout ($GITHUB_ACTION_PATH): an "
            "establishment record is read from here and nowhere else (ADR "
            "0033). Defaults to $GITHUB_ACTION_PATH; absent, an attested "
            "establishment declines to judge and no other path is affected"
        ),
    )
    parser.add_argument(
        "--establishment-deployment",
        default=None,
        help=(
            "the deployment's own resolved name, compared to the establishment "
            "record's deployment field. Never read from the record"
        ),
    )
    parser.add_argument(
        "--establishment-owner",
        default=None,
        help=(
            "the actor entitled to install a root, as established by the caller "
            "from a token - never from a commit message or a document field. "
            "This is only asking whether this login MAY act on --repository; "
            "it does not prove the login is who pushed. Absent, the "
            "establishment path declines to judge"
        ),
    )
    parser.add_argument(
        "--repository",
        default=None,
        help=(
            "the repository being changed, as owner/name. The establishment "
            "path asks --gate-token whether the actor may act on THIS "
            "repository; naming it explicitly keeps the question from being "
            "answered about a fork or about whatever the checkout is pointing at"
        ),
    )
    parser.add_argument(
        "--gate-token",
        default=None,
        help=(
            "token used to ask GitHub whether the establishment owner may act "
            "on --repository (default: $GITHUB_TOKEN). Never passed to the "
            "verifier itself, so it cannot leak into evidence"
        ),
    )
    parser.add_argument(
        "--root-public-key",
        type=Path,
        default=Path("root/trustees.public.pem"),
        help="pinned root public key (default: root/trustees.public.pem)",
    )
    parser.add_argument(
        "--root-ledger",
        type=Path,
        default=None,
        help=(
            "local copy of the ledger's events.jsonl, used to answer whether "
            "the root the base tree pins was ever used. Without it the ledger "
            "is taken from --ledger-dir, then the GitHub ledger branch of "
            "--repository; if none is readable, the establishment path treats "
            "the ledger as absent, which refuses a keyless retirement"
        ),
    )
    parser.add_argument(
        "--root-public-key-digest",
        help="trusted root public key digest (default: gates.lock schemas.public-key)",
    )
    parser.add_argument(
        "--root-approval-paths",
        action="append",
        default=[],
        metavar="PATH",
        help=(
            "a changed path of the change this approval covers (repeatable); "
            "the C0 set is recomputed over these"
        ),
    )
    parser.add_argument(
        "--root-approval-pr",
        help=(
            "the PR whose verdict is being produced; compared to the PR number "
            "[in brackets] the artifact was uploaded for. Without it, the "
            "approval is still bound to repo/base/head/tree"
        ),
    )
    parser.add_argument(
        "--root-approval-policy",
        type=Path,
        default=None,
        help=(
            "effective policy file the gate classifies with (e.g. a consumer "
            "overlay); defaults to the base-tree policy"
        ),
    )
    parser.add_argument(
        "--root-approval-schema",
        type=Path,
        default=None,
        help="root-approval schema file; defaults to the base-tree schema",
    )


def _gates_lock_value(gates: Path, *keys: str) -> str | None:
    """Read a scalar from ``root/gates.lock`` (flat ``key: value`` lines)."""

    try:
        text = gates.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    for name in keys:
        match = re.search(r"^\s*%s:\s*(\S+)\s*$" % re.escape(name), text, re.MULTILINE)
        if match is not None:
            return match.group(1)
    return None


def _gates_lock_section_value(gates: Path, section: str, key: str) -> str | None:
    r"""Read ``<key>: value`` only from under the top-level ``<section>:`` block.

    ``_gates_lock_value`` is segment-blind: a bare ``^\s*key:`` search matches
    the *first* occurrence anywhere in the file, regardless of which section it
    lives in. ``root/gates.lock`` has both ``schemas.public-key`` (a JSON-schema
    digest) and ``root.public_key_digest`` (the root signing key digest). The
    schema pin is unrelated to the root key and may legitimately change, so a
    segment-blind lookup can silently feed the wrong digest to C0 verification
    and turn every root approval red. Scope the lookup to the owning section so
    the two can never be confused.
    """

    try:
        text = gates.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    current: str | None = None
    indent: int | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        leading = len(line) - len(line.lstrip())
        if leading == 0:
            # Top-level ``<section>:`` header (value, if any, is ignored).
            header = stripped.split(":", 1)[0] if ":" in stripped else None
            current = header
            indent = None
            continue
        if current != section:
            continue
        if indent is None:
            indent = leading
        if leading != indent:
            continue
        name, sep, value = stripped.partition(":")
        if sep and name.strip() == key and value.strip():
            return value.strip().split()[0]
    return None


def _establishment_authority(
    args: argparse.Namespace,
) -> Callable[[str | None], bool | None] | None:
    """Build the "may this actor act on this repository" question, or nothing.

    `None` when no actor is claimed or nothing can answer: the establishment
    path then declines to judge, which is the same outcome as today's refusal.

    The question is pinned to the repository named by ``--repository`` and the
    token in ``--gate-token``. Both are arguments rather than environment reads
    for one reason: a pull request can influence its own environment, and the
    answer here decides whether a root may be installed. The caller has to name
    the repository being changed; nothing in the diff does.

    Only ``admin`` and ``maintain`` count. ``write`` is not enough to install a
    root: it lets an account push a branch, not change the repository's trust
    configuration. A role that the API does not report is ``None`` (unknown),
    not ``False`` (refused), so a network failure declines to judge rather than
    reporting an entitlement that was never checked. Both refuse, and the
    difference is what the caller gets told.
    """

    repository = getattr(args, "repository", None)
    token = getattr(args, "gate_token", None) or os.environ.get("GITHUB_TOKEN")
    if not repository or not token:
        return None

    permitted = {"admin", "maintain"}

    def ask(actor: str | None) -> bool | None:
        if not actor:
            return None
        url = "https://api.github.com/repos/%s/collaborators/%s/permission" % (
            repository, urllib.parse.quote(str(actor), safe=""))
        request = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": "2022-11-28",
        })
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                payload = json.load(response)
        except (urllib.error.URLError, OSError, ValueError):
            return None
        role = payload.get("role_name") if isinstance(payload, dict) else None
        if role not in permitted and role != "admin":
            return False
        return True

    return ask


def _root_approval_inputs(
    args: argparse.Namespace, permit: dict
) -> dict:
    """Collect the keyword arguments ``verify_documents`` needs for a C0 permit.

    Returns an empty dict for a non-C0 permit so the approval path costs
    nothing on the hot path. For C0, a missing input is passed through as its
    absence: ``verify_documents`` turns absence into the C0 error, which is the
    fail-closed behaviour ADR 0013 requires. This function never guesses a key
    id, an epoch, or a public key digest.
    """

    if str(permit.get("risk_class") or "").strip().upper() != "C0":
        return {}

    from ..verification import root_approval as approval_module

    lightweight = args.lightweight_policy is not None
    if lightweight:
        # The signed lightweight policy is the single trust anchor and carries
        # the epoch directly; there is no gates.lock to read it from.
        try:
            policy_object = json.loads(
                args.lightweight_policy.read_text(encoding="utf-8-sig")
            )
            vote_epoch = policy_object.get("epoch")
        except (OSError, ValueError, TypeError, AttributeError):
            # A malformed policy (non-object top level, or a value type that
            # makes `.get` fail) must degrade to "no epoch" here, not crash
            # the whole command. `_live_trust_bindings` already reports the
            # binding failure; this only decides the root-approval epoch hint.
            vote_epoch = None
    else:
        vote_epoch = _gates_lock_value(args.gates, "epoch")
    # The root public-key digest is the sha256 of the root signing key. It is
    # pinned at ``root.public_key_digest`` and MUST be read from the ``root:``
    # section only: ``schemas.public-key`` is an unrelated JSON-schema digest
    # that a segment-blind lookup would otherwise pick up first.
    public_key_digest = args.root_public_key_digest or _gates_lock_section_value(
        args.gates, "root", "public_key_digest"
    )
    document = None
    bundle = None
    if args.root_approval is not None:
        try:
            _, document = _read(args.root_approval)
        except (OSError, ValueError):
            # Surfaced as a normal C0 error by verify_documents below.
            document = None
    if args.root_approval_bundle is not None:
        try:
            _, bundle = _read(args.root_approval_bundle)
        except (OSError, ValueError):
            bundle = None

    root_approval_epoch = None
    if isinstance(vote_epoch, int) and not isinstance(vote_epoch, bool):
        root_approval_epoch = int(vote_epoch)
    elif vote_epoch is not None:
        try:
            root_approval_epoch = int(vote_epoch)
        except (TypeError, ValueError):
            root_approval_epoch = None

    # A C0 permit carries the anchor comparison itself; if we cannot see the
    # live anchor, the C0 branch must report that rather than pass.
    from ..root import root_sign

    verifier = None
    cosign_ready = shutil.which(args.cosign) is not None or Path(args.cosign).exists()
    if args.root_public_key is None or not args.root_public_key.is_file():
        verifier = None
    elif not cosign_ready:
        verifier = None
    elif lightweight:
        # In the lightweight layout the root public key is itself the top
        # trust anchor on the protected branch: nothing above it can pin its
        # digest, so it is used directly rather than checked against a digest.
        verifier = root_sign.cosign_verifier(args.cosign, args.root_public_key)
    elif public_key_digest:
        actual = "sha256:" + hashlib.sha256(
            args.root_public_key.read_bytes()
        ).hexdigest()
        if actual == public_key_digest:
            verifier = root_sign.cosign_verifier(args.cosign, args.root_public_key)

    return {
        "root_approval": document,
        "root_approval_bundle": bundle,
        "root_cosign_verifier": verifier,
        # The identity of the key the verifier was built against, so the
        # establishment path can refuse a recovery unless it is the *base*
        # root's key. In the lightweight layout the key is the anchor itself;
        # otherwise the caller's pinned digest is what the verifier was
        # checked against.
        "root_public_key": args.root_public_key,
        "root_public_key_digest": (
            public_key_digest if not lightweight else None),
        "root_key_id": args.root_key_id,
        "root_approval_paths": list(args.root_approval_paths or []),
        "base_tree": args.base_tree,
        "root_approval_schema_path": args.root_approval_schema,
        "root_approval_policy_path": args.root_approval_policy,
        "root_approval_epoch": root_approval_epoch,
        "root_approval_pr": getattr(args, "root_approval_pr", None),
        "root_approval_artifact_pr": (
            approval_module.read_pr_binding(
                Path(args.root_approval).parent / approval_module.PR_BINDING_NAME
            )
            if args.root_approval is not None
            else None
        ),
        "head_tree": args.head_tree,
        "establishment_owner": args.establishment_owner,
        "establishment_authority": _establishment_authority(args),
        "establishment_mechanism_dir": _establishment_mechanism_dir(args),
        "establishment_repository": getattr(args, "repository", None),
        "establishment_deployment": getattr(args, "establishment_deployment", None),
        **_root_ledger_inputs(args),
    }


def _establishment_mechanism_dir(args: argparse.Namespace) -> Path | None:
    """The executing mechanism's checkout, where an establishment record lives.

    ADR 0033 §1: the record is read from ``$GITHUB_ACTION_PATH`` - the same copy
    ``AUDITED_REUSE_REFS`` and the universal policy are read from - and never
    from the base or head tree. An explicit ``--mechanism-dir`` wins; otherwise
    the environment variable the runner sets is used. ``None`` means the record
    side cannot be read, which refuses an attested establishment and touches no
    other path.

    Deliberately **not** inferred from ``reuse.ref``: the ref names which
    harness commit runs, and the checkout that *is* running is the only copy
    that can be honestly called the executing commit.
    """

    explicit = getattr(args, "mechanism_dir", None)
    if explicit is not None:
        return Path(explicit)
    value = os.environ.get("GITHUB_ACTION_PATH")
    if value:
        return Path(value)
    return None


def _root_ledger_inputs(args: argparse.Namespace) -> dict:
    """The ledger text for the establishment path's evidence, or why there is none.

    Only a keyless retirement consults it, and that path is C0, so this costs
    nothing on the ordinary hot path. The sources are tried in order: an
    explicit ``--root-ledger`` file, a ledger-dir checkout, then the GitHub
    ledger branch. Returning both keys empty is legal and means "nobody
    supplied a ledger", which verify turns into absent evidence and refuses -
    the caller never gets a silent ``not-involved``.
    """

    explicit = getattr(args, "root_ledger", None)
    if explicit is not None:
        return _read_root_ledger(explicit, "root-ledger")

    ledger_dir = getattr(args, "ledger_dir", None)
    if ledger_dir is not None:
        candidate = Path(ledger_dir) / "ledger" / "events.jsonl"
        if not candidate.is_file():
            candidate = Path(ledger_dir) / "events.jsonl"
        if candidate.is_file():
            return _read_root_ledger(candidate, "ledger-dir")

    repository = getattr(args, "repository", None)
    token = getattr(args, "gate_token", None) or os.environ.get("GITHUB_TOKEN")
    if repository and token:
        return _fetch_root_ledger(repository, token)
    return {}


def _read_root_ledger(path: Path, source: str) -> dict:
    try:
        return {"root_ledger_text": Path(path).read_text(encoding="utf-8")}
    except OSError as exc:
        return {"root_ledger_error": "the %s ledger is unreadable: %s" % (source, exc)}


def _fetch_root_ledger(repository: str, token: str) -> dict:
    """Read ``ledger/events.jsonl`` from the ``ledger`` branch, as the script does.

    The same endpoint ``scripts/root_activation_evidence.py`` reads, so the
    shipped evidence tool and this path see one ledger. Every failure is an
    error string, never an empty document: a missing branch is "no events" only
    if it is read as such, and it is not read as such here.
    """

    url = "https://api.github.com/repos/%s/contents/ledger/events.jsonl?ref=ledger" % repository
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.load(response)
    except Exception as exc:  # noqa: BLE001 - every failure is "not read"
        code = getattr(exc, "code", None)
        if isinstance(code, int):
            return {"root_ledger_error":
                    "the ledger branch could not be read (HTTP %s)" % code}
        return {"root_ledger_error": "the ledger could not be read: %s" % (exc,)}
    if not isinstance(payload, dict) or not isinstance(payload.get("content"), str):
        return {"root_ledger_error": "the ledger response is not a file object"}
    try:
        text = base64.b64decode(payload["content"]).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        return {"root_ledger_error": "the ledger content could not be decoded: %s"
                % (exc,)}
    return {"root_ledger_text": text}


def _add_verify_parser(sub: argparse._SubParsersAction) -> None:
    verify = sub.add_parser("verify", help="verify an evidence bundle and permit")
    verify.add_argument("--bundle", required=True, type=Path)
    verify.add_argument("--permit", required=True, type=Path)
    verify.add_argument("--report-out", type=Path)
    verify.add_argument("--ledger-dir", type=Path)
    verify.add_argument("--request-id")
    verify.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="trusted ledger signing key; repeat for earlier signers",
    )
    verify.add_argument(
        "--ledger-checkpoint",
        type=Path,
        help="signed ledger checkpoint to verify against --ledger-dir",
    )
    verify.add_argument("--signature-bundle", type=Path)
    verify.add_argument("--public-key", type=Path)
    verify.add_argument("--public-key-digest")
    verify.add_argument("--permit-signature-bundle", type=Path)
    verify.add_argument("--permit-public-key", type=Path)
    verify.add_argument("--permit-public-key-digest")
    verify.add_argument("--cosign", default="cosign")
    verify.add_argument("--gates", type=Path, default=Path("root/gates.lock"))
    verify.add_argument("--revocations", type=Path, default=Path("root/revocations.json"))
    verify.add_argument("--lightweight-policy", type=Path)
    verify.add_argument(
        "--expected-workflow-path", default=".github/workflows/verdict.yml"
    )
    _add_root_approval_arguments(verify)


def _add_why_parser(sub: argparse._SubParsersAction) -> None:
    why = sub.add_parser(
        "why", help="explain a decision without authorizing a merge"
    )
    why.add_argument("change")
    why.add_argument("--bundle", type=Path)
    why.add_argument("--permit", type=Path)
    why.add_argument("--policy", required=True, type=Path)
    why.add_argument("--profile", type=Path)
    why.add_argument(
        "--path", "--paths", dest="paths", action="append", default=[]
    )
    why.add_argument("--repo", type=Path)
    why.add_argument("--base")
    why.add_argument("--head")
    why.add_argument("--now")


def _add_observe_parser(sub: argparse._SubParsersAction) -> None:
    observe = sub.add_parser(
        "observe", help="run a read-only observe-only dry run"
    )
    observe.add_argument("--repo", required=True, type=Path)
    observe.add_argument("--policy", type=Path)
    observe.add_argument("--profile", type=Path)
    observe.add_argument("--base")
    observe.add_argument("--head")


def _add_landing_parser(sub: argparse._SubParsersAction) -> None:
    landing = sub.add_parser(
        "landing",
        help="check landing observations without authorizing a merge",
    )
    commands = landing.add_subparsers(dest="landing_command", required=True)
    check = commands.add_parser(
        "check",
        help=(
            "compare a permit with a landing observation and report "
            "landed/mismatch/expired/slot replay; never authorizes a merge"
        ),
    )
    check.add_argument("--permit", required=True, type=Path)
    check.add_argument("--observation", required=True, type=Path)
    check.add_argument("--landed-commit")
    check.add_argument("--landed-tree")
    check.add_argument(
        "--consumed-slots",
        type=Path,
        default=None,
        help=(
            "JSON object or list of earlier consumption slots with "
            "consumption_slot and landing_object_id fields"
        ),
    )
    check.add_argument("--now")
    check.add_argument("--json", action="store_true")


def _add_self_review_parser(sub: argparse._SubParsersAction) -> None:
    self_review = sub.add_parser(
        "self-review",
        help=(
            "report commits whose author also reviewed the change "
            "(advisory; see ADR 0009 decision 4)"
        ),
    )
    self_review.add_argument(
        "--agents",
        required=True,
        type=Path,
        help=(
            "principal-to-email map; this deployment's own policy file, "
            "not part of consumer onboarding"
        ),
    )
    self_review.add_argument(
        "--commits",
        required=True,
        type=Path,
        help="JSON list of {sha, email} from the forge commits API",
    )
    self_review.add_argument(
        "--reviewers",
        required=True,
        help="comma-separated reviewer principals, e.g. agent:kilo,agent:workbuddy",
    )
    self_review.add_argument("--out", type=Path)


def _add_runtime_parser(sub: argparse._SubParsersAction) -> None:
    runtime = sub.add_parser("runtime", help="collect adopter runtime evidence")
    runtime.add_argument("--command", dest="runtime_command", required=True)
    runtime.add_argument("--out", required=True, type=Path)
    runtime.add_argument("--cwd", default=".")
    runtime.add_argument("--timeout", type=int, default=600)
    runtime.add_argument("--head")
    runtime.add_argument("--junit", type=Path)


def _add_profile_parser(sub: argparse._SubParsersAction) -> None:
    profile = sub.add_parser("profile", help="plan a verification profile")
    profile.add_argument("--file", required=True, type=Path)
    profile.add_argument("--cadence", required=True)
    profile.add_argument("--risk", required=True)


def _add_verify_profile_parser(sub: argparse._SubParsersAction) -> None:
    execute = sub.add_parser("verify-profile", help="execute a verification profile")
    # Defaults make the intuitive invocation work: the profile path that
    # bootstrap writes, the cadence a pull request uses, and a report path
    # beside the profile. Everything a run needs beyond that is optional.
    execute.add_argument(
        "--file",
        type=Path,
        default=Path(DEFAULT_PROFILE_PATH),
        help=f"verification profile (default: ./{DEFAULT_PROFILE_PATH})",
    )
    execute.add_argument(
        "--cadence",
        default="verify",
        help="cadence to run (default: verify)",
    )
    execute.add_argument("--risk", required=True, help="risk class, for example R0")
    execute.add_argument("--workdir", default=".")
    execute.add_argument("--head")
    execute.add_argument(
        "--out",
        type=Path,
        default=None,
        help=f"report path (default: ./{DEFAULT_REPORT_PATH})",
    )
    execute.add_argument("--artifact", action="append", default=[], type=Path)


def _add_consume_parser(sub: argparse._SubParsersAction) -> None:
    consume = sub.add_parser("consume", help="verify and consume a permit")
    consume.add_argument("--bundle", required=True, type=Path)
    consume.add_argument("--permit", required=True, type=Path)
    consume.add_argument("--request-id", required=True)
    consume.add_argument("--ledger-dir", required=True, type=Path)
    consume.add_argument(
        "--ledger-key-file",
        type=Path,
        help="passphrase-encrypted ledger signing key (separate from the root key)",
    )
    consume.add_argument(
        "--ledger-passphrase-env",
        default="CHANGE_HARNESS_LEDGER_PASSPHRASE",
        metavar="NAME",
        help="environment variable holding the ledger key passphrase",
    )
    consume.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="trusted ledger signing key; repeat for earlier signers",
    )
    consume.add_argument("--signature-bundle", required=True, type=Path)
    consume.add_argument("--public-key", required=True, type=Path)
    consume.add_argument("--public-key-digest", required=True)
    consume.add_argument("--permit-signature-bundle", required=True, type=Path)
    consume.add_argument("--permit-public-key", required=True, type=Path)
    consume.add_argument("--permit-public-key-digest", required=True)
    consume.add_argument("--cosign", default="cosign")
    consume.add_argument("--gates", type=Path, default=Path("root/gates.lock"))
    consume.add_argument("--revocations", type=Path, default=Path("root/revocations.json"))
    consume.add_argument("--lightweight-policy", type=Path)
    consume.add_argument(
        "--expected-workflow-path", default=".github/workflows/verdict.yml"
    )
    _add_root_approval_arguments(consume)


def _add_ledger_parser(sub: argparse._SubParsersAction) -> None:
    ledger = sub.add_parser(
        "ledger", help="sign or verify the local permit ledger checkpoint"
    )
    ledger_sub = ledger.add_subparsers(dest="ledger_command", required=True)
    checkpoint = ledger_sub.add_parser(
        "checkpoint", help="sign a checkpoint over the local permit ledger"
    )
    checkpoint.add_argument("--ledger-dir", required=True, type=Path)
    checkpoint.add_argument(
        "--key-file",
        dest="ledger_key_file",
        required=True,
        type=Path,
        help="passphrase-encrypted ledger signing key (separate from the root key)",
    )
    checkpoint.add_argument(
        "--passphrase-env",
        dest="ledger_passphrase_env",
        default="CHANGE_HARNESS_LEDGER_PASSPHRASE",
        metavar="NAME",
        help="environment variable holding the ledger key passphrase",
    )
    checkpoint.add_argument(
        "--trusted-key",
        dest="ledger_trusted_key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="trusted ledger signing key; repeat for earlier signers",
    )
    checkpoint.add_argument("--out", required=True, type=Path)
    checkpoint.add_argument("--ttl-seconds", type=int, default=3600)
    events = ledger_sub.add_parser(
        "verify-events", help="verify merge-ledger event signatures"
    )
    events.add_argument("--events", required=True, type=Path)
    events.add_argument(
        "--trusted-key",
        dest="ledger_trusted_key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="trusted ledger signing key; repeat for earlier signers",
    )

    verify = ledger_sub.add_parser(
        "verify", help="verify a signed checkpoint against the local ledger"
    )
    verify.add_argument("--ledger-dir", required=True, type=Path)
    verify.add_argument("--checkpoint", required=True, type=Path)
    verify.add_argument(
        "--trusted-key",
        dest="ledger_trusted_key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="trusted ledger signing key; repeat for earlier signers",
    )
    verify.add_argument("--min-seq", type=int, default=0)


def _run_ledger(args: argparse.Namespace) -> int:
    if args.ledger_command == "verify-events":
        try:
            trusted = _parse_ledger_trusted_keys(args.ledger_trusted_key)
            if not trusted:
                raise ValueError(
                    "at least one --trusted-key is required to verify events"
                )
            with open(args.events, "r", encoding="utf-8", newline="") as handle:
                text = handle.read()
            errors, legacy = check_ledger_text(text, trusted_keys=trusted)
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "errors": [str(exc)]}, indent=2))
            return 1
        print(
            json.dumps(
                {
                    "ok": not errors,
                    "errors": errors,
                    "legacy_events": legacy,
                    "events": str(args.events),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0 if not errors else 1

    if args.ledger_command == "checkpoint":
        try:
            ledger, _trusted = _open_ledger(
                args, args.ledger_dir, require_signing=True
            )
            signed = ledger.write_checkpoint(
                args.out, ttl_seconds=args.ttl_seconds
            )
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            return 1
        print(
            json.dumps(
                {
                    "ok": True,
                    "path": str(args.out),
                    "seq": signed.get("seq"),
                    "records_digest": signed.get("records_digest"),
                    "issued_at": signed.get("issued_at"),
                    "expires_at": signed.get("expires_at"),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    if args.ledger_command == "verify":
        try:
            trusted = _parse_ledger_trusted_keys(args.ledger_trusted_key)
            if not trusted:
                raise ValueError(
                    "at least one --trusted-key is required to verify a checkpoint"
                )
            errors = LocalLedger(
                args.ledger_dir, trusted_keys=trusted
            ).verify_checkpoint(args.checkpoint, min_seq=args.min_seq)
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "errors": [str(exc)]}, indent=2))
            return 1
        print(
            json.dumps(
                {
                    "ok": not errors,
                    "errors": errors,
                    "checkpoint": str(args.checkpoint),
                    "min_seq": args.min_seq,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0 if not errors else 1

    return 2


def _add_consumer_apply_parser(sub: argparse._SubParsersAction) -> None:
    consumer = sub.add_parser(
        "consumer-apply", help="plan or apply GitHub consumer settings"
    )
    consumer.add_argument(
        "mode", nargs="?", choices=("plan", "apply"), default="plan"
    )
    consumer.add_argument("--config", type=Path)
    consumer.add_argument("--dry-run", action="store_true")
    consumer.add_argument("--token-env", default="GITHUB_TOKEN")
    consumer.add_argument("--api-base")
    consumer.add_argument("--json", action="store_true")


def _add_bootstrap_parser(sub: argparse._SubParsersAction) -> None:
    bootstrap = sub.add_parser(
        "bootstrap", help="generate thin consumer wiring without calling GitHub"
    )
    bootstrap.add_argument("--repo", default=None, help="owner/name (default: git origin)")
    bootstrap.add_argument(
        "--mode", choices=("shadow", "enforce"), default=None, help="default: shadow"
    )
    bootstrap.add_argument(
        "--layout",
        choices=("full", "lightweight"),
        default=None,
        help=(
            "root layout: which root/ files the tree carries (ADR 0032). "
            "Independent of --mode; omitted on a fresh tree means lightweight"
        ),
    )
    bootstrap.add_argument(
        "--autonomy", choices=("R0", "R1"), default=None, help="default: R0"
    )
    bootstrap.add_argument("--author", default=None, help="default: omit and use the PR principal")
    bootstrap.add_argument("--reviewers", default=None, help="comma-separated reviewers")
    bootstrap.add_argument("--profile", default=None, help="profile path or auto (default)")
    bootstrap.add_argument(
        "--root", dest="root_mode", choices=("existing", "create"), default=None
    )
    bootstrap.add_argument(
        "--app", dest="app_mode", choices=("existing", "create"), default=None
    )
    bootstrap.add_argument("--runner", default=None, help="github-hosted or self-hosted:LABEL")
    bootstrap.add_argument(
        "--trusted-runner",
        default=None,
        help="optional github-hosted, self-hosted:LABEL, or same for trusted jobs",
    )
    bootstrap.add_argument("--ref", default=None, help="audited change-harness SHA or ref")
    bootstrap.add_argument(
        "--distribution-repo",
        default=None,
        help="public distribution repo (default: the source harness repo)",
    )
    bootstrap.add_argument(
        "--distribution-ref",
        default=None,
        help="public distribution ref/tag (default: --ref)",
    )
    bootstrap.add_argument(
        "--public-action",
        action="store_true",
        help="generate public callers without a MECHANISM_TOKEN secret",
    )
    bootstrap.add_argument("--dry-run", action="store_true", help="print the plan only")
    bootstrap.add_argument("--force", action="store_true", help="overwrite generated files")


def _add_settings_parsers(sub: argparse._SubParsersAction) -> None:
    def add_settings_parser(name: str, description: str) -> argparse.ArgumentParser:
        item = sub.add_parser(name, help=description)
        item.add_argument(
            "--config", type=Path, default=Path("change-harness.yaml"),
            help="consumer configuration (default: ./change-harness.yaml)",
        )
        item.add_argument("--token-env", default="GITHUB_TOKEN")
        item.add_argument("--api-base", default=None)
        item.add_argument("--json", action="store_true")
        return item

    add_settings_parser("plan", "plan GitHub settings; never writes (default)")
    add_settings_parser("apply", "apply GitHub settings explicitly and idempotently")


def _add_quorum_parser(sub: argparse._SubParsersAction) -> None:
    quorum = sub.add_parser(
        "quorum",
        help="read-only validation of self-hosted reviewer quorum configuration",
    )
    commands = quorum.add_subparsers(dest="quorum_command", required=True)
    check = commands.add_parser(
        "check",
        help="validate seat registry, quorum policy, agent keys, and repository variables",
    )
    check.add_argument("--root", type=Path, default=Path("."), help="repository checkout root")
    check.add_argument(
        "--var",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="repository variable value (repeatable); overrides --github values",
    )
    check.add_argument("--github", action="store_true", help="read repository variables via gh (read-only)")
    check.add_argument("--repo", default=None, help="owner/name required with --github")
    check.add_argument("--cosign", default=os.environ.get("COSIGN", "cosign"))
    check.add_argument("--skip-signature-check", action="store_true")
    check.add_argument("--json", action="store_true")


def _run_quorum_check(args: argparse.Namespace) -> int:
    from change_harness.local_ui.quorum_config import (
        inspect_quorum_config,
        read_github_variables,
        render_human,
    )

    variables: dict[str, str] = {}
    try:
        if args.github:
            if not args.repo:
                print("ch quorum check: error: --github requires --repo owner/name", file=sys.stderr)
                return 2
            variables.update(read_github_variables(args.repo))
        for item in args.var:
            if "=" not in item:
                print(f"ch quorum check: error: --var must be NAME=VALUE, got {item!r}", file=sys.stderr)
                return 2
            name, value = item.split("=", 1)
            if not name:
                print("ch quorum check: error: --var name is empty", file=sys.stderr)
                return 2
            variables[name] = value
    except RuntimeError as exc:
        print(f"ch quorum check: error: {exc}", file=sys.stderr)
        return 2
    document = inspect_quorum_config(
        args.root,
        variables,
        cosign=args.cosign,
        verify_signatures=not args.skip_signature_check,
        repo=args.repo,
    )
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        print(render_human(document))
    return 0 if document.get("ok") else 1


def _add_doctor_parser(sub: argparse._SubParsersAction) -> None:
    doctor = sub.add_parser("doctor", help="read-only readiness check")
    doctor.add_argument(
        "--repo",
        default=None,
        help=(
            "the checkout to inspect (directory; default: the cwd and its "
            "ancestors) or an owner/name (default: change-harness.yaml or git)"
        ),
    )
    doctor.add_argument("--environment", default="admission")
    doctor.add_argument("--profile", default=None, help="profile path (default: consumer config)")
    doctor.add_argument("--token-env", default="GITHUB_TOKEN")
    doctor.add_argument("--json", action="store_true")


def _add_reviewer_parser(sub: argparse._SubParsersAction) -> None:
    reviewer = sub.add_parser(
        "reviewer",
        help="onboard and inspect the configured reviewer seats (no network, no secrets)",
    )
    commands = reviewer.add_subparsers(dest="reviewer_command", required=True)

    add_parser = commands.add_parser(
        "add",
        help=(
            "add one reviewer public key and roster entry; a partial roster is "
            "allowed and status enforces all configured seats"
        ),
    )
    add_parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root holding root/seat-roster.json (default: the cwd)",
    )
    add_parser.add_argument("--agent", required=True, help="reviewer agent name")
    add_parser.add_argument(
        "--seat",
        required=True,
        help="configured reviewer seat name from the reviewer plan or roster",
    )
    add_parser.add_argument("--principal", required=True)
    add_parser.add_argument("--vendor", required=True)
    add_parser.add_argument("--model-family", required=True)
    add_parser.add_argument("--framework", required=True)
    add_parser.add_argument("--context", required=True)
    source = add_parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--public-key",
        type=Path,
        help="existing public key to import (never a private key)",
    )
    source.add_argument(
        "--generate-key",
        type=Path,
        metavar="PREFIX",
        help=(
            "generate a cosign key pair at PREFIX outside the repository; only "
            "PREFIX.pub is copied into the keys directory"
        ),
    )
    add_parser.add_argument(
        "--keys-dir",
        type=Path,
        default=None,
        help="public-key directory (default: <root>/root/reviewer-pubkeys)",
    )
    add_parser.add_argument("--cosign", default="cosign", help="cosign executable")
    add_parser.add_argument(
        "--force",
        action="store_true",
        help="replace an existing agent entry or public key",
    )
    add_parser.add_argument(
        "--write-registry",
        action="store_true",
        help="write the unsigned registry candidate when all configured seats are valid",
    )
    add_parser.add_argument("--json", action="store_true", help="print JSON (default)")

    setup_parser = commands.add_parser(
        "setup",
        help=(
            "validate a secret-free dual/triple reviewer plan and emit public-key "
            "handoff and fixture-test commands"
        ),
    )
    setup_parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root (default: the cwd)",
    )
    setup_parser.add_argument(
        "--plan",
        required=True,
        type=Path,
        help="reviewer-plan JSON containing no keys, tokens, or passwords",
    )
    setup_parser.add_argument(
        "--no-write",
        action="store_true",
        help="validate and render handoff without writing .change-harness/reviewer-plan.json",
    )
    setup_parser.add_argument("--json", action="store_true")

    status_parser = commands.add_parser(
        "status",
        help="show the configured seats, key ids, independence, and candidate readiness",
    )
    status_parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root holding root/seat-roster.json (default: the cwd)",
    )
    status_parser.add_argument(
        "--keys-dir",
        type=Path,
        default=None,
        help="public-key directory (default: <root>/root/reviewer-pubkeys)",
    )
    status_parser.add_argument("--json", action="store_true")
    status_parser.add_argument(
        "--assurance",
        choices=("dual", "triple"),
        default=None,
        help="explicit seat assurance shape when no plan or config declares one",
    )
    status_parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "exit 0 only when all required seats are live-ready "
            "(root-signed registry plus passed live canaries)"
        ),
    )
    status_parser.add_argument(
        "--write-registry",
        action="store_true",
        help=(
            "write root/seat-registry.json as an unsigned candidate; refuses to "
            "overwrite a root-signed registry"
        ),
    )
    status_parser.add_argument(
        "--force",
        action="store_true",
        help="with --write-registry, replace a differing unsigned candidate",
    )

    test_parser = commands.add_parser(
        "test",
        help=(
            "run one reviewer command against a deterministic fixture and "
            "verify findings, binding, and DSSE signature (test-only, not evidence)"
        ),
    )
    test_parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root holding the roster and public keys (default: the cwd)",
    )
    test_parser.add_argument(
        "--seat",
        required=True,
        help="configured reviewer seat name",
    )
    test_parser.add_argument(
        "--command",
        dest="reviewer_test_command",
        default=None,
        help=(
            "reviewer-owned shell command; it receives CH_REVIEW_* and must "
            "write reviewer-output/findings.json and reviewer-output/attestation.json"
        ),
    )
    test_parser.add_argument(
        "--url",
        default=None,
        help=(
            "HTTP reviewer endpoint returning findings plus a signed attestation; "
            "mutually exclusive with --command"
        ),
    )
    test_parser.add_argument(
        "--token-env",
        default=None,
        help="environment variable holding a bearer token for --url (never the value)",
    )
    test_parser.add_argument(
        "--attestation",
        type=Path,
        default=None,
        help=(
            "existing signed reviewer attestation for human/import-attestation; "
            "must be paired with --findings"
        ),
    )
    test_parser.add_argument(
        "--findings",
        type=Path,
        default=None,
        help="existing findings JSON paired with --attestation",
    )
    test_parser.add_argument(
        "--timeout",
        type=float,
        default=180.0,
        help="maximum reviewer command runtime in seconds (default: 180)",
    )
    test_parser.add_argument(
        "--cosign",
        default="cosign",
        help="cosign executable used to verify the reviewer attestation",
    )
    test_parser.add_argument("--json", action="store_true")

    run_parser = commands.add_parser(
        "run",
        help=(
            "run one reviewer seat through http-json, WorkBuddy, or Kilo Cloud "
            "and write signed findings and attestation evidence"
        ),
    )
    run_parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="consumer repository root holding root/seat-roster.json (default: cwd)",
    )
    run_parser.add_argument(
        "--seat",
        default=None,
        help="reviewer seat name (fallback: CH_REVIEW_SEAT)",
    )
    run_parser.add_argument(
        "--provider",
        choices=reviewers_provider_choices(),
        default=None,
        help="provider adapter: http-json, workbuddy, or kilo-cloud (fallback: CH_REVIEW_PROVIDER)",
    )
    run_parser.add_argument(
        "--request",
        type=Path,
        default=None,
        help="reviewer-request/v0.1 JSON document",
    )
    run_parser.add_argument("--repo", default=None, help="consumer repository (owner/name)")
    run_parser.add_argument("--change-id", default=None, help="change or PR identifier")
    run_parser.add_argument(
        "--base", "--base-sha", dest="base", default=None, help="base commit SHA"
    )
    run_parser.add_argument(
        "--head", "--head-sha", dest="head", default=None, help="head commit SHA"
    )
    run_parser.add_argument(
        "--tree", "--tree-sha", dest="tree", default=None, help="head tree SHA"
    )
    run_parser.add_argument("--policy-digest", default=None, help="sha256:... policy digest")
    run_parser.add_argument(
        "--evidence-digest", default=None, help="sha256:... evidence bundle digest"
    )
    run_parser.add_argument("--grant-id", default=None, help="permit grant id")
    run_parser.add_argument("--diff", type=Path, default=None, help="PR unified diff file")
    run_parser.add_argument(
        "--output-dir",
        "--out-dir",
        dest="output_dir",
        type=Path,
        default=None,
        help="directory for findings.json and attestation.json (default: reviewer-output)",
    )
    run_parser.add_argument(
        "--findings", type=Path, default=None, help="override normalized findings path"
    )
    run_parser.add_argument(
        "--attestation", type=Path, default=None, help="override signed attestation path"
    )
    run_parser.add_argument("--principal", default=None, help="reviewer principal identity")
    run_parser.add_argument("--vendor", default=None, help="reviewer vendor")
    run_parser.add_argument("--model-family", default=None, help="reviewer model family")
    run_parser.add_argument("--framework", default=None, help="reviewer framework")
    run_parser.add_argument("--context", default=None, help="reviewer context")
    run_parser.add_argument(
        "--key-id", default=None, help="reviewer key id (derived from public key if omitted)"
    )
    run_parser.add_argument(
        "--public-key", default=None, help="reviewer public key PEM file"
    )
    run_parser.add_argument(
        "--url", default=None, help="http-json reviewer endpoint URL"
    )
    run_parser.add_argument(
        "--token-env",
        default=None,
        help="environment variable holding a bearer token for http-json (never the value)",
    )
    run_parser.add_argument(
        "--model", default=None, help="Kilo model name override"
    )
    run_parser.add_argument(
        "--fallback-model",
        default=None,
        help=(
            "Kilo fallback model used after the first failed attempt "
            "(same provider; must preserve seat independence metadata; "
            "fallback: CHANGE_HARNESS_KILO_FALLBACK_MODEL)"
        ),
    )
    run_parser.add_argument(
        "--kilo-api-url",
        default=None,
        help="override Kilo Gateway chat completions URL",
    )
    run_parser.add_argument(
        "--kilo-cloud-command",
        default=None,
        help=(
            "explicit kilo Cloud CLI executable for the documented start/result "
            "flow; fails closed when unavailable"
        ),
    )
    run_parser.add_argument(
        "--workbuddy-bridge",
        type=Path,
        default=None,
        help="override path to workbuddy_bridge.py",
    )
    run_parser.add_argument(
        "--workbuddy-code-command",
        default=None,
        help=(
            "WorkBuddy/CodeBuddy Code CLI executable for workbuddy-code-cli "
            "(default: codebuddy from PATH)"
        ),
    )
    run_parser.add_argument(
        "--coze-bot-id",
        default=None,
        help="Coze Agent bot_id (fallback: CHANGE_HARNESS_COZE_BOT_ID)",
    )
    run_parser.add_argument(
        "--coze-base-url",
        default=None,
        help="Coze API base URL (default: https://api.coze.cn)",
    )
    run_parser.add_argument(
        "--coze-user-id",
        default=None,
        help="Coze end-user id (fallback: CHANGE_HARNESS_COZE_USER_ID)",
    )
    run_parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="overall provider timeout in seconds (default: 180)",
    )
    run_parser.add_argument(
        "--attempt-timeout",
        type=float,
        default=None,
        help="per-attempt provider timeout in seconds (default: timeout / (retries + 1))",
    )
    run_parser.add_argument(
        "--retries",
        type=int,
        default=None,
        help="retry attempts for retryable provider failures (default: 1)",
    )
    run_parser.add_argument(
        "--retry-delay",
        type=float,
        default=None,
        help="base retry delay in seconds (default: 0.5)",
    )
    run_parser.add_argument(
        "--expires-minutes",
        type=int,
        default=None,
        help="attestation lifetime in minutes (default: 120)",
    )
    run_parser.add_argument(
        "--signing-backend",
        choices=("auto", "node", "cosign"),
        default=None,
        help="signing backend for the seat reviewer key (default: auto)",
    )
    run_parser.add_argument(
        "--cosign", default=None, help="cosign executable (default: cosign)"
    )
    run_parser.add_argument(
        "--node", default=None, help="Node.js executable (default: node)"
    )
    run_parser.add_argument("--json", action="store_true")


def reviewers_provider_choices() -> tuple[str, ...]:
    return ("http-json", "workbuddy", "workbuddy-code-cli", "kilo-cloud", "coze")


def _run_reviewer(args: argparse.Namespace) -> int:
    from ..review import reviewer_onboarding

    if args.reviewer_command == "add":
        try:
            document = reviewer_onboarding.add_reviewer(
                args.root,
                agent=args.agent,
                seat=args.seat,
                principal=args.principal,
                vendor=args.vendor,
                model_family=args.model_family,
                framework=args.framework,
                context=args.context,
                public_key=args.public_key,
                generate_key=args.generate_key,
                keys_dir=args.keys_dir,
                cosign=args.cosign,
                force=args.force,
                write_registry=args.write_registry,
            )
        except reviewer_onboarding.ReviewerOnboardingError as exc:
            print(
                json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True),
                file=sys.stderr,
            )
            return exc.exit_code
        print(json.dumps(document, indent=2, sort_keys=True))
        return int(document.get("exit_code", 0))

    if args.reviewer_command == "setup":
        try:
            plan_document = json.loads(args.plan.read_text(encoding="utf-8-sig"))
            document = reviewer_onboarding.reviewer_setup(
                args.root,
                plan=plan_document,
                write_plan=not args.no_write,
            )
        except (OSError, ValueError, reviewer_onboarding.ReviewerOnboardingError) as exc:
            print(
                json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True),
                file=sys.stderr,
            )
            return 2
        if args.json:
            print(json.dumps(document, indent=2, sort_keys=True))
        else:
            print(f"reviewer plan: {document['plan_path']}")
            for row in document["handoff"]:
                print(f"  {row['seat']} ({row['owner']})")
                print(f"    reviewer host: {row['generate_key_on_reviewer_host']}")
                print(f"    import:       {row['import_public_key']}")
                print(f"    test:         {row['fixture_test']}")
        return 0

    if args.reviewer_command == "status":
        try:
            document = reviewer_onboarding.reviewer_status(
                args.root,
                keys_dir=args.keys_dir,
                write_registry=args.write_registry,
                force=args.force,
                check_only=args.check,
                assurance=getattr(args, "assurance", None),
            )
        except reviewer_onboarding.ReviewerOnboardingError as exc:
            print(
                json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True),
                file=sys.stderr,
            )
            return exc.exit_code
        if args.json:
            print(json.dumps(document, indent=2, sort_keys=True))
        else:
            print(reviewer_onboarding.render_status(document))
        return int(document["exit_code"])

    if args.reviewer_command == "test":
        from ..review import reviewer_testing

        try:
            document = reviewer_testing.run_fixture_test(
                args.root,
                seat=args.seat,
                command=args.reviewer_test_command,
                url=args.url,
                token_env=args.token_env,
                attestation=args.attestation,
                findings=args.findings,
                timeout=args.timeout,
                cosign=args.cosign,
            )
        except (
            reviewer_testing.ReviewerTestError,
            reviewer_onboarding.ReviewerOnboardingError,
        ) as exc:
            print(
                json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True),
                file=sys.stderr,
            )
            return exc.exit_code
        print(json.dumps(document, indent=2, sort_keys=True))
        return 0 if document.get("ok") else 1

    if args.reviewer_command == "run":
        from ..review import reviewers

        try:
            document = reviewers.run_reviewer_command(args, env=os.environ)
        except reviewers.ReviewerRunnerError as exc:
            if getattr(args, "json", False):
                print(
                    json.dumps(
                        {
                            "ok": False,
                            "error": {"code": exc.code, "message": exc.message},
                        },
                        indent=2,
                        sort_keys=True,
                    ),
                    file=sys.stderr,
                )
            else:
                print(f"{exc.code}: {exc.message}", file=sys.stderr)
            return exc.exit_code
        print(json.dumps(document, indent=2, sort_keys=True))
        return 0 if document.get("ok") else 1

    print(f"unknown reviewer command: {args.reviewer_command}", file=sys.stderr)
    return 2


def _run_policy_calibrate(args: argparse.Namespace) -> int:
    """Validate a risk-policy plan, preview it, and optionally write the overlay.

    This path deliberately has no key or signing input: the plan is the only
    file it reads, and the overlay is the only file it may write. Every failure
    is reported before a write, so a refused plan leaves the tree untouched.
    """

    from ..policy import calibration

    if args.policy_command != "calibrate":
        print(f"unknown policy command: {args.policy_command}", file=sys.stderr)
        return 2
    try:
        if str(args.plan) == "-":
            document: object = json.loads(sys.stdin.read())
        else:
            document = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        result = calibration.calibrate(
            document,
            write=args.write,
            out=args.out,
            force=args.force,
        )
    except (OSError, ValueError, PolicyError) as exc:
        if args.json:
            print(
                json.dumps(
                    {"ok": False, "error": str(exc)}, indent=2, sort_keys=True
                ),
                file=sys.stderr,
            )
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(calibration.render_human(result), end="")
    return 0


def _add_gerrit_parser(sub: argparse._SubParsersAction) -> None:
    gerrit = sub.add_parser(
        "gerrit",
        help="private Gerrit read-only helpers",
    )
    commands = gerrit.add_subparsers(dest="gerrit_command", required=True)
    preflight = commands.add_parser(
        "preflight",
        help="probe a private Gerrit read-only; never votes, comments, or submits",
    )
    preflight.add_argument("--web-url", help="Gerrit Web or gitweb URL")
    preflight.add_argument("--remote", help="Gerrit clone remote (HTTPS/SSH/scp)")
    preflight.add_argument("--project", help="explicit Gerrit project path")
    preflight.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="checkout directory containing .gitreview (default: cwd)",
    )
    preflight.add_argument("--base-url", help="explicit Gerrit origin URL")
    preflight.add_argument("--change", help="optional change number to inspect")
    preflight.add_argument("--label", default="Verified")
    preflight.add_argument("--checker-uuid", default=None)
    preflight.add_argument(
        "--username-env",
        default="CHANGE_HARNESS_GERRIT_USERNAME",
    )
    preflight.add_argument(
        "--password-env",
        default="CHANGE_HARNESS_GERRIT_HTTP_PASSWORD",
    )
    preflight.add_argument("--ca-bundle")
    preflight.add_argument("--timeout", type=float, default=10.0)
    preflight.add_argument("--json", action="store_true")


def _run_gerrit(args: argparse.Namespace) -> int:
    if args.gerrit_command != "preflight":
        print("ch gerrit: error: unsupported command", file=sys.stderr)
        return 2
    from ..hosts.gerrit_preflight import (
        UrllibGerritTransport,
        preflight_document,
    )

    username = os.environ.get(args.username_env)
    password = os.environ.get(args.password_env)
    username = username.strip() if isinstance(username, str) and username.strip() else None
    password = password.strip() if isinstance(password, str) and password.strip() else None
    root = args.repo.expanduser() if args.repo is not None else Path.cwd()
    try:
        transport = UrllibGerritTransport(
            timeout=args.timeout, ca_bundle=args.ca_bundle
        )
    except ValueError as exc:
        print(
            json.dumps(
                {
                    "schema": "change-harness/gerrit-preflight/v0.1",
                    "read_only": True,
                    "ok": False,
                    "error": {"code": "preflight_failed", "message": str(exc)},
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 2
    status, document = preflight_document(
        remote_value=args.web_url or args.remote,
        root=root,
        project=args.project,
        web_base_url=args.base_url,
        transport=transport,
        username=username,
        http_password=password,
        label=args.label,
        checker_uuid=args.checker_uuid,
        change_id=args.change,
    )
    document.setdefault("ok", status == 0)
    print(json.dumps(document, indent=2, sort_keys=True))
    return status


def _add_gitlab_parser(sub: argparse._SubParsersAction) -> None:
    gitlab = sub.add_parser(
        "gitlab",
        help="private GitLab read-only helpers",
    )
    commands = gitlab.add_subparsers(dest="gitlab_command", required=True)
    preflight = commands.add_parser(
        "preflight",
        help="probe a private GitLab read-only; never posts statuses or merges",
    )
    preflight.add_argument("--url", required=True, help="GitLab origin or /api/v4 URL")
    preflight.add_argument("--project", required=True, help="namespace/project")
    preflight.add_argument(
        "--role", choices=("adjudicator", "merger"), default="adjudicator"
    )
    preflight.add_argument(
        "--token-env", default="CHANGE_HARNESS_GITLAB_API_TOKEN"
    )
    preflight.add_argument("--ca-bundle")
    preflight.add_argument("--timeout", type=float, default=10.0)
    preflight.add_argument("--json", action="store_true")


def _run_gitlab(args: argparse.Namespace) -> int:
    if args.gitlab_command != "preflight":
        print("ch gitlab: error: unsupported command", file=sys.stderr)
        return 2
    from ..hosts.gitlab_preflight import (
        SCHEMA,
        UrllibGitLabTransport,
        probe,
    )

    token = os.environ.get(args.token_env)
    token = token.strip() if isinstance(token, str) and token.strip() else None
    try:
        report = probe(
            UrllibGitLabTransport(
                timeout=args.timeout, ca_bundle=args.ca_bundle
            ),
            api_base=args.url,
            project=args.project,
            token=token,
            role=args.role,
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "schema": SCHEMA,
                    "ok": False,
                    "read_only": True,
                    "error": {
                        "code": "preflight_failed",
                        "message": str(exc),
                    },
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 2
    document = {
        "schema": SCHEMA,
        "ok": not report.blockers,
        "read_only": True,
        **report.to_dict(),
    }
    print(json.dumps(document, indent=2, sort_keys=True))
    return 0 if not report.blockers else 1


def _add_onboard_parser(sub: argparse._SubParsersAction) -> None:
    # Steps 2-4 of the new-adopter path in one staged, re-entrant command. It
    # plans by default, like ``plan``/``apply``: nothing is written without
    # ``--apply``. It never touches key material; root signing stays offline.
    onboard = sub.add_parser(
        "onboard",
        help=(
            "walk a fresh consumer through root scaffolding, the placeholder "
            "audit, and the readiness check (plan by default; --apply writes)"
        ),
    )
    onboard.add_argument(
        "--repo",
        default=None,
        help=(
            "the checkout to onboard (directory; default: the cwd) or an "
            "owner/name (default: change-harness.yaml or git)"
        ),
    )
    onboard.add_argument(
        "--apply",
        action="store_true",
        help="write the files this run plans; without it nothing is written",
    )
    onboard.add_argument(
        "--strict",
        action="store_true",
        help="treat a deferred offline step (open placeholder, unsigned policy) as reported, not omitted",
    )
    onboard.add_argument(
        "--root",
        type=Path,
        default=None,
        help=(
            "repository root to onboard (default: the nearest ancestor of the "
            "current directory holding change-harness.yaml or .git)"
        ),
    )
    onboard.add_argument("--json", action="store_true")


def _add_r3_parser(sub: argparse._SubParsersAction) -> None:
    r3 = sub.add_parser("r3", help="offline R3 readiness preflight")
    commands = r3.add_subparsers(dest="r3_command", required=True)
    preflight = commands.add_parser("preflight", help="inspect local R3 artifacts; never writes")
    preflight.add_argument("--repo", type=Path, required=True)
    preflight.add_argument("--slug", default=None, help="owner/name for state lookup")
    preflight.add_argument("--json", action="store_true")

    provision = commands.add_parser(
        "provision",
        help="build an unsigned candidate R3 root kit; dry-run unless --confirm",
    )
    provision.add_argument("--repo", default=None, help="owner/name repository identifier")
    provision.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root to inspect or write (default: the current directory)",
    )
    provision.add_argument(
        "--roster",
        type=Path,
        default=None,
        help="JSON roster: a list of seat binding objects",
    )
    provision.add_argument("--grant-id", default=None)
    provision.add_argument("--valid-from", default=None)
    provision.add_argument("--valid-until", default=None)
    provision.add_argument(
        "--scope",
        action="append",
        default=[],
        metavar="JSON|PATH",
        help="grant scope as inline JSON or a path to a JSON file (repeatable)",
    )
    provision.add_argument(
        "--forbidden-path",
        action="append",
        default=[],
        metavar="PATH",
        help="path pattern the standing grant may never cover (repeatable)",
    )
    provision.add_argument(
        "--confirm",
        action="store_true",
        help="write the three root/*.candidate.json files",
    )
    provision.add_argument(
        "--force",
        action="store_true",
        help="with --confirm, replace existing non-empty candidate files",
    )
    provision.add_argument(
        "--json",
        action="store_true",
        help="print JSON (the default; accepted for symmetry with other commands)",
    )

    evidence = commands.add_parser(
        "evidence", help="verify pinned hidden-test evidence; reads only"
    )
    evidence.add_argument("--binding", type=Path, default=None)
    evidence.add_argument("--results", type=Path, default=None)
    evidence.add_argument("--pinned-digest", default=None)
    evidence.add_argument("--json", action="store_true")


def _add_setup_parser(sub: argparse._SubParsersAction) -> None:
    setup = sub.add_parser(
        "setup",
        help="generate secret-free consumer setup candidates from a setup plan",
    )
    setup.add_argument("--plan", required=True, type=Path)
    setup.add_argument("--root", type=Path, default=None)
    setup.add_argument(
        "--write",
        action="store_true",
        help="write non-secret candidate files into the target repository",
    )
    setup.add_argument(
        "--force",
        action="store_true",
        help="replace existing candidate files",
    )
    setup.add_argument("--json", action="store_true")


def _add_demo_parser(sub: argparse._SubParsersAction) -> None:
    demo = sub.add_parser(
        "demo",
        help="create a secret-free local policy/reviewer demo",
    )
    demo.add_argument(
        "--root",
        type=Path,
        default=None,
        help="demo directory (default: a new temporary directory)",
    )
    demo.add_argument("--json", action="store_true")


def _add_policy_parser(sub: argparse._SubParsersAction) -> None:
    # Calibration is a plan/apply command like bootstrap: the plan is read and
    # validated, the merged classification is previewed, and nothing is written
    # without --write. It never reads key material and never signs a document.
    policy = sub.add_parser(
        "policy",
        help="calibrate a consumer risk policy overlay (never reads keys or signs)",
    )
    commands = policy.add_subparsers(dest="policy_command", required=True)
    calibrate = commands.add_parser(
        "calibrate",
        help=(
            "turn a JSON plan into policies/consumer.policy.json; preview by "
            "default, write only with --write"
        ),
        description=(
            "Validate a calibration plan (profile, risk_overrides, demotions), "
            "preview representative path classifications against the universal "
            "floor, and with --write emit a policy-overlay/v0.1 document. "
            "Unknown paths stay C0, universal C0 paths cannot be demoted, and "
            "the command never reads private keys or signs root documents."
        ),
    )
    calibrate.add_argument(
        "--plan",
        required=True,
        type=Path,
        help="JSON plan with profile, risk_overrides, and demotions",
    )
    calibrate.add_argument(
        "--out",
        type=Path,
        default=Path("policies/consumer.policy.json"),
        help="overlay path to write with --write (default: ./policies/consumer.policy.json)",
    )
    calibrate.add_argument(
        "--write",
        action="store_true",
        help="write the overlay; without it the plan is previewed only",
    )
    calibrate.add_argument(
        "--force",
        action="store_true",
        help="with --write, replace an existing overlay",
    )
    calibrate.add_argument("--json", action="store_true", help="print JSON")


def _add_adopt_parser(sub: argparse._SubParsersAction) -> None:
    adopt = sub.add_parser(
        "adopt",
        help="analyze existing CI and produce one required-check adoption plan",
    )
    commands = adopt.add_subparsers(dest="adopt_command", required=True)
    plan = commands.add_parser("plan", help="plan; never writes")
    plan.add_argument(
        "--repo",
        type=Path,
        required=True,
        help="local consumer checkout whose workflows should be analyzed",
    )
    plan.add_argument("--branch", default="main")
    plan.add_argument(
        "--check",
        action="append",
        default=[],
        help="recent PR check as name:conclusion (repeatable)",
    )
    plan.add_argument(
        "--required",
        action="append",
        default=[],
        help="currently required check name (repeatable)",
    )
    plan.add_argument("--profile-digest", default=None)
    plan.add_argument("--json", action="store_true")


def _add_protection_parser(sub: argparse._SubParsersAction) -> None:
    protection = sub.add_parser(
        "protection",
        help="write or read the local protection snapshot used by the console",
    )
    commands = protection.add_subparsers(dest="protection_command", required=True)

    def common(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--repo", default=None, help="repository directory or owner/name")
        parser.add_argument("--root", type=Path, default=None, help="repository root")
        parser.add_argument("--json", action="store_true", help="print JSON")

    refresh = commands.add_parser(
        "refresh",
        help="observe local/remote protection and write the snapshot",
    )
    common(refresh)
    refresh.add_argument("--token-env", default="GITHUB_TOKEN")
    refresh.add_argument("--canary-report", type=Path, default=None)
    refresh.add_argument("--max-age-hours", type=int, default=24)

    status = commands.add_parser("status", help="read the current protection snapshot")
    common(status)


def _add_ui_parser(sub: argparse._SubParsersAction) -> None:
    # The local console is read-only by construction: it has no action
    # endpoint, never reads a GitHub token, and binds loopback only. The flags
    # describe where to look and how to open, never what to write.
    ui = sub.add_parser(
        "ui",
        help=(
            "start the local repository console on 127.0.0.1; repository views "
            "are read-only, safe local actions require an explicit preview, "
            "sensitive setup stays in the terminal, and it never reads a token "
            "or authorizes a merge"
        ),
    )
    ui.add_argument(
        "--repo",
        default=None,
        help=(
            "the checkout to inspect (directory; default: the cwd) or an "
            "owner/name (default: change-harness.yaml or git)"
        ),
    )
    ui.add_argument(
        "--root",
        type=Path,
        default=None,
        help=(
            "repository root to inspect (default: the nearest ancestor of the "
            "current directory holding change-harness.yaml or .git)"
        ),
    )
    ui.add_argument(
        "--port",
        type=int,
        default=0,
        help="port to bind on 127.0.0.1 (default: 0 chooses a free port)",
    )
    ui.add_argument(
        "--no-open",
        action="store_true",
        help="print the URL without opening a browser",
    )
    ui.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help=(
            "workspace registry JSON path (default: "
            "$CHANGE_HARNESS_WORKSPACE or ~/.config/change-harness/workspace.json)"
        ),
    )


def _add_server_parser(sub: argparse._SubParsersAction) -> None:
    server = sub.add_parser(
        "server",
        help=(
            "start the optional control-plane server; requires the server "
            "extra and reads its settings from the environment"
        ),
    )
    server.add_argument(
        "--host",
        default="127.0.0.1",
        help="interface to bind (default: 127.0.0.1, loopback only)",
    )
    server.add_argument(
        "--port",
        type=int,
        default=8765,
        help="port to bind (default: 8765)",
    )
    server.add_argument(
        "--check",
        action="store_true",
        help="validate the environment configuration and exit without starting the server",
    )
    server.add_argument(
        "--reload",
        action="store_true",
        help="restart on source changes for development; never use in production",
    )


def _add_root_store_arguments(parser: argparse.ArgumentParser) -> None:
    """Flags shared by the local-custody commands (keygen and sign-doc)."""

    parser.add_argument(
        "--store",
        choices=("file", "keychain"),
        default="file",
        help="where the root key lives (default: file; keychain needs the optional keyring package)",
    )
    parser.add_argument(
        "--path",
        type=Path,
        help="passphrase-encrypted root key file (required with --store file)",
    )
    parser.add_argument(
        "--service",
        default="change-harness-root-key",
        help="keychain service name (--store keychain)",
    )
    parser.add_argument(
        "--account",
        default="default",
        help="keychain account name (--store keychain)",
    )
    parser.add_argument(
        "--passphrase-env",
        default="CHANGE_HARNESS_ROOT_PASSPHRASE",
        metavar="NAME",
        help=(
            "environment variable holding the file-store passphrase "
            "(default: CHANGE_HARNESS_ROOT_PASSPHRASE; never read interactively)"
        ),
    )


def _add_root_parsers(sub: argparse._SubParsersAction) -> None:
    root = sub.add_parser("root", help="sign or verify a consumer root document")
    root_sub = root.add_subparsers(dest="root_command", required=True)
    root_sign = root_sub.add_parser(
        "sign",
        help=(
            "sign a root document with the offline root key (interactive only; "
            "see docs/adr/0007 and docs/operations/start/consumer-root.md)"
        ),
    )
    root_sign.add_argument("--document", required=True, type=Path)
    root_sign.add_argument("--key", required=True, type=Path, help="offline cosign private key")
    root_sign.add_argument("--key-id", required=True, help="root key id recorded in the envelope")
    root_sign.add_argument("--out", type=Path, help="bundle path (default: <document>.bundle)")
    root_sign.add_argument("--cosign", default="cosign")
    root_sign.add_argument("--force", action="store_true", help="replace an existing bundle")
    root_verify = root_sub.add_parser(
        "verify", help="verify a root signature and that the document still matches"
    )
    root_verify.add_argument("--document", required=True, type=Path)
    root_verify.add_argument("--bundle", type=Path, help="bundle path (default: <document>.bundle)")
    root_verify.add_argument("--public-key", type=Path, help="root public key; without it the verdict is unavailable")
    root_verify.add_argument("--key-id", action="append", default=[], help="acceptable root key id (repeatable)")
    root_verify.add_argument("--cosign", default="cosign")
    root_verify.add_argument("--json", action="store_true")

    root_keygen = root_sub.add_parser(
        "keygen",
        help="generate a local Ed25519 root key and store only its encrypted private half",
    )
    _add_root_store_arguments(root_keygen)
    root_keygen.add_argument(
        "--force",
        action="store_true",
        help="replace an existing root key in the chosen store",
    )
    root_sign_doc = root_sub.add_parser(
        "sign-doc",
        help=(
            "sign a document's canonical bytes with a locally stored root key "
            "(interactive only; see ADR 0006)"
        ),
    )
    _add_root_store_arguments(root_sign_doc)
    root_sign_doc.add_argument("--document", required=True, type=Path)
    root_sign_doc.add_argument(
        "--out",
        type=Path,
        help="write the signature JSON here (atomically); stdout always gets it too",
    )
    root_sign_doc.add_argument(
        "--force",
        action="store_true",
        help="replace an existing --out file",
    )
    root_sign_bundle = root_sub.add_parser(
        "sign-bundle",
        help=(
            "write a root-signature/v0.1 sidecar bundle with a locally stored "
            "root key (interactive only; no cosign required)"
        ),
    )
    _add_root_store_arguments(root_sign_bundle)
    root_sign_bundle.add_argument("--document", required=True, type=Path)
    root_sign_bundle.add_argument(
        "--out",
        type=Path,
        help="bundle path (default: <document>.bundle)",
    )
    root_sign_bundle.add_argument(
        "--force",
        action="store_true",
        help="replace an existing bundle",
    )
    root_sign_registry = root_sub.add_parser(
        "sign-registry",
        help=(
            "attach an inline root signature to a seat-registry candidate with "
            "a locally stored root key (interactive only; no cosign required)"
        ),
    )
    _add_root_store_arguments(root_sign_registry)
    root_sign_registry.add_argument("--registry", required=True, type=Path)
    root_sign_registry.add_argument(
        "--out",
        required=True,
        type=Path,
        help="signed registry output (must differ from --registry)",
    )
    root_sign_registry.add_argument(
        "--force",
        action="store_true",
        help="replace an existing --out file",
    )
    root_verify_doc = root_sub.add_parser(
        "verify-doc",
        help="verify a document signature made by sign-doc (0 valid, 1 invalid, 2 usage)",
    )
    root_verify_doc.add_argument(
        "--public-key",
        required=True,
        help="base64 Ed25519 public key, or a file containing it (or keygen/sign-doc JSON)",
    )
    root_verify_doc.add_argument("--document", required=True, type=Path)
    root_verify_doc.add_argument(
        "--signature",
        required=True,
        help=(
            "sign-doc JSON output (a path), a file containing only the base64 "
            "signature, or the base64 signature itself"
        ),
    )

    # ADR 0013 §6: the upload half. The approval pair is offered to the verdict
    # workflow through `workflow_dispatch`; the workflow mints the artifact the
    # verdict job downloads by name. There is no ref and no commit.
    root_upload = root_sub.add_parser(
        "upload-approval",
        aliases=["upload"],
        help=(
            "dispatch the verdict workflow with a signed C0 approval so its "
            "run carries the root-approval artifact (ADR 0013 §6)"
        ),
    )
    root_upload.add_argument("--document", required=True, type=Path)
    root_upload.add_argument(
        "--bundle", type=Path, help="sidecar (default: <document>.bundle)"
    )
    root_upload.add_argument("--pr", required=True, type=int, help="pull request number")
    root_upload.add_argument("--repo", required=True, help="owner/repo to dispatch in")
    root_upload.add_argument(
        "--ref",
        help=(
            "ref to dispatch from (default: refs/pull/<pr>/merge); the approval "
            "binds head_sha itself, so this only picks the commit GitHub checks out"
        ),
    )
    root_upload.add_argument(
        "--workflow",
        default=None,
        help="workflow file name (default: verdict.yml; the only consumer)",
    )
    root_upload.add_argument(
        "--print-plan",
        action="store_true",
        help="print the dispatch request and exit without calling GitHub",
    )
    root_upload.add_argument(
        "--head",
        metavar="SHA",
        help=(
            "the PR's live head commit; when given, an approval for another head "
            "is refused before dispatch. Without it the head is read from the "
            "forge with gh; --print-plan reads nothing"
        ),
    )
    root_upload.add_argument(
        "--no-head-check",
        action="store_true",
        help=(
            "do not read the PR's live head before dispatching; the verdict run "
            "still checks head_sha against the permit"
        ),
    )
    root_approve = root_sub.add_parser(
        "approve",
        help=(
            "one-step C0 root approval: resolve PR, detect layout/workflow, "
            "confirm in a TTY, sign with the offline root key, upload, and re-trigger verdict"
        ),
    )
    root_approve.add_argument("pr", type=int, help="pull request number")
    root_approve.add_argument("--repo", default=None, help="owner/name (default: change-harness.yaml or git)")
    root_approve.add_argument("--root", type=Path, default=None, help="consumer repository checkout (default: cwd)")
    root_approve.add_argument("--key", type=Path, default=None, help="offline root private key (default: CHANGE_HARNESS_ROOT_KEY)")
    root_approve.add_argument("--cosign", default="cosign", help="cosign executable")
    root_approve.add_argument("--workflow", default=None, help="verdict workflow filename override")
    root_approve.add_argument("--dry-run", action="store_true", help="print the approval plan without signing/uploading")
    root_approve.add_argument("--json", action="store_true")

    root_pending = root_sub.add_parser(
        "pending",
        help="list open C0 pull requests that need a root approval (read-only)",
    )
    root_pending.add_argument("--repo", default=None, help="owner/name (default: change-harness.yaml or git)")
    root_pending.add_argument("--root", type=Path, default=None, help="consumer repository checkout (default: cwd)")
    root_pending.add_argument("--json", action="store_true")

    root_policy = root_sub.add_parser(
        "policy",
        help=(
            "draft a risk policy for a fresh repository from its directory "
            "layout, validate it, and (with --apply) write root/policy.json"
        ),
        description=(
            "Draft the risk policy load_policy() needs, filling c0/r3/r2/r1/r0 "
            "and default_risk from the repository's own directories. The draft is "
            "only printed unless --apply is given. Before writing, it is validated "
            "against spec/admission/schemas/policy-profile.schema.json and loaded through "
            "load_policy(); a draft that fails either check is never written."
        ),
    )
    root_policy.add_argument(
        "--root",
        type=Path,
        default=None,
        help=(
            "repository to scan (default: the nearest ancestor of the current "
            "directory holding change-harness.yaml or .git)"
        ),
    )
    root_policy.add_argument(
        "--apply",
        action="store_true",
        help="write the draft; without it the draft is printed and nothing is written",
    )
    root_policy.add_argument(
        "--out",
        type=Path,
        help="where to write the policy (default: <root>/root/policy.json)",
    )
    root_policy.add_argument(
        "--profile",
        help="profile name recorded in the policy (default: the repository directory name)",
    )
    root_policy.add_argument(
        "--default-risk",
        choices=["R0", "R1", "R2", "R3", "C0"],
        default=None,
        help="risk of a path no rule matches (default: R1; see the module docstring)",
    )
    root_policy.add_argument(
        "--force",
        action="store_true",
        help="replace an existing policy file (refused by default)",
    )
    root_policy.add_argument(
        "--schema",
        type=Path,
        help="policy profile schema (default: spec/admission/schemas/policy-profile.schema.json beside the package)",
    )
    root_policy.add_argument("--json", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ch")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")

    _add_verify_parser(sub)
    _add_why_parser(sub)
    _add_observe_parser(sub)
    _add_landing_parser(sub)
    _add_self_review_parser(sub)
    _add_runtime_parser(sub)
    _add_profile_parser(sub)
    _add_verify_profile_parser(sub)
    _add_consume_parser(sub)
    _add_ledger_parser(sub)
    _add_consumer_apply_parser(sub)
    _add_bootstrap_parser(sub)
    _add_settings_parsers(sub)
    _add_doctor_parser(sub)
    _add_quorum_parser(sub)
    _add_reviewer_parser(sub)
    _add_gerrit_parser(sub)
    _add_gitlab_parser(sub)
    _add_onboard_parser(sub)
    _add_ui_parser(sub)
    _add_server_parser(sub)
    _add_protection_parser(sub)
    _add_setup_parser(sub)
    _add_demo_parser(sub)
    _add_policy_parser(sub)
    _add_adopt_parser(sub)
    _add_r3_parser(sub)
    sub.add_parser("version", help="print the version")
    _add_root_parsers(sub)
    _add_pin_parsers(sub)
    return parser


def _add_pin_parsers(sub: argparse._SubParsersAction) -> None:
    pin = sub.add_parser(
        "pin",
        help="apply a reviewed pin-line record to a consumer's pinned workflows (ADR 0034)",
    )
    pin_sub = pin.add_subparsers(dest="pin_command", required=True)
    apply_parser = pin_sub.add_parser(
        "apply",
        help=(
            "apply establishments/<slug>.pin.json to the consumer's two "
            "change-harness workflows; refuses anything the record does not name"
        ),
    )
    apply_parser.add_argument("--root", required=True, type=Path,
                              help="the consumer repository root")
    apply_parser.add_argument("--record", required=True, type=Path,
                              help="the reviewed establishments/<slug>.pin.json")
    apply_parser.add_argument("--actor", required=True,
                              help="the authenticated GitHub login performing the move")
    apply_parser.add_argument("--audited-ref", action="append", default=[],
                              help="an audited harness commit `to` may name (repeatable; "
                                   "default: the compiled AUDITED_REUSE_REFS)")
    apply_parser.add_argument("--dry-run", action="store_true",
                              help="print the refusal or the intended writes, change nothing")
    apply_parser.add_argument("--json", action="store_true")


def _run_pin(args: argparse.Namespace) -> int:
    from ..root import pin as pin_mod
    from ..root import pin_lines
    import json as _json

    record: object = None
    try:
        record = _json.loads(args.record.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        record = None
    if isinstance(record, dict):
        record["_digest"] = pin_lines.sha256_digest(args.record.read_bytes())

    if args.audited_ref:
        audited = frozenset(args.audited_ref)
    else:
        audited = _default_audited_refs()

    result = pin_mod.apply_record(
        args.root,
        record if isinstance(record, dict) else None,
        actor=args.actor,
        audited_refs=audited,
        audited_establishment=pin_lines.AUDITED_ESTABLISHMENT_REFS,
        dry_run=args.dry_run,
    )
    payload = {
        "ok": result.ok,
        "dry_run": bool(args.dry_run),
        "pin": result.pin,
        "record_digest": result.record_digest,
        "commit": result.pin,
        "writes": sorted(result.writes),
        "errors": result.errors,
    }
    if args.json:
        print(_json.dumps(payload, indent=2, sort_keys=True))
    elif result.ok:
        print("pin-line applied: %s" % result.pin)
        for relative in sorted(result.writes):
            print("  wrote %s" % relative)
        if result.record_digest:
            print("record digest: %s" % result.record_digest)
    else:
        for error in result.errors:
            print(error)
    return 0 if result.ok else 1


def _default_audited_refs() -> frozenset[str]:
    """The audited harness commits ``to`` may name, as compiled here.

    Read from ``scripts/check_lightweight_trust.py`` - the same literal a
    consumer's gate uses - so the tool and the gate cannot disagree about which
    ``to`` values are reviewed. When the script cannot be imported (a tree
    without ``scripts/``) the set is empty and every ``to`` is refused, which is
    the fail-closed direction.
    """

    try:
        module = _load_script("check_lightweight_trust")
    except (OSError, ImportError):
        return frozenset()
    return frozenset(getattr(module, "AUDITED_REUSE_REFS", frozenset()))


ROOT_DOCUMENT_SIGNATURE_SCHEMA = "change-harness/root-document-signature/v0.1"


def _root_store(args: argparse.Namespace) -> tuple[Any, str]:
    """Build the custody store named by ``--store`` for a local root key."""

    from ..root import root_custody

    if args.store == "keychain":
        return root_custody.KeychainStore(args.service, args.account), "keychain"
    if args.path is None:
        raise root_custody.CustodyError("--path is required with --store file")
    name = args.passphrase_env
    if not isinstance(name, str) or not name.strip():
        raise root_custody.CustodyError("--passphrase-env must name an environment variable")
    passphrase = os.environ.get(name)
    if not passphrase:
        raise root_custody.CustodyError(
            f"passphrase environment variable {name} is not set or empty; "
            "export it rather than typing the passphrase into the command line"
        )
    return root_custody.EncryptedFileStore(args.path, passphrase), "file"


def _canonical_document_bytes(data: bytes) -> bytes:
    """The exact bytes sign-doc and verify-doc both bind a signature to.

    Root documents are JSON objects, and a signature must survive a whitespace
    or key-order change that leaves the document itself unchanged. Signing the
    compact, key-sorted serialisation makes that true for both ends because
    they call this one function.
    """

    from ..root import root_sign

    try:
        parsed = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise root_sign.RootSignError(f"document is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise root_sign.RootSignError("document must be a JSON object")
    return json.dumps(parsed, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _document_digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _write_atomic_json(
    target: Path,
    payload: Mapping[str, Any],
    *,
    force: bool,
    document: Path | None = None,
) -> None:
    """Write ``payload`` to ``target`` atomically without following symlinks."""

    from ..root import root_custody

    try:
        info = target.lstat()
    except FileNotFoundError:
        info = None
    except OSError:
        raise root_custody.CustodyError("cannot inspect the signature output path") from None
    if info is not None:
        if stat.S_ISLNK(info.st_mode):
            raise root_custody.CustodyError(
                "refusing to write the signature through a symlink"
            )
        if not stat.S_ISREG(info.st_mode):
            raise root_custody.CustodyError(
                "refusing to write the signature to a non-regular file"
            )
        if not force:
            raise root_custody.CustodyError(
                f"{target} already exists; pass --force to replace it"
            )
    if document is not None and target.resolve() == document.resolve():
        raise root_custody.CustodyError(
            "refusing to overwrite the document with its signature; choose another --out"
        )
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    descriptor = -1
    temporary: str | None = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
        )
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            descriptor = -1
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        temporary = None
    except OSError:
        raise root_custody.CustodyError(
            "cannot write the signature file atomically"
        ) from None
    finally:
        if descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError:
                pass
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def _resolve_public_key(value: str) -> str:
    """Accept a literal base64 key, a file holding one, or keygen/sign-doc JSON."""

    from ..root import root_custody

    candidate = Path(value)
    try:
        is_file = candidate.is_file()
    except OSError:
        is_file = False
    if is_file:
        text = candidate.read_text(encoding="utf-8-sig").strip()
        if not text:
            raise root_custody.CustodyError("public key file is empty")
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            embedded = parsed.get("public_key")
            if not isinstance(embedded, str) or not embedded.strip():
                raise root_custody.CustodyError(
                    "public key JSON does not contain a public_key field"
                )
            text = embedded.strip()
        if "-----BEGIN" in text:
            raise root_custody.CustodyError(
                "verify-doc takes a raw base64 Ed25519 public key, not PEM; "
                "extract the base64 key from the ceremony output"
            )
        value = text
    try:
        root_custody.key_id_for_public_key(value)
    except root_custody.CustodyError:
        if candidate.suffix or os.sep in value:
            raise root_custody.CustodyError(
                f"public key file {value} does not exist or is unreadable"
            ) from None
        raise
    return value


def _load_signature_file(path: str | Path) -> tuple[str, dict[str, Any] | None]:
    """Return ``(base64 signature, envelope-or-None)`` from a file or literal."""

    from ..root import root_sign

    candidate = Path(path)
    try:
        is_file = candidate.is_file()
    except OSError:
        is_file = False
    if is_file:
        text = candidate.read_text(encoding="utf-8-sig").strip()
    else:
        text = str(path).strip()
        # A missing path is an input error, not a malformed signature value.
        # Ed25519 signatures are 88 base64 characters and never contain a dot.
        if candidate.suffix or (os.sep in text and len(text) != 88):
            raise root_sign.RootSignError(f"signature file {text} does not exist")
    if not text:
        raise root_sign.RootSignError("signature file is empty")
    try:
        parsed = json.loads(text)
    except ValueError:
        return text, None
    if isinstance(parsed, str):
        if not parsed.strip():
            raise root_sign.RootSignError("signature file is empty")
        return parsed.strip(), None
    if not isinstance(parsed, dict):
        raise root_sign.RootSignError(
            "signature file must contain a JSON object or a base64 signature"
        )
    signature = parsed.get("signature")
    if not isinstance(signature, str) or not signature.strip():
        raise root_sign.RootSignError("signature file does not contain a signature")
    return signature.strip(), parsed


def _run_root_keygen(args: argparse.Namespace) -> int:
    from ..root import root_custody

    try:
        store, kind = _root_store(args)
        if store.exists() and not args.force:
            print(
                "error: a root key already exists in the chosen store; "
                "pass --force to replace it",
                file=sys.stderr,
            )
            return 2
        key = root_custody.generate_root_key()
        store.save(key)
    except root_custody.CustodyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    payload: dict[str, Any] = {
        "ok": True,
        "store": kind,
        "public_key": key.public_key_b64,
        "key_id": key.key_id,
        "fingerprint": key.fingerprint,
    }
    if kind == "file":
        payload["path"] = str(args.path)
    else:
        payload["service"] = args.service
        payload["account"] = args.account
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def _run_root_sign_doc(args: argparse.Namespace) -> int:
    from ..root import root_custody
    from ..root import root_sign

    try:
        # ADR 0006: a root signature is a ceremony, not a service call. The
        # passphrase may come from an environment variable (the key at rest is
        # still encrypted), but the human decision to sign must be made at a
        # terminal. Without this, any non-interactive caller—an agent, a script
        # with the env var exported—can mint a root signature unattended, which
        # is exactly what ADR 0006 forbids. `ch root sign` already enforces this;
        # sign-doc reads the same gate so the two cannot drift.
        confirmed = root_sign.operator_confirmed(
            "Sign this document with the locally stored root key? [y/N] ",
            out=sys.stderr,
        )
        # The prompt says [y/N]: a n or a bare newline must not sign. Asking and
        # then ignoring the answer is worse than not asking—it looks like a gate
        # while any keypress passes. Nothing is loaded before this point, so a
        # refusal leaves no trace.
        if not confirmed:
            print("refused: no confirmation given", file=sys.stderr)
            return root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE]
        store, kind = _root_store(args)
        key = store.load()
        data = args.document.read_bytes()
        payload = _canonical_document_bytes(data)
        signature = root_custody.sign_payload(key, payload)
        result: dict[str, Any] = {
            "schema": ROOT_DOCUMENT_SIGNATURE_SCHEMA,
            "document": args.document.name,
            "digest": _document_digest(payload),
            "signature": signature,
            "public_key": key.public_key_b64,
            "key_id": key.key_id,
            "fingerprint": key.fingerprint,
            "store": kind,
        }
        if args.out is not None:
            _write_atomic_json(
                args.out, result, force=args.force, document=args.document
            )
    except root_sign.RootSignRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE]
    except (root_custody.CustodyError, root_sign.RootSignError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def _run_root_sign_bundle(args: argparse.Namespace) -> int:
    from ..root import root_custody
    from ..root import root_sign

    try:
        if args.out is not None and args.out.resolve() == args.document.resolve():
            print(
                "error: --out must not replace the document",
                file=sys.stderr,
            )
            return 2
        if not root_sign.operator_confirmed(
            "Sign this document with the locally stored root key? [y/N] ",
            out=sys.stderr,
        ):
            print("refused: no confirmation given", file=sys.stderr)
            return root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE]
        store, kind = _root_store(args)
        key = store.load()
        result = root_sign.sign_document(
            args.document,
            key_id=key.key_id,
            signer=lambda payload: root_custody.sign_payload(key, payload),
            out=args.out,
            confirm=None,
            force=args.force,
        )
    except root_sign.RootSignRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE]
    except (root_custody.CustodyError, root_sign.RootSignError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "ok": True,
                "store": kind,
                "public_key": key.public_key_b64,
                **result,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _run_root_sign_registry(args: argparse.Namespace) -> int:
    from ..custody import registry as registry_mod
    from ..root import root_custody
    from ..root import root_sign

    try:
        try:
            document = json.loads(
                args.registry.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError) as exc:
            print(f"error: cannot read registry: {exc}", file=sys.stderr)
            return 2
        if not isinstance(document, dict):
            print("error: registry must be a JSON object", file=sys.stderr)
            return 2
        if not root_sign.operator_confirmed(
            "Sign this seat registry with the locally stored root key? [y/N] ",
            out=sys.stderr,
        ):
            print("refused: no confirmation given", file=sys.stderr)
            return root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE]
        store, kind = _root_store(args)
        key = store.load()
        signed = registry_mod.sign_registry(
            document,
            key_id=key.key_id,
            signer=lambda payload: root_custody.sign_payload(key, payload),
        )
        _write_atomic_json(
            args.out,
            signed,
            force=args.force,
            document=args.registry,
        )
    except root_sign.RootSignRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE]
    except (
        root_custody.CustodyError,
        root_sign.RootSignError,
        registry_mod.SeatRegistryError,
        OSError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "ok": True,
                "store": kind,
                "public_key": key.public_key_b64,
                "key_id": key.key_id,
                "registry": str(args.registry),
                "out": str(args.out),
                "digest": registry_mod.registry_digest(signed),
                "signature_key_id": key.key_id,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _run_root_verify_doc(args: argparse.Namespace) -> int:
    from ..root import root_custody
    from ..root import root_sign

    try:
        public_key = _resolve_public_key(args.public_key)
        key_id = root_custody.key_id_for_public_key(public_key)
        data = args.document.read_bytes()
        payload = _canonical_document_bytes(data)
        signature, envelope = _load_signature_file(args.signature)
    except (root_custody.CustodyError, root_sign.RootSignError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    digest = _document_digest(payload)
    verdict: dict[str, Any] = {
        "valid": False,
        "detail": "",
        "document": str(args.document),
        "signature": str(args.signature),
        "digest": digest,
        "public_key": public_key,
        "key_id": key_id,
    }
    if envelope is not None:
        claimed_key = envelope.get("public_key")
        if isinstance(claimed_key, str) and claimed_key.strip():
            if claimed_key.strip() != public_key:
                verdict["detail"] = "signature was made by a different public key"
                print(json.dumps(verdict, indent=2, sort_keys=True))
                return 1
        claimed_key_id = envelope.get("key_id")
        if isinstance(claimed_key_id, str) and claimed_key_id.strip():
            if claimed_key_id.strip() != key_id:
                verdict["detail"] = "signature key_id does not match the supplied public key"
                print(json.dumps(verdict, indent=2, sort_keys=True))
                return 1
        claimed_digest = envelope.get("digest")
        if isinstance(claimed_digest, str) and claimed_digest.strip():
            if claimed_digest.strip() != digest:
                verdict["detail"] = (
                    f"document digest {digest} does not match the signed "
                    f"{claimed_digest.strip()}"
                )
                print(json.dumps(verdict, indent=2, sort_keys=True))
                return 1
        claimed_document = envelope.get("document")
        if isinstance(claimed_document, str) and claimed_document.strip():
            if claimed_document.strip() != args.document.name:
                verdict["detail"] = (
                    "signature names a different document: "
                    f"{claimed_document.strip()!r} != {args.document.name!r}"
                )
                print(json.dumps(verdict, indent=2, sort_keys=True))
                return 1
    accepted = root_custody.verify_payload(public_key, payload, signature)
    verdict["valid"] = accepted
    verdict["detail"] = (
        "signature verified and document matches"
        if accepted
        else "signature did not verify with the supplied public key"
    )
    print(json.dumps(verdict, indent=2, sort_keys=True))
    return 0 if accepted else 1


def _run_root(args: argparse.Namespace) -> int:
    from ..root import root_sign

    if args.root_command == "keygen":
        return _run_root_keygen(args)

    if args.root_command == "sign-doc":
        return _run_root_sign_doc(args)

    if args.root_command == "sign-bundle":
        return _run_root_sign_bundle(args)

    if args.root_command == "sign-registry":
        return _run_root_sign_registry(args)

    if args.root_command == "verify-doc":
        return _run_root_verify_doc(args)

    if args.root_command == "sign":
        try:
            confirmed = root_sign.operator_confirmed(
                "Sign this document with the offline root key? [y/N] "
            )
            # A root-approval document carries its own signature field, so it
            # must be signed over the body with that field removed; other root
            # documents are signed as-is. Detect the schema rather than ask.
            binder = None
            from ..verification import root_approval as approval_module

            try:
                candidate = json.loads(
                    args.document.read_text(encoding="utf-8-sig")
                )
                if (
                    isinstance(candidate, dict)
                    and candidate.get("schema") == approval_module.APPROVAL_SCHEMA
                ):
                    binder = approval_module.bind_approval_payload
            except (OSError, ValueError):
                binder = None
            result = root_sign.sign_document(
                args.document,
                key_id=args.key_id,
                signer=root_sign.cosign_signer(args.cosign, args.key),
                out=args.out,
                confirm=lambda _summary: confirmed,
                force=args.force,
                out_stream=sys.stderr,
                payload_binder=binder,
            )
        except root_sign.RootSignRefused as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE]
        except (root_sign.RootSignError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps({"ok": True, **result}, indent=2, sort_keys=True))
        return 0

    if args.root_command in ("upload-approval", "upload"):
        return _run_root_upload(args)

    if args.root_command == "verify":
        result = _verify_root(args)
        if args.json:
            print(json.dumps(result.as_dict(), indent=2, sort_keys=True))
        else:
            print(root_sign.render_human(result))
        return result.exit_code

    if args.root_command == "approve":
        return _run_root_approve(args)

    if args.root_command == "pending":
        return _run_root_pending(args)

    if args.root_command == "policy":
        return _run_root_policy(args)

    print(f"unknown root command: {args.root_command}", file=sys.stderr)
    return 2


def _run_root_pending(args: argparse.Namespace) -> int:
    from ..custody import root_approval_flow as flow

    root = (args.root or Path.cwd()).resolve()
    try:
        repo = args.repo or flow.infer_repo(root)
        rows = flow.pending_approvals(root, repo=repo, forge=flow.GhForge())
    except Exception as exc:  # noqa: BLE001 - owner-facing one-line error
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"ok": True, "pending": rows}, indent=2, sort_keys=True))
    else:
        if not rows:
            print("no C0 pull requests are awaiting root approval")
        for row in rows:
            print(f"#{row['pr']} {row['title']} [{row['state']}] {row['next_action']}")
    return 0


def _run_root_approve(args: argparse.Namespace) -> int:
    import os

    from ..custody import root_approval_flow as flow
    from ..custody import root_approval_upload as upload_module
    from ..root import root_sign

    root = (args.root or Path.cwd()).resolve()
    try:
        repo = args.repo or flow.infer_repo(root)
        key = args.key or (
            Path(os.environ["CHANGE_HARNESS_ROOT_KEY"])
            if os.environ.get("CHANGE_HARNESS_ROOT_KEY")
            else None
        )
        if key is None:
            raise flow.FlowError(
                "offline root key not resolved; set CHANGE_HARNESS_ROOT_KEY or pass --key"
            )
        result = flow.approve_pr(
            args.pr,
            repo=repo,
            root=root,
            key=key,
            cosign=args.cosign,
            workflow=args.workflow,
            dry_run=args.dry_run,
            out=sys.stderr if args.json else sys.stdout,
        )
    except root_sign.RootSignRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE]
    except (flow.FlowError, root_sign.RootSignError, upload_module.UploadError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    elif not args.dry_run:
        print("root approval uploaded and verdict rerun triggered")
    return 0


def _run_root_policy(args: argparse.Namespace) -> int:
    """Draft, validate and optionally write a first risk policy.

    Validation runs before anything is printed as a plan too: the adopter should
    not be handed a draft that would be refused at --apply time. A refusal
    returns non-zero and names the field so the fix is one edit away.
    """

    from ..custody import root_policy as policy_module
    from . import repo_root

    try:
        # The root `ch root policy` scans is resolved, not assumed: `--root .`
        # from a nested module names the module, so the helper walks up to the
        # repository that owns it (or refuses when there is none).
        resolved_root = repo_root.resolve_root(
            explicit=getattr(args, "root", None),
            required_for="ch root policy",
        )
        # Where the flag points and whose listing makes the tiers are two
        # questions. The second one is answered by the repository git records for
        # it, so a draft taken from a nested module matches the repository's own.
        _, scope = repo_root.drafter_scope(resolved_root)
        if scope is None:
            # Outside the module the container layout is the only name it has:
            # `host/modules/payments` is reached by looking down from the host,
            # which no upward walk can do.
            scope = repo_root.sole_nested_module(resolved_root)
        # Choosing the tree on the adopter's behalf must be visible: a policy is
        # built from one directory listing and the reader has to know which.
        if scope is not None and scope != resolved_root and not args.json:
            print(
                f"# tiers read from: {scope} (the module under {resolved_root})",
                file=sys.stderr,
            )
        draft = policy_module.draft_policy(
            resolved_root,
            identity=scope,
            profile=args.profile,
            default_risk=args.default_risk or policy_module.DEFAULT_DEFAULT_RISK,
            output=args.out,
        )
        # The draft is checked for *buildability* here even when nothing is
        # written, so `ch root policy --root .` is a real dry run.
        policy_module.validate_draft(
            draft.document, schema_path=args.schema
        )
    except repo_root.RepoRootError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except policy_module.RootPolicyError as exc:
        field = f" (field: {exc.field})" if exc.field else ""
        print(f"error: {exc}{field}", file=sys.stderr)
        return 2

    # State which tree the draft was derived from: a policy is only meaningful
    # relative to the root it scanned, so the header names it on both paths.
    header = f"# root: {resolved_root}\n"
    if not args.apply:
        if args.json:
            print(
                json.dumps(
                    {
                        "ok": True,
                        "written": False,
                        "root": str(resolved_root),
                        "tiers_root": str(scope if scope is not None else resolved_root),
                        **draft.describe(),
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
        else:
            print(header, end="")
            print(policy_module.render(draft.document), end="")
            print(f"\n# draft only; nothing written. --apply would write {draft.output}", file=sys.stderr)
        return 0

    try:
        written = policy_module.write_policy(draft, force=args.force)
    except policy_module.RootPolicyError as exc:
        field = f" (field: {exc.field})" if exc.field else ""
        print(f"error: {exc}{field}", file=sys.stderr)
        return 2

    if args.json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "written": True,
                    "root": str(resolved_root),
                    "output": str(written),
                    "policy": draft.document,
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(header, end="")
        print(f"wrote {written}")
    return 0


def _run_root_upload(args: argparse.Namespace) -> int:
    """ADR 0013 §6: offer the signed pair to the verdict workflow.

    The transport is ``gh api`` because ``gh`` is the one authenticated GitHub
    client an owner already has; the only secret it uses is that session, never a
    root key. ``--print-plan`` exists so an owner can inspect the request before
    sending it, and so the tests can check the exact payload without a network.
    """

    import subprocess

    from ..custody import root_approval_upload as upload_module

    bundle = args.bundle or args.document.with_name(
        upload_module.BUNDLE_NAME
    )
    workflow = args.workflow or upload_module.VERDICT_WORKFLOW
    try:
        if args.print_plan:
            plan = upload_module.dispatch_plan(
                args.document,
                bundle,
                pr=args.pr,
                ref=args.ref,
                live_head=args.head,
            )
            print(
                json.dumps(
                    {
                        "ok": True,
                        "workflow": workflow,
                        "endpoint": (
                            f"repos/{args.repo}/actions/workflows/{workflow}/dispatches"
                        ),
                        "body": plan.payload(),
                        "binding": json.loads(
                            upload_module.pr_binding_bytes(plan.pr).decode("utf-8")
                        ),
                        "note": "plan only; nothing was dispatched",
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
            return 0

        gh = shutil.which("gh")
        if gh is None:
            print(
                "error: gh is not on PATH; use --print-plan and dispatch manually",
                file=sys.stderr,
            )
            return 2

        def dispatch(name: str, body: Mapping[str, Any]) -> None:
            # Resolve through PATH at call time: the same `gh` the check above
            # found. Patch targets are module-level, so this stays a plain call.
            completed = subprocess.run(
                [gh,
                    "api",
                    "--method",
                    "POST",
                    f"repos/{args.repo}/actions/workflows/{name}/dispatches",
                    "--input",
                    "-",
                ],
                input=json.dumps(body).encode("utf-8"),
                capture_output=True,
                check=False,
            )
            if completed.returncode != 0:
                detail = completed.stderr.decode("utf-8", "replace").strip()
                raise upload_module.UploadError(
                    f"gh api exited {completed.returncode}: {detail}"
                )

        def read_head(repo: str, pr: int) -> str:
            # One read, no writes: the PR's live head, exactly as the verdict
            # job will read it. `--no-head-check` skips this and leaves the
            # binding to the verdict run, which still compares head_sha.
            try:
                completed = subprocess.run(
                    [
                        gh,
                        "api",
                        f"repos/{repo}/pulls/{pr}",
                        "--jq",
                        ".head.sha",
                    ],
                    capture_output=True,
                    check=False,
                )
            except OSError as exc:
                raise upload_module.UploadError(
                    f"cannot run {gh} to read the head of PR #{pr}: {exc}; "
                    "pass --head <sha> or --no-head-check"
                ) from exc
            if completed.returncode != 0:
                detail = completed.stderr.decode("utf-8", "replace").strip()
                raise upload_module.UploadError(
                    f"cannot read head of PR #{pr} ({completed.returncode}): "
                    f"{detail}; pass --head <sha> or --no-head-check"
                )
            stdout = completed.stdout or b""
            if isinstance(stdout, str):
                return stdout.strip()
            return stdout.decode("utf-8", "replace").strip()

        # Only a live read is attempted when the owner did not pass --head and
        # did not opt out; an explicit --no-head-check must not fall back to a
        # forge read (it is the documented offline path).
        head_source = None
        if not args.no_head_check and not args.head:
            head_source = read_head

        upload_module.upload(
            args.document,
            bundle,
            pr=args.pr,
            dispatch=dispatch,
            ref=args.ref,
            workflow=workflow,
            live_head=args.head or None,
            repo=args.repo,
            head=head_source,
        )
    except upload_module.UploadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "ok": True,
                "workflow": workflow,
                "pr": args.pr,
                "note": (
                    "dispatched; the run for this PR now carries the "
                    f"root-approval artifact, bound to PR #{args.pr}"
                ),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _verify_root(args: argparse.Namespace):
    from ..root import root_sign

    bundle = args.bundle or root_sign.default_bundle_path(args.document)
    verifier = None
    if args.public_key is not None:
        if not args.public_key.is_file():
            return root_sign.VerifyResult(
                root_sign.VERDICT_UNAVAILABLE,
                f"public key {args.public_key} is missing",
                str(args.document),
                str(bundle),
            )
        verifier = root_sign.cosign_verifier(args.cosign, args.public_key)
    # Match the signing side: a root-approval document is verified over the
    # body with its signature field removed.
    signed_payload = None
    from ..verification import root_approval as approval_module

    try:
        candidate = json.loads(args.document.read_text(encoding="utf-8-sig"))
        if (
            isinstance(candidate, dict)
            and candidate.get("schema") == approval_module.APPROVAL_SCHEMA
        ):
            signed_payload = approval_module.bind_approval_payload
    except (OSError, ValueError):
        signed_payload = None
    return root_sign.verify_root_document(
        args.document,
        bundle,
        verifier=verifier,
        known_key_ids=set(args.key_id) if args.key_id else None,
        signed_payload=signed_payload,
    )


def _landing_error(message: str) -> dict[str, Any]:
    return {
        "schema": "change-harness/landing-check/v0.1",
        "mode": "shadow",
        "state": "INVALID",
        "ok": False,
        "reason": message,
        "authorizes_merge": False,
        "authorizes_landing": False,
        "non_authoritative": True,
        "read_only": True,
        "executes_merge": False,
        "external_actions": False,
    }


def _run_landing_check(args: argparse.Namespace) -> int:
    from ..merge_queue import landing_check_document

    try:
        _permit_bytes, permit = _read(args.permit)
        _observation_bytes, observation = _read(args.observation)
        consumed_slots: list[dict[str, Any]] = []
        if args.consumed_slots is not None:
            _slot_bytes, slot_document = _read(args.consumed_slots)
            if isinstance(slot_document, list):
                consumed_slots = slot_document
            elif isinstance(slot_document, dict):
                consumed_slots = [slot_document]
            else:
                raise ValueError(
                    "consumed slots must be a JSON object or list"
                )
        report = landing_check_document(
            permit,
            observation,
            landed_commit=args.landed_commit,
            landed_tree=args.landed_tree,
            consumed_slots=consumed_slots,
            now=args.now,
        )
    except (OSError, ValueError, TypeError) as exc:
        print(
            json.dumps(_landing_error(str(exc)), indent=2, sort_keys=True)
        )
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["state"] == "LANDED" else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # A usage error already printed the complaint. Add one complete,
        # executable command so the reader does not have to assemble the
        # flags from --help or from a design document. verify-profile is the
        # most common entry point, so a top-level mistake (no subcommand
        # recognised) and a verify-profile mistake both get its full example.
        # Any other recognised subcommand gets a generic pointer instead, so
        # `ch observe` is never told to run verify-profile.
        if exc.code not in (0, None):
            words = list(sys.argv[1:] if argv is None else argv)
            subcommands = next(
                (
                    set(action.choices)
                    for action in parser._actions
                    if isinstance(action, argparse._SubParsersAction)
                ),
                set(),
            )
            if "verify-profile" in words or not subcommands.intersection(words):
                print(f"try: {VERIFY_PROFILE_EXAMPLE}", file=sys.stderr)
            else:
                print("try: ch <command> --help", file=sys.stderr)
        raise
    if args.command == "verify-profile" and args.out is None:
        args.out = Path(DEFAULT_REPORT_PATH)

    if args.command == "verify":
        try:
            bundle_bytes, bundle = _read(args.bundle)
            permit_bytes, permit = _read(args.permit)
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "errors": [f"malformed input: {exc}"]}, indent=2))
            return 1
        bindings, binding_errors = _live_trust_bindings(args)
        try:
            _key, ledger_trusted = _ledger_key_material(
                args, require_signing=False
            )
            ledger_floor = _ledger_epoch_floor(args.ledger_dir, ledger_trusted)
        except ValueError as exc:
            print(json.dumps({"ok": False, "errors": [str(exc)]}, indent=2))
            return 1
        errors = verify_documents(
            bundle,
            permit,
            live_bindings=bindings,
            expected_workflow_path=args.expected_workflow_path,
            epoch_floor=ledger_floor,
            **_root_approval_inputs(args, permit),
        )
        errors.extend(binding_errors)
        evidence_ok, evidence_errors = _verify_signature(
            bundle_bytes,
            args.signature_bundle,
            args.public_key,
            args.public_key_digest,
            args.cosign,
            "evidence",
        )
        permit_ok, permit_errors = _verify_signature(
            permit_bytes,
            args.permit_signature_bundle,
            args.permit_public_key,
            args.permit_public_key_digest,
            args.cosign,
            "permit",
        )
        errors.extend(evidence_errors)
        errors.extend(permit_errors)
        signatures_verified = evidence_ok and permit_ok
        consumption = None
        if args.ledger_dir:
            if not args.request_id:
                parser.error("--request-id is required with --ledger-dir")
            if ledger_trusted:
                ledger = LocalLedger(
                    args.ledger_dir, trusted_keys=ledger_trusted
                )
            else:
                ledger = LocalLedger(args.ledger_dir)
            result = ledger.lookup(permit, args.request_id)
            if ledger_trusted and result.state in (
                "UNSIGNED_LEGACY",
                "SIGNATURE_INVALID",
                "BINDING_MISMATCH",
                "CORRUPT",
            ):
                errors.append(f"ledger record is not authoritative: {result.reason}")
            consumption = {
                "checked": True,
                "state": result.state,
                "consumed": result.ok and result.state == "CONSUMED",
            }
            if args.ledger_checkpoint is not None:
                checkpoint_errors = ledger.verify_checkpoint(
                    args.ledger_checkpoint
                )
                errors.extend(
                    f"ledger checkpoint: {error}" for error in checkpoint_errors
                )
        elif args.ledger_checkpoint is not None:
            parser.error("--ledger-checkpoint is required with --ledger-dir")
        report = build_report(
            bundle,
            permit,
            errors,
            consumption=consumption,
            signatures_verified=signatures_verified,
        )
        if args.report_out:
            write_report(args.report_out, report)
        print(json.dumps(report, indent=2, sort_keys=True))
        return report["exit_code"]

    if args.command == "consume":
        try:
            bundle_bytes, bundle = _read(args.bundle)
            permit_bytes, permit = _read(args.permit)
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "state": "REFUSED", "errors": [f"malformed input: {exc}"]}, indent=2, sort_keys=True))
            return 1
        bindings, binding_errors = _live_trust_bindings(args)
        try:
            ledger, ledger_trusted = _open_ledger(
                args, args.ledger_dir, require_signing=False
            )
            ledger_floor = _ledger_epoch_floor(args.ledger_dir, ledger_trusted)
        except ValueError as exc:
            print(json.dumps({"ok": False, "state": "REFUSED", "errors": [str(exc)]}, indent=2, sort_keys=True))
            return 1
        errors = verify_documents(
            bundle,
            permit,
            live_bindings=bindings,
            expected_workflow_path=args.expected_workflow_path,
            epoch_floor=ledger_floor,
            **_root_approval_inputs(args, permit),
        )
        errors.extend(binding_errors)
        if permit.get("phase") != "consumption":
            errors.append("permit phase is not consumption")
        evidence_ok, evidence_errors = _verify_signature(
            bundle_bytes,
            args.signature_bundle,
            args.public_key,
            args.public_key_digest,
            args.cosign,
            "evidence",
        )
        permit_ok, permit_errors = _verify_signature(
            permit_bytes,
            args.permit_signature_bundle,
            args.permit_public_key,
            args.permit_public_key_digest,
            args.cosign,
            "permit",
        )
        errors.extend(evidence_errors)
        errors.extend(permit_errors)
        if errors or not (evidence_ok and permit_ok):
            print(json.dumps({"ok": False, "state": "REFUSED", "errors": errors}, indent=2, sort_keys=True))
            return 1
        result = ledger.consume(permit, args.request_id)
        print(
            json.dumps(
                {"ok": result.ok, "state": result.state, "reason": result.reason, "record": result.record},
                indent=2,
                sort_keys=True,
            )
        )
        return 0 if result.ok else 1

    if args.command == "ledger":
        return _run_ledger(args)

    if args.command == "profile":
        try:
            planned = plan_verification(load_profile(args.file), args.cadence, args.risk)
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 2
        print(json.dumps({
            "ok": planned.ok,
            "cadence": planned.cadence,
            "risk": planned.risk,
            "selected": list(planned.selected),
            "required": list(planned.required),
            "missing": list(planned.missing),
            "blocked": planned.blocked,
            "reason": planned.reason,
        }, indent=2))
        return 0 if planned.ok else 1

    if args.command == "verify-profile":
        try:
            report = run_profile(
                load_profile(args.file),
                cadence=args.cadence,
                risk=args.risk,
                workdir=args.workdir,
                head_sha=args.head,
                out=args.out,
                artifacts=args.artifact,
                profile_path=args.file,
            )
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            return 2
        payload: dict[str, object] = {"ok": report["passed"], "out": str(args.out)}
        if not report["passed"]:
            # A red result must say why on stdout; the report file is the
            # record, not the only place the reason exists.
            payload["errors"] = failure_errors(report)
        print(json.dumps(payload, indent=2))
        return 0 if report["passed"] else 1

    if args.command == "runtime":
        try:
            runtime_result = run_runtime(
                args.runtime_command,
                out=args.out,
                cwd=args.cwd,
                timeout=args.timeout,
                head_sha=args.head,
                junit=args.junit,
            )
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 2
        print(json.dumps({"ok": True, "passed": runtime_result["passed"], "out": str(args.out)}, indent=2))
        return 0 if runtime_result["passed"] else 1

    if args.command == "bootstrap":
        return _run_bootstrap(args)

    if args.command in {"plan", "apply"}:
        return _run_settings(args.command, args)

    if args.command == "doctor":
        return _run_doctor(args)

    if args.command == "quorum":
        if args.quorum_command == "check":
            return _run_quorum_check(args)
        return 2

    if args.command == "reviewer":
        return _run_reviewer(args)

    if args.command == "setup":
        from ..policy.calibration import CalibrationError
        from ..review import reviewer_onboarding
        from ..setup import SetupError, build_setup

        try:
            plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
            document = build_setup(
                plan, root=args.root, write=args.write, force=args.force
            )
        except (
            OSError,
            ValueError,
            CalibrationError,
            reviewer_onboarding.ReviewerOnboardingError,
            SetupError,
        ) as exc:
            print(
                json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True),
                file=sys.stderr,
            )
            return 2
        print(json.dumps(document, indent=2, sort_keys=True))
        return 0

    if args.command == "demo":
        from ..demo import run_demo

        try:
            document = run_demo(args.root)
        except (OSError, ValueError) as exc:
            print(
                json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True),
                file=sys.stderr,
            )
            return 2
        print(json.dumps(document, indent=2, sort_keys=True))
        return 0

    if args.command == "gerrit":
        return _run_gerrit(args)

    if args.command == "gitlab":
        return _run_gitlab(args)

    if args.command == "onboard":
        return _run_onboard(args)

    if args.command == "ui":
        return _run_ui(args)

    if args.command == "server":
        return _run_server(args)

    if args.command == "protection":
        return _run_protection(args)

    if args.command == "policy":
        return _run_policy_calibrate(args)

    if args.command == "adopt":
        return _run_adopt(args)

    if args.command == "r3":
        return _run_r3(args)

    if args.command == "consumer-apply":
        from ..hosts.github_settings import main as settings_main

        settings_argv = [args.mode]
        if args.config is not None:
            settings_argv.extend(["--config", str(args.config)])
        if args.dry_run:
            settings_argv.append("--dry-run")
        settings_argv.extend(["--token-env", args.token_env])
        if args.api_base is not None:
            settings_argv.extend(["--api-base", args.api_base])
        if args.json:
            settings_argv.append("--json")
        return settings_main(settings_argv)

    if args.command == "why":
        try:
            why_result = explain_decision(
                args.change,
                policy_path=args.policy,
                bundle_path=args.bundle,
                permit_path=args.permit,
                paths=args.paths,
                repo=args.repo,
                base=args.base,
                head=args.head,
                profile_path=args.profile,
                now=args.now,
            )
        except (OSError, ValueError, PolicyError, AuditError) as exc:
            failed = error_document("why", str(exc))
            print(json.dumps(failed, indent=2, sort_keys=True))
            return 2
        print(json.dumps(why_result, indent=2, sort_keys=True))
        return int(why_result["exit_code"])

    if args.command == "observe":
        try:
            observe_result = observe_repo(
                args.repo,
                policy_path=args.policy,
                profile_path=args.profile,
                base=args.base,
                head=args.head,
            )
        except (OSError, ValueError, PolicyError, AuditError) as exc:
            failed = error_document("observe", str(exc))
            print(json.dumps(failed, indent=2, sort_keys=True))
            return 2
        print(json.dumps(observe_result, indent=2, sort_keys=True))
        return int(observe_result["exit_code"])

    if args.command == "landing":
        return _run_landing_check(args)

    if args.command == "self-review":
        try:
            agent_map = load_agent_email_map(args.agents)
            commits: object = json.loads(args.commits.read_text(encoding="utf-8-sig"))
            if isinstance(commits, dict):
                commits = commits.get("commits", [])
            if not isinstance(commits, list):
                raise ValueError("commits file must be a JSON list or {\"commits\": [...]}")
            reviewers = [r.strip() for r in args.reviewers.split(",") if r.strip()]
            review_report = check_self_review(commits, reviewers, agent_map)
        except (OSError, ValueError) as exc:
            failed = error_document("self-review", str(exc))
            print(json.dumps(failed, indent=2, sort_keys=True))
            return 2
        document = review_report.as_dict()
        if args.out:
            args.out.write_text(
                json.dumps(document, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        print(json.dumps(document, indent=2, sort_keys=True))
        # Advisory: findings are reported, but a non-zero exit here must not be
        # wired into a required check. See the module docstring.
        return 0

    if args.command == "root":
        return _run_root(args)

    if args.command == "pin":
        return _run_pin(args)

    print(__version__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
