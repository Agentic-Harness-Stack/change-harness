#!/usr/bin/env python3
"""Install a keyless, non-root GitHub Actions runner for doc-harness heavy phases.

This installer is deliberately narrow. It registers one self-hosted runner for
one repository with role-specific labels, creates a dedicated ``gh-runner``
system user, and installs a hardened systemd service. It never reads root,
App, evidence, or permit key material, never injects ``CHANGE_HARNESS_*``
variables, and refuses privileged labels or token environment names.

The real install path needs root (``useradd`` and ``systemctl``). ``--dry-run``
is unprivileged, offline, and prints the full plan plus the rendered unit and
registration script so a reviewer can inspect it before anything changes.

Usage::

    sudo --preserve-env=RUNNER_REGISTRATION_TOKEN \
        python3 scripts/install_ecs_runner.py \
        --repo owner/repo --runner-version 2.327.1 --runner-sha256 <sha256>

    python3 scripts/install_ecs_runner.py --dry-run --repo owner/repo
"""

import argparse
import hashlib
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_UNIT_TEMPLATE = REPO_ROOT / "deploy" / "systemd" / "github-actions-runner.service"

DEFAULT_LABELS = "self-hosted,linux,x64,doc-harness,heavy"
DEFAULT_RUNNER_VERSION = "2.327.1"
DEFAULT_RUNNER_USER = "gh-runner"
DEFAULT_RUNNER_DIR = "/opt/actions-runner"
DEFAULT_TOKEN_ENV = "RUNNER_REGISTRATION_TOKEN"
SERVICE_NAME = "github-actions-runner.service"

REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
LABEL_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
TOKEN_ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

FORBIDDEN_LABEL_PARTS = frozenset(
    {
        "admission",
        "verify",
        "verdict",
        "merge",
        "permit",
        "evidence",
        "root",
        "sign",
        "signing",
        "signer",
        "trusted",
        "secret",
        "secrets",
        "key",
        "keys",
        "app",
        "deploy",
        "release",
    }
)
FORBIDDEN_USERS = frozenset(
    {"root", "ubuntu", "admin", "administrator", "sudo", "docker", "systemd", "nobody", "daemon", "bin", "sys"}
)
FORBIDDEN_TOKEN_ENV_PARTS = frozenset({"KEY", "KEYS", "PRIVATE", "PERMIT", "EVIDENCE", "ROOT", "APP", "SECRET", "SECRETS"})
FORBIDDEN_DIRS = ("/root", "/etc", "/usr", "/bin", "/sbin", "/boot", "/dev", "/proc", "/sys")


class InstallError(Exception):
    """A validation or installation step failed closed."""


@dataclass(frozen=True)
class RunnerConfig:
    repo: str
    runner_version: str
    labels: tuple[str, ...]
    runner_user: str
    runner_dir: str
    work_dir: str
    token_env: str
    runner_sha256: str | None
    ephemeral: bool
    runner_name: str
    unit_template: Path
    unit_path: PurePosixPath
    config_script_path: PurePosixPath

    @property
    def repo_url(self) -> str:
        return f"https://github.com/{self.repo}"

    @property
    def download_url(self) -> str:
        return (
            "https://github.com/actions/runner/releases/download/"
            f"v{self.runner_version}/actions-runner-linux-x64-{self.runner_version}.tar.gz"
        )

    @property
    def group(self) -> str:
        return self.runner_user

    @property
    def service_name(self) -> str:
        return SERVICE_NAME


def validate_repo(value: str) -> str:
    repo = (value or "").strip()
    parts = repo.split("/")
    if len(parts) != 2 or any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"--repo must be owner/repo, got {value!r}")
    if not REPO_RE.fullmatch(repo):
        raise ValueError(f"--repo contains unsupported characters: {value!r}")
    return repo


