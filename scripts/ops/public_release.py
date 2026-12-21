"""Prepare a sanitized public Change Harness Action release bundle.

``prepare_public_release`` stages the distribution tree with
:func:`tools.build_action_bundle.stage_bundle`, rewrites the private-source
references that must not survive into a public Action, recomputes the
distribution manifest over the rewritten bytes, and then requires
:func:`tools.public_action.scan_public_bundle` to report ``public: true``.

The rewrite is deterministic and text-only: every replacement is a fixed
string or a regular expression applied to UTF-8 or BOM-marked UTF-16/UTF-32
text, preserving the file's byte-order mark.  A staged file that is not
decodable as one of those encodings, or that contains NUL bytes without a
recognized BOM, is refused rather than passed through.  The tool is offline:
it never publishes, pushes, tags, uploads, or opens a network connection.  If
the gate still reports a violation, the staged output directory is removed and
the refusal is raised.

``prepare_public_workflow_carrier`` produces the thin public GitHub Actions
carrier from the sanitized bundle.  It keeps only workflow YAML and replaces
every harness checkout with a digest-pinned GitHub Packages image pull that
copies ``/change-harness`` into ``.change-harness``.  Build outputs live in the
package, not in Git; the carrier supplies only the workflow entry points that
GitHub Actions can call.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

PRIVATE_SOURCE = "Agentic-Harness-Stack/change-harness"
UI_PLACEHOLDER = "/home/you/src/repo"
UI_PLACEHOLDER_REPLACEMENT = "./path/to/repo"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
PACKAGE_REF_RE = re.compile(
    r"^ghcr\.io/[a-z0-9][a-z0-9._/-]*@sha256:[0-9a-f]{64}$"
)
HARNESS_BUNDLE_STEP_NAME = "Fetch Change Harness bundle from GitHub Packages"
DISTRIBUTION_ONLY_STEP_NAMES = frozenset(
    {
        "Resolve the harness repository owner and name",
        "Mint a token that can read the harness",
    }
)


def _load_sibling(name: str) -> Any:
    """Load a sibling tool whether this file is imported or run directly."""

    module_name = f"change_harness_public_release_{name}"
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    path = Path(__file__).resolve().with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


build_action_bundle = _load_sibling("build_action_bundle")
public_action = _load_sibling("public_action")


class PublicReleaseError(public_action.PublicBundleError):
    """A staged file cannot be decoded and sanitized safely."""


def _unsafe_file_error(relative: str, detail: str) -> PublicReleaseError:
    message = f"{relative} {detail}"
    return PublicReleaseError(message, _refusal_report(message, None))


WARN_STEP_NAME = "Warn when the harness checkout falls back off the App token"

# ``mechanism_token:`` declarations, including their description/required lines.
_SECRET_DECLARATION_RE = re.compile(
    r"(?im)^(?P<indent>[ \t]*)mechanism_token[ \t]*:[^\r\n]*(?:\r?\n)?"
    r"(?:(?P=indent)[ \t]+[^\r\n]*(?:\r?\n)?)*"
)

# Shell/YAML assignments to the private-source token environment variable.
_TOKEN_ASSIGNMENT_RE = re.compile(
    r"(?im)^[ \t]*(?:export[ \t]+)?mechanism_token[ \t]*=[^\r\n]*(?:\r?\n)?"
)

# Environment-variable references such as ``$MECHANISM_TOKEN``.
_TOKEN_ENV_REF_RE = re.compile(
    r"\$\{?[A-Za-z_]*mechanism_token[A-Za-z_]*\}?", re.IGNORECASE
)

_TOKEN_FALLBACK_PROSE_RE = re.compile(
    r"falls back to secrets\.mechanism_token, then to github\.token\.",
    re.IGNORECASE,
)
_PRIVATE_CHECKOUT_RE = re.compile(
    r"(?im)^([ \t]*repository:[ \t]*)Agentic-Harness-Stack/change-harness"
    r"[ \t]*(?=\r?\n|$)"
)
_PRIVATE_WORKFLOW_REF_RE = re.compile(
    r"Agentic-Harness-Stack/change-harness(/[^\s@\"'`]+?)@([^\s\"'`#]+)",
    re.IGNORECASE,
)
_APP_TOKEN_CHAIN_RE = re.compile(
    r"steps\.harness-token\.outputs\.token\s*\|\|\s*"
    r"secrets\.mechanism_token\s*\|\|\s*github\.token",
    re.IGNORECASE,
)
_TOKEN_OR_GITHUB_RE = re.compile(
    r"secrets\.mechanism_token\s*\|\|\s*github\.token", re.IGNORECASE
)
_TOKEN_SECRET_RE = re.compile(r"secrets\.mechanism_token", re.IGNORECASE)
_PRIVATE_SOURCE_RE = re.compile(
    r"Agentic-Harness-Stack/change-harness(?:\.git)?(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)
_UI_PLACEHOLDER_RE = re.compile(re.escape(UI_PLACEHOLDER))

# Residual prose or code mentions that no earlier, more specific rule matched.
_TOKEN_UPPER_RE = re.compile(r"MECHANISM_TOKEN")
_TOKEN_ANY_RE = re.compile(r"mechanism_token", re.IGNORECASE)

# ``scripts/consumer_init.py``: a public distribution never emits a
# private-source secret, whether or not ``--public-action`` was passed.
_CONSUMER_INIT_SECRET_FN_RE = re.compile(
    r"(?ms)^def _mechanism_secret_lines\(args: argparse\.Namespace\) -> list\[str\]:\n"
    r"(?:    [^\r\n]*(?:\r?\n)?|\r?\n)*?(?=^PIN_PLACEHOLDER = )"
)
_CONSUMER_INIT_SECRET_FN_REPLACEMENT = (
    "def _mechanism_secret_lines(args: argparse.Namespace) -> list[str]:\n"
    '    """The public distribution has no private-source token secret."""\n'
    "\n"
    "    return []\n"
    "\n"
)

# ``scripts/check_workflow_boundaries.py``: drop the token from the forwarded
# secret contract and match the remaining names directly.
_BOUNDARY_TOKEN_ENTRY_RE = re.compile(r"(?m)^        'mechanism_token',\n")
_BOUNDARY_EXPECTED_SOURCE_RE = re.compile(
    r"(?m)^        expected_source = 'MECHANISM_TOKEN' if name == 'mechanism_token' else name\n"
    r"        if name not in _REUSABLE_SECRETS or match\.group\(1\) != expected_source:"
)
_BOUNDARY_EXPECTED_SOURCE_REPLACEMENT = (
    "        if name not in _REUSABLE_SECRETS or match.group(1) != name:"
)
# The public distribution forwards no admission secrets, so a caller may invoke
# the enforce workflow without a secrets mapping.
_BOUNDARY_NO_SECRETS_RE = re.compile(
    r"(?ms)^    secrets = job\.get\('secrets'\)\n"
    r"    if not isinstance\(secrets, _Map\) or not secrets:\n"
    r"        findings\.append\(\n"
    r"            Finding\(\n"
    r"                path,\n"
    r"                job\.key_lines\.get\('secrets', job\.line\),\n"
    r"                f'job \{job_name!r\} calls the enforce workflow but forwards "
    r"no secrets mapping',\n"
    r"            \)\n"
    r"        \)\n"
    r"        return findings\n"
)
_BOUNDARY_NO_SECRETS_REPLACEMENT = (
    "    secrets = job.get('secrets')\n"
    "    if secrets is None or (isinstance(secrets, _Map) and not secrets):\n"
    "        return findings\n"
    "    if not isinstance(secrets, _Map):\n"
    "        findings.append(\n"
    "            Finding(\n"
    "                path,\n"
    "                job.key_lines.get('secrets', job.line),\n"
    "                f'job {job_name!r} calls the enforce workflow but secrets "
    "is not a mapping',\n"
    "            )\n"
    "        )\n"
    "        return findings\n"
)

# ``src/change_harness/review/r3.py``: the public distribution is the correct source,
# so checks that reject the private source string are removed rather than
# rewritten to reject the public repository.
_R3_TOKEN_CHECK_RE = re.compile(
    r"(?ms)^    for name, text in _workflow_texts\(root\):\n"
    r'        lowered = text\.lower\(\)\n'
    r'        if "mechanism_token" in lowered:.*?\n'
    r"    else:\n"
    r'        checks\.append\(_check\("distribution", "pass", '
    r'"no MECHANISM_TOKEN reference in workflows"\)\)\n'
)
_R3_SOURCE_CHECK_RE = re.compile(
    r"(?ms)^    for name, text in _workflow_texts\(root\):\n"
    r'        if "agentic-harness-stack/change-harness/\.github" in text\.lower\(\):'
    r".*?\n"
    r"    else:\n"
    r'        checks\.append\(_check\("distribution_source", "pass", '
    r'"no private harness source reference"\)\)\n'
)

# ``src/change_harness/local_ui/assets/app.js``: the matching translation entry.
_APP_JS_TOKEN_MESSAGE_RE = re.compile(
    r'(?m)^[ \t]*"no MECHANISM_TOKEN reference in workflows":[^\r\n]*(?:\r?\n)?'
)


def _validate_distribution(
    distribution_repo: str, distribution_ref: str
) -> tuple[str, str]:
    repo = distribution_repo.strip()
    ref = distribution_ref.strip()
    if not REPO_RE.fullmatch(repo):
        raise ValueError("distribution_repo must be an owner/name repository")
    if repo.casefold() == PRIVATE_SOURCE.casefold():
        raise ValueError("distribution_repo must not be the private source repository")
    if not REF_RE.fullmatch(ref):
        raise ValueError(
            "distribution_ref must be a non-empty ref without whitespace or "
            "YAML/shell metacharacters"
        )
    return repo, ref


def _replace_private_workflow_ref(
    match: re.Match[str], distribution_repo: str, distribution_ref: str
) -> str:
    return f"{distribution_repo}{match.group(1)}@{distribution_ref}"


def _replace_private_source(match: re.Match[str], distribution_repo: str) -> str:
    suffix = ".git" if match.group(0).lower().endswith(".git") else ""
    return distribution_repo + suffix


def _sanitize_known_file(
    relative: str, text: str, *, distribution_repo: str
) -> str:
    if relative == "scripts/consumer_init.py":
        text = _CONSUMER_INIT_SECRET_FN_RE.sub(
            _CONSUMER_INIT_SECRET_FN_REPLACEMENT, text
        )
    elif relative == "scripts/check_workflow_boundaries.py":
        text = text.replace(
            "r'^Agentic-Harness-Stack/change-harness/'",
            "r'^" + re.escape(distribution_repo) + "/'",
        )
        text = _BOUNDARY_TOKEN_ENTRY_RE.sub("", text)
        text = _BOUNDARY_EXPECTED_SOURCE_RE.sub(
            _BOUNDARY_EXPECTED_SOURCE_REPLACEMENT, text
        )
        text = _BOUNDARY_NO_SECRETS_RE.sub(
            _BOUNDARY_NO_SECRETS_REPLACEMENT, text
        )
    elif relative == "src/change_harness/review/r3.py":
        text = _R3_TOKEN_CHECK_RE.sub("", text)
        text = _R3_SOURCE_CHECK_RE.sub("", text)
    elif relative == "src/change_harness/local_ui/assets/app.js":
        text = _APP_JS_TOKEN_MESSAGE_RE.sub("", text)
    elif relative in (
        "src/change_harness/pin.py",
        "src/change_harness/root/pin.py",
    ):
        text = text.replace(
            'r"(?P<repo>Agentic-Harness-Stack/change-harness)/"',
            'r"(?P<repo>' + re.escape(distribution_repo) + ')/"',
        )
    return text


def _drop_empty_mapping_keys(text: str, keys: tuple[str, ...]) -> str:
    """Drop ``key:`` lines whose mapping body is empty after sanitizing.

    Removing the only secret entry leaves ``secrets:`` with a null value, which
    is not a useful workflow mapping.  A key is dropped only when the next
    non-blank, non-comment line is indented no deeper than the key itself.
    """

    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        key = stripped[:-1] if stripped.endswith(":") else None
        if key in keys:
            indent = len(line) - len(line.lstrip(" \t"))
            lookahead = index + 1
            while lookahead < len(lines):
                candidate = lines[lookahead]
                if candidate.strip() and not candidate.lstrip().startswith("#"):
                    break
                lookahead += 1
            if lookahead >= len(lines):
                continue
            next_indent = len(lines[lookahead]) - len(
                lines[lookahead].lstrip(" \t")
            )
            if next_indent <= indent:
                continue
        kept.append(line)
    return "".join(kept)


def _indent_width(line: str) -> int:
    """Visual indentation width, expanding tabs so tab-heavy lines nest safely."""

    expanded = line.expandtabs(8)
    return len(expanded) - len(expanded.lstrip(" "))


def _indent_chars(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _is_indented_deeper(line: str, header: str) -> bool:
    """Whether ``line`` belongs to a block opened by ``header``.

    Both the raw leading-whitespace length and the tab-expanded width must
    increase.  Requiring both means a tab-indented sibling or job key cannot
    look deeper than a space-indented header merely because a tab expands to
    eight columns.
    """

    return _indent_chars(line) > _indent_chars(header) and _indent_width(
        line
    ) > _indent_width(header)


def _is_warn_step_header(line: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("- name:"):
        return False
    value = stripped[len("- name:"):].strip()
    return value.strip("'\"") == WARN_STEP_NAME


def _remove_warn_steps(text: str) -> str:
    """Remove the named YAML steps without crossing a job boundary.

    A step owns only the lines indented deeper than its ``- name:`` header.
    The first non-blank line at or above the header indentation (a sibling
    step, a job key, a document marker, or EOF) ends the block, so the step
    being last in a job can never consume the next job.
    """

    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not _is_warn_step_header(line):
            kept.append(line)
            index += 1
            continue
        header = line
        index += 1
        while index < len(lines):
            candidate = lines[index]
            if candidate.strip() == "":
                index += 1
                continue
            if not _is_indented_deeper(candidate, header):
                break
            index += 1
    return "".join(kept)


def _sanitize_text(
    relative: str,
    text: str,
    *,
    distribution_repo: str,
    distribution_ref: str,
) -> str:
    text = _sanitize_known_file(
        relative, text, distribution_repo=distribution_repo
    )

    text = _remove_warn_steps(text)
    text = _SECRET_DECLARATION_RE.sub("", text)
    text = _drop_empty_mapping_keys(text, ("env", "secrets"))
    text = _TOKEN_FALLBACK_PROSE_RE.sub("falls back to github.token.", text)

    text = _PRIVATE_CHECKOUT_RE.sub(
        r"\1${{ job.workflow_repository }}", text
    )
    text = _PRIVATE_WORKFLOW_REF_RE.sub(
        lambda match: _replace_private_workflow_ref(
            match, distribution_repo, distribution_ref
        ),
        text,
    )

    text = _APP_TOKEN_CHAIN_RE.sub(
        "steps.harness-token.outputs.token || github.token", text
    )
    text = _TOKEN_OR_GITHUB_RE.sub("github.token", text)
    text = _TOKEN_SECRET_RE.sub("github.token", text)
    text = _TOKEN_ENV_REF_RE.sub("${GITHUB_TOKEN}", text)
    text = _TOKEN_ASSIGNMENT_RE.sub("", text)

    text = _PRIVATE_SOURCE_RE.sub(
        lambda match: _replace_private_source(match, distribution_repo), text
    )
    text = _UI_PLACEHOLDER_RE.sub(UI_PLACEHOLDER_REPLACEMENT, text)

    text = _TOKEN_UPPER_RE.sub("private-source token", text)
    text = _TOKEN_ANY_RE.sub("private_source_token", text)
    return text


def _staged_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(dirnames)
        for name in sorted(filenames):
            path = Path(directory) / name
            if path.is_symlink():
                continue
            if path.is_file():
                files.append(path)
    return files


def _sanitize_staged_tree(
    output: Path,
    *,
    distribution_repo: str,
    distribution_ref: str,
) -> None:
    manifest_name = build_action_bundle.MANIFEST_NAME
    for path in _staged_files(output):
        relative = path.relative_to(output).as_posix()
        if relative == manifest_name:
            continue
        data = path.read_bytes()
        try:
            bom_text = build_action_bundle.decode_bom_text(data)
        except UnicodeDecodeError as exc:
            raise _unsafe_file_error(
                relative,
                "has a recognized byte-order mark but is not valid text; "
                "refusing to sanitize it",
            ) from exc

        if bom_text is not None:
            text, bom, encoding = bom_text
            if encoding == "utf-8" and b"\x00" in data[len(bom):]:
                raise _unsafe_file_error(
                    relative,
                    "has a UTF-8 byte-order mark but a NUL-bearing body; "
                    "refusing an ambiguous encoding mismatch",
                )
            sanitized = _sanitize_text(
                relative,
                text,
                distribution_repo=distribution_repo,
                distribution_ref=distribution_ref,
            )
            if sanitized != text:
                path.write_bytes(bom + sanitized.encode(encoding))
            continue

        if b"\x00" in data:
            raise _unsafe_file_error(
                relative,
                "contains NUL bytes and no recognized byte-order mark; "
                "refusing to sanitize an ambiguous binary file",
            )
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _unsafe_file_error(
                relative,
                "is not UTF-8 text; refusing to sanitize it",
            ) from exc
        sanitized = _sanitize_text(
            relative,
            text,
            distribution_repo=distribution_repo,
            distribution_ref=distribution_ref,
        )
        if sanitized != text:
            path.write_bytes(sanitized.encode("utf-8"))


def _recompute_manifest(
    output: Path, manifest: Mapping[str, Any]
) -> dict[str, Any]:
    manifest_name = build_action_bundle.MANIFEST_NAME
    files: list[dict[str, Any]] = []
    for path in _staged_files(output):
        relative = path.relative_to(output).as_posix()
        if relative == manifest_name:
            continue
        data = path.read_bytes()
        files.append(
            {
                "path": relative,
                "sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
        )
    files.sort(key=lambda item: item["path"])

    payload: dict[str, Any] = {
        "schema": build_action_bundle.MANIFEST_SCHEMA,
        "source_commit": manifest.get("source_commit"),
        "source_dirty": manifest.get("source_dirty"),
        "audited_reuse_refs": list(manifest.get("audited_reuse_refs") or []),
        "file_count": len(files),
        "files": files,
    }
    document = {
        "schema": payload["schema"],
        "source_commit": payload["source_commit"],
        "source_dirty": payload["source_dirty"],
        "audited_reuse_refs": payload["audited_reuse_refs"],
        "generated_at": manifest.get("generated_at"),
        "file_count": payload["file_count"],
        "files": payload["files"],
        "manifest_digest": build_action_bundle.manifest_digest(payload),
    }
    (output / manifest_name).write_text(
        json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return document


def _validate_package_ref(package_ref: str) -> str:
    package = package_ref.strip()
    if not PACKAGE_REF_RE.fullmatch(package):
        raise ValueError(
            "package_ref must be ghcr.io/<owner>/<name>@sha256:<64 lowercase hex>"
        )
    return package


def _is_harness_checkout_block(block: list[str]) -> bool:
    text = "".join(block)
    return bool(
        re.search(r"(?m)^\s*(?:-\s+)?uses:\s*actions/checkout@", text)
        and re.search(r"(?m)^\s+path:\s*\.change-harness\s*$", text)
    )


def _is_distribution_only_step(block: list[str]) -> bool:
    if not block:
        return False
    match = re.match(r"^\s*-\s+name:\s*(.+?)\s*$", block[0])
    return bool(match and match.group(1) in DISTRIBUTION_ONLY_STEP_NAMES)


def _package_bundle_step(indent: str, package_ref: str) -> list[str]:
    return [
        f"{indent}- name: {HARNESS_BUNDLE_STEP_NAME}\n",
        f"{indent}  shell: bash\n",
        f"{indent}  env:\n",
        f"{indent}    CHANGE_HARNESS_PACKAGE: {package_ref}\n",
        f"{indent}  run: |\n",
        f"{indent}    set -euo pipefail\n",
        f"{indent}    mkdir -p .change-harness\n",
        f"{indent}    docker pull \"$CHANGE_HARNESS_PACKAGE\"\n",
        f"{indent}    container_id=\"$(docker create \"$CHANGE_HARNESS_PACKAGE\" /bin/true)\"\n",
        f"{indent}    trap 'docker rm -f \"$container_id\" >/dev/null 2>&1 || true' EXIT\n",
        f"{indent}    docker cp \"$container_id:/change-harness/.\" .change-harness/\n",
        f"{indent}    test -f .change-harness/distribution-manifest.json\n",
    ]


def _rewrite_harness_checkout_steps(
    text: str, package_ref: str
) -> tuple[str, int]:
    lines = text.splitlines(keepends=True)
    rewritten: list[str] = []
    index = 0
    replacements = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.lstrip(" \t")
        if not stripped.startswith("- "):
            rewritten.append(line)
            index += 1
            continue
        header_indent = len(line) - len(stripped)
        end = index + 1
        while end < len(lines):
            candidate = lines[end]
            if candidate.strip() == "" or candidate.lstrip().startswith("#"):
                end += 1
                continue
            candidate_indent = len(candidate) - len(candidate.lstrip(" \t"))
            if candidate_indent <= header_indent:
                break
            end += 1
        block = lines[index:end]
        if _is_harness_checkout_block(block):
            rewritten.extend(_package_bundle_step(line[:header_indent], package_ref))
            replacements += 1
        elif not _is_distribution_only_step(block):
            rewritten.extend(block)
        index = end
    return "".join(rewritten), replacements


def _workflow_bytes_with_package(
    data: bytes, package_ref: str
) -> tuple[bytes, int]:
    bom_text = build_action_bundle.decode_bom_text(data)
    if bom_text is not None:
        text, bom, encoding = bom_text
        rewritten, replacements = _rewrite_harness_checkout_steps(text, package_ref)
        return bom + rewritten.encode(encoding), replacements
    text = data.decode("utf-8")
    rewritten, replacements = _rewrite_harness_checkout_steps(text, package_ref)
    return rewritten.encode("utf-8"), replacements


def prepare_public_workflow_carrier(
    source: Path | str,
    output: Path | str,
    *,
    distribution_repo: str,
    distribution_ref: str,
    package_ref: str,
    generated_at: str | None = None,
    allow_dirty: bool = False,
) -> dict[str, Any]:
    """Stage the thin GitHub Actions carrier for a packaged public bundle.

    The carrier contains only ``.github/workflows`` from the sanitized public
    release. Every harness checkout is replaced by a step that pulls the
    digest-pinned GitHub Packages image and copies ``/change-harness`` to
    ``.change-harness``; the build output itself stays in the package.
    """

    repo, ref = _validate_distribution(distribution_repo, distribution_ref)
    package = _validate_package_ref(package_ref)
    source_path = Path(source)
    output_path = Path(output)
    build_action_bundle._check_output_path(source_path, output_path, False)
    if output_path.exists():
        raise ValueError("carrier output already exists")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(
        tempfile.mkdtemp(prefix=f".{output_path.name}.carrier-", dir=output_path.parent)
    )
    bundle_path = staging / "bundle"
    carrier_path = staging / "carrier"
    try:
        report = prepare_public_release(
            source_path,
            bundle_path,
            distribution_repo=repo,
            distribution_ref=ref,
            generated_at=generated_at,
            allow_dirty=allow_dirty,
        )
        workflows_dir = bundle_path / ".github" / "workflows"
        workflow_files = sorted(
            path
            for path in workflows_dir.glob("*")
            if path.is_file() and path.suffix in (".yml", ".yaml")
        )
        if not workflow_files:
            message = "sanitized bundle has no workflow files"
            raise PublicReleaseError(message, _refusal_report(message, None))
        rewritten_names: list[str] = []
        total_replacements = 0
        for path in workflow_files:
            data = path.read_bytes()
            rewritten, replacements = _workflow_bytes_with_package(data, package)
            if b".change-harness" in data and b"actions/checkout@" in data:
                if not replacements:
                    message = (
                        f"{path.name} has a .change-harness checkout that was not rewritten"
                    )
                    raise PublicReleaseError(message, _refusal_report(message, None))
            total_replacements += replacements
            destination = carrier_path / ".github" / "workflows" / path.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(rewritten)
            rewritten_names.append(path.name)
        if total_replacements == 0:
            message = "no harness checkout steps found in workflows"
            raise PublicReleaseError(message, _refusal_report(message, None))
        if carrier_path.exists():
            carrier_path.rename(output_path)
        report = dict(report)
        report["carrier"] = True
        report["package_ref"] = package
        report["workflow_files"] = rewritten_names
        report["checkout_replacements"] = total_replacements
        return report
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _discard(output: Path) -> str | None:
    return public_action._discard_staged(output)


def _refusal_report(reason: str, cleanup_error: str | None) -> dict[str, Any]:
    report = public_action._build_report(
        allow_private_token=False,
        checked_files=[],
        violations=[],
        allowed=[],
    )
    report["public"] = False
    report["rejected"] = True
    report["output_removed"] = cleanup_error is None
    report["cleanup_error"] = cleanup_error
    report["non_public_reasons"] = [reason]
    if cleanup_error is not None:
        report["non_public_reasons"].append(f"cleanup failed: {cleanup_error}")
    return report


def prepare_public_release(
    source: Path | str,
    output: Path | str,
    *,
    distribution_repo: str,
    distribution_ref: str,
    generated_at: str | None = None,
    allow_dirty: bool = False,
) -> dict[str, Any]:
    """Stage, sanitize, re-manifest and gate a public Action bundle.

    The output directory must be outside the source checkout; staging enforces
    that and also refuses symlinks, credential-like values and private keys.
    Every staged text file is rewritten deterministically, the manifest is
    recomputed over the rewritten bytes, and the public gate must return
    ``public: True``.  A dirty checkout, or one whose git status cannot be
    read, is refused unless ``allow_dirty=True``.  On any remaining violation
    the staged directory is removed and
    :class:`tools.public_action.PublicBundleError` is raised.
    """

    repo, ref = _validate_distribution(distribution_repo, distribution_ref)
    source_path = Path(source)
    output_path = Path(output)

    manifest = build_action_bundle.stage_bundle(
        source_path, output_path, generated_at=generated_at
    )

    if manifest.get("source_dirty") and not allow_dirty:
        cleanup_error = _discard(output_path)
        reason = (
            "source checkout is dirty or its git status is unknown; pass "
            "allow_dirty=True to prepare it"
        )
        report = _refusal_report(reason, cleanup_error)
        report["manifest_digest"] = manifest.get("manifest_digest")
        report["source_commit"] = manifest.get("source_commit")
        report["file_count"] = manifest.get("file_count", 0)
        report["source_dirty"] = True
        raise public_action.PublicBundleError(reason, report)

    try:
        _sanitize_staged_tree(
            output_path,
            distribution_repo=repo,
            distribution_ref=ref,
        )
        document = _recompute_manifest(output_path, manifest)
    except BaseException as exc:
        cleanup_error = _discard(output_path)
        if cleanup_error is None or not isinstance(exc, Exception):
            raise
        reason = f"sanitize failed: {exc}; cleanup failed: {cleanup_error}"
        report = _refusal_report(f"sanitize failed: {exc}", cleanup_error)
        report["source_dirty"] = manifest.get("source_dirty")
        raise public_action.PublicBundleError(reason, report) from exc

    try:
        report = public_action.scan_public_bundle(output_path)
    except BaseException as exc:
        cleanup_error = _discard(output_path)
        if cleanup_error is None or not isinstance(exc, Exception):
            raise
        reason = f"scan failed: {exc}; cleanup failed: {cleanup_error}"
        report = _refusal_report(f"scan failed: {exc}", cleanup_error)
        report["source_dirty"] = manifest.get("source_dirty")
        raise public_action.PublicBundleError(reason, report) from exc

    report["manifest_digest"] = document["manifest_digest"]
    report["source_commit"] = document["source_commit"]
    report["file_count"] = document["file_count"]
    report["source_dirty"] = document["source_dirty"]

    if not report["public"]:
        cleanup_error = _discard(output_path)
        report["rejected"] = True
        report["output_removed"] = cleanup_error is None
        report["cleanup_error"] = cleanup_error
        if cleanup_error is not None:
            report["non_public_reasons"].append(
                f"cleanup failed: {cleanup_error}"
            )
        raise public_action.PublicBundleError(
            public_action._refusal_message(report), report
        )

    return report