def parse_labels(value: str) -> list[str]:
    if not value or not value.strip():
        raise ValueError("--labels must contain at least one label")
    labels: list[str] = []
    seen: set[str] = set()
    for item in re.split(r"[,\s]+", value.strip()):
        label = item.strip()
        if not label or label in seen:
            continue
        if not LABEL_RE.fullmatch(label):
            raise ValueError(f"label {label!r} is not a valid GitHub Actions label")
        parts = {part.lower() for part in re.split(r"[-_.]", label) if part}
        forbidden = sorted(parts & FORBIDDEN_LABEL_PARTS)
        if forbidden:
            raise ValueError(
                f"label {label!r} implies a privileged role ({', '.join(forbidden)}); "
                "this runner is for tests/docs/benchmark/hidden work only"
            )
        seen.add(label)
        labels.append(label)
    if not labels:
        raise ValueError("--labels must contain at least one label")
    return labels


def validate_runner_user(value: str) -> str:
    user = (value or "").strip()
    if user.lower() in FORBIDDEN_USERS:
        raise ValueError(f"--runner-user must be a dedicated non-root account, got {value!r}")
    if not USER_RE.fullmatch(user):
        raise ValueError(f"--runner-user is not a valid Linux account name: {value!r}")
    return user


def validate_runner_version(value: str) -> str:
    version = (value or "").strip()
    if not VERSION_RE.fullmatch(version):
        raise ValueError(f"--runner-version must be MAJOR.MINOR.PATCH, got {value!r}")
    return version


def validate_sha256(value: str | None) -> str | None:
    if value is None or not str(value).strip():
        return None
    digest = str(value).strip()
    if not SHA256_RE.fullmatch(digest):
        raise ValueError("--runner-sha256 must be 64 hexadecimal characters")
    return digest.lower()


def validate_token_env(value: str) -> str:
    name = (value or "").strip()
    if not name or not TOKEN_ENV_RE.fullmatch(name):
        raise ValueError(f"--token-env is not a valid environment variable name: {value!r}")
    upper = name.upper()
    if upper.startswith("CHANGE_HARNESS_"):
        raise ValueError("--token-env must not read a CHANGE_HARNESS_* secret")
    parts = {part for part in upper.split("_") if part}
    forbidden = sorted(parts & FORBIDDEN_TOKEN_ENV_PARTS)
    if forbidden:
        raise ValueError(
            f"--token-env {name} looks like key material ({', '.join(forbidden)}); "
            "use a short-lived registration token variable"
        )
    return name


def validate_service_name(value: str) -> str:
    name = (value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.@-]+\.service", name):
        raise ValueError(f"invalid systemd service name: {value!r}")
    return name


def validate_install_dir(value: str, flag: str) -> str:
    raw = (value or "").strip()
    if not raw.startswith("/"):
        raise ValueError(f"{flag} must be an absolute POSIX path, got {value!r}")
    normalized = posixpath.normpath(raw)
    if normalized == "/" or ".." in PurePosixPath(normalized).parts:
        raise ValueError(f"{flag} must be a dedicated directory below /, got {value!r}")
    for forbidden in FORBIDDEN_DIRS:
        if normalized == forbidden or normalized.startswith(forbidden + "/"):
            raise ValueError(f"{flag} must not live under {forbidden}: {value!r}")
    return normalized


def build_config(args: argparse.Namespace) -> RunnerConfig:
    repo = validate_repo(args.repo)
    labels = tuple(parse_labels(args.labels))
    runner_version = validate_runner_version(args.runner_version)
    runner_user = validate_runner_user(args.runner_user)
    token_env = validate_token_env(args.token_env)
    runner_sha256 = validate_sha256(getattr(args, "runner_sha256", None))
    if runner_sha256 is None:
        raise ValueError(
            "--runner-sha256 is required; pin the archive digest from the "
            "actions/runner release checksum"
        )
    runner_name = (getattr(args, "runner_name", "") or "").strip()
    if runner_name and not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", runner_name):
        raise ValueError("--runner-name must be 1-64 characters of [A-Za-z0-9._-]")
    runner_dir = validate_install_dir(args.runner_dir, "--runner-dir")
    work_dir = validate_install_dir(args.work_dir or posixpath.join(runner_dir, "_work"), "--work-dir")
    unit_template = Path(args.unit_template)
    if not unit_template.is_file():
        raise InstallError(f"systemd unit template not found: {unit_template}")
    service_name = validate_service_name(SERVICE_NAME)
    unit_path = PurePosixPath(f"/etc/systemd/system/{service_name}")
    config_script_path = PurePosixPath(runner_dir) / "config-runner.sh"
    return RunnerConfig(
        repo=repo,
        runner_version=runner_version,
        labels=labels,
        runner_user=runner_user,
        runner_dir=runner_dir,
        work_dir=work_dir,
        token_env=token_env,
        runner_sha256=runner_sha256,
        ephemeral=bool(args.ephemeral),
        runner_name=runner_name,
        unit_template=unit_template,
        unit_path=unit_path,
        config_script_path=config_script_path,
    )


def render_systemd_unit(config: RunnerConfig, template_text: str) -> str:
    replacements = {
        "@REPO@": config.repo,
        "@RUNNER_USER@": config.runner_user,
        "@RUNNER_GROUP@": config.group,
        "@RUNNER_DIR@": config.runner_dir,
        "@WORK_DIR@": config.work_dir,
        "@RESTART_POLICY@": "on-failure" if config.ephemeral else "always",
    }
    unit = template_text
    for placeholder, value in replacements.items():
        unit = unit.replace(placeholder, value)
    leftover = re.search(r"@[A-Z][A-Z0-9_]*@", unit)
    if leftover:
        raise InstallError(f"unrendered systemd placeholder: {leftover.group(0)}")
    return unit


def render_config_script(config: RunnerConfig) -> str:
    if config.runner_name:
        name_arg = f"  --name {shlex.quote(config.runner_name)} \\"
    else:
        name_arg = '  --name "${RUNNER_NAME:-doc-harness-ecs-$(hostname)}" \\'
    lines = [
        "#!/bin/sh",
        "set -eu",
        "umask 077",
        f"cd {shlex.quote(config.runner_dir)}",
        ': "${RUNNER_TOKEN:?RUNNER_TOKEN must be provided by the installer}"',
        "exec ./config.sh \\",
        f"  --url {shlex.quote(config.repo_url)} \\",
        '  --token "$RUNNER_TOKEN" \\',
        name_arg,
        f"  --labels {shlex.quote(','.join(config.labels))} \\",
        f"  --work {shlex.quote(config.work_dir)} \\",
        "  --unattended \\",
        "  --replace" + (" \\" if config.ephemeral else ""),
    ]
    if config.ephemeral:
        lines.append("  --ephemeral")
    lines.append("")
    return "\n".join(lines)


def install_steps(config: RunnerConfig) -> list[str]:
    steps = [
        f"create system user {config.runner_user!r} with a nologin shell",
        f"create {config.runner_dir} and {config.work_dir} owned by {config.runner_user}",
        f"download {config.download_url} and verify its sha256",
        f"extract the runner archive into {config.runner_dir}",
        f"render {config.config_script_path} (token read from ${config.token_env} at runtime)",
        f"register with labels {','.join(config.labels)}"
        + (" and --ephemeral" if config.ephemeral else ""),
        f"install {config.unit_path}, daemon-reload, and enable --now {config.service_name}",
    ]
    return steps


def render_plan(config: RunnerConfig, *, token_present: bool) -> dict:
    template = config.unit_template.read_text(encoding="utf-8")
    warnings: list[str] = []
    if not token_present:
        warnings.append(
            f"registration token not present in ${config.token_env}; a real install would fail closed"
        )
    return {
        "ok": True,
        "dry_run": True,
        "repo": config.repo,
        "repo_url": config.repo_url,
        "runner_version": config.runner_version,
        "download_url": config.download_url,
        "runner_sha256": config.runner_sha256,
        "labels": list(config.labels),
        "runner_name": config.runner_name or "doc-harness-ecs-$(hostname)",
        "runner_user": config.runner_user,
        "runner_dir": config.runner_dir,
        "work_dir": config.work_dir,
        "ephemeral": config.ephemeral,
        "token_env": config.token_env,
        "token_present": token_present,
        "service_name": config.service_name,
        "unit_path": str(config.unit_path),
        "config_script_path": str(config.config_script_path),
        "steps": install_steps(config),
        "warnings": warnings,
        "systemd_unit": render_systemd_unit(config, template),
        "config_script": render_config_script(config),
    }


def sanitized_env(config: RunnerConfig, token: str) -> dict[str, str]:
    """Minimal environment for registration, never the caller's full environment."""
    return {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": config.runner_dir,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "RUNNER_TOKEN": token,
        "RUNNER_ALLOW_RUNASROOT": "0",
    }


def require_token(token: str) -> str:
    value = (token or "").strip()
    if not value:
        raise InstallError("registration token is empty; export a short-lived token and retry")
    return value


def require_root(euid: int | None = None) -> None:
    if euid is None:
        euid = int(getattr(os, "geteuid", lambda: -1)())
    if euid != 0:
        raise InstallError("must run as root (for example via sudo) to create the user and systemd unit")


def verify_archive(path: Path, expected_sha256: str | None) -> None:
    if not expected_sha256:
        raise InstallError("runner archive digest is required")
    digest = hashlib.sha256()
    try:
        with Path(path).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise InstallError(f"cannot read runner archive {path}: {exc}") from exc
    actual = digest.hexdigest()
    if actual != expected_sha256:
        raise InstallError(f"runner archive digest mismatch: expected {expected_sha256}, got {actual}")


def default_fetch(url: str, expected_sha256: str | None, dest_dir: str) -> Path:
    destination = Path(dest_dir) / "actions-runner.tar.gz"
    try:
        urllib.request.urlretrieve(url, destination)
    except OSError as exc:
        raise InstallError(f"failed to download {url}: {exc}") from exc
    verify_archive(destination, expected_sha256)
    return destination


def default_run(args: Sequence[str], **kwargs):
    return subprocess.run(list(args), **kwargs)


def install(
    config: RunnerConfig,
    token: str,
    *,
    run: Callable[..., object] | None = None,
    fetch: Callable[[str, str | None, str], Path] | None = None,
    euid: int | None = None,
) -> dict:
    """Perform the install. Validation happens before any command or network call."""
    if not config.runner_sha256:
        raise InstallError("runner archive digest is required")
    token = require_token(token)
    require_root(euid)
    command = run or default_run
    download = fetch or default_fetch

    existing = command(
        ["id", "-u", config.runner_user], check=False, capture_output=True, text=True
    )
    if getattr(existing, "returncode", 1) != 0:
        command(
            [
                "useradd",
                "--system",
                "--home-dir",
                config.runner_dir,
                "--shell",
                "/usr/sbin/nologin",
                config.runner_user,
            ],
            check=True,
        )
    command(
        [
            "install",
            "-d",
            "-o",
            config.runner_user,
            "-g",
            config.group,
            "-m",
            "0750",
            config.runner_dir,
            config.work_dir,
        ],
        check=True,
    )

    archive = Path(download(config.download_url, config.runner_sha256, config.runner_dir))
    verify_archive(archive, config.runner_sha256)
    command(["tar", "-xzf", str(archive), "-C", config.runner_dir], check=True)
    command(["chown", "-R", f"{config.runner_user}:{config.group}", config.runner_dir], check=True)

    script = Path(str(config.config_script_path))
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(render_config_script(config), encoding="utf-8")
    os.chmod(script, 0o700)
    command(["chown", f"{config.runner_user}:{config.group}", str(script)], check=True)
    command(
        [
            "runuser",
            "--user",
            config.runner_user,
            "--preserve-environment",
            "--",
            str(script),
        ],
        check=True,
        env=sanitized_env(config, token),
    )

    unit = Path(str(config.unit_path))
    unit.parent.mkdir(parents=True, exist_ok=True)
    template = Path(config.unit_template).read_text(encoding="utf-8")
    unit.write_text(render_systemd_unit(config, template), encoding="utf-8")
    os.chmod(unit, 0o644)
    command(["systemctl", "daemon-reload"], check=True)
    command(["systemctl", "enable", "--now", config.service_name], check=True)

    return {
        "ok": True,
        "repo": config.repo,
        "runner_version": config.runner_version,
        "labels": list(config.labels),
        "runner_user": config.runner_user,
        "runner_dir": config.runner_dir,
        "work_dir": config.work_dir,
        "ephemeral": config.ephemeral,
        "sha256_pinned": bool(config.runner_sha256),
        "systemd_unit": str(config.unit_path),
        "service_name": config.service_name,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="install-ecs-runner",
        description=(
            "Install a keyless, non-root GitHub Actions runner for doc-harness "
            "tests/docs/benchmark/hidden phases."
        ),
    )
    parser.add_argument("--repo", required=True, help="repository as owner/repo")
    parser.add_argument(
        "--token-env",
        default=DEFAULT_TOKEN_ENV,
        help=f"environment variable holding the registration token (default: {DEFAULT_TOKEN_ENV})",
    )
    parser.add_argument(
        "--runner-version",
        default=DEFAULT_RUNNER_VERSION,
        help=f"pinned actions/runner release version (default: {DEFAULT_RUNNER_VERSION})",
    )
    parser.add_argument(
        "--runner-sha256",
        default=None,
        help="required sha256 of the runner archive",
    )
    parser.add_argument(
        "--labels",
        default=DEFAULT_LABELS,
        help=f"comma-separated runner labels (default: {DEFAULT_LABELS})",
    )
    parser.add_argument(
        "--runner-user",
        default=DEFAULT_RUNNER_USER,
        help=f"dedicated system user (default: {DEFAULT_RUNNER_USER})",
    )
    parser.add_argument(
        "--runner-dir",
        default=DEFAULT_RUNNER_DIR,
        help=f"install directory (default: {DEFAULT_RUNNER_DIR})",
    )
    parser.add_argument(
        "--work-dir",
        default=None,
        help="runner work directory (default: <runner-dir>/_work)",
    )
    parser.add_argument(
        "--runner-name",
        default="",
        help="registered runner name (default: doc-harness-ecs-<hostname>)",
    )
    parser.add_argument(
        "--unit-template",
        default=str(DEFAULT_UNIT_TEMPLATE),
        help="systemd unit template path",
    )
    parser.add_argument(
        "--persistent",
        dest="ephemeral",
        action="store_false",
        help="disable --ephemeral for a long-lived host (ECS should stay ephemeral)",
    )
    parser.set_defaults(ephemeral=True)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the plan, unit, and registration script without changing the host",
    )
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    environ: dict[str, str] | None = None,
    *,
    run: Callable[..., object] | None = None,
    fetch: Callable[[str, str | None, str], Path] | None = None,
    euid: int | None = None,
) -> int:
    args = parse_args(argv)
    env = os.environ if environ is None else environ
    try:
        config = build_config(args)
        token = str(env.get(config.token_env, "") or "").strip()
        if args.dry_run:
            print(json.dumps(render_plan(config, token_present=bool(token)), indent=2, sort_keys=True))
            return 0
        if not token:
            raise InstallError(
                f"registration token is not set in ${config.token_env}; export a short-lived "
                "GitHub Actions runner registration token and retry"
            )
        summary = install(config, token, run=run, fetch=fetch, euid=euid)
    except (InstallError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True), file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

