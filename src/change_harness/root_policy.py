"""Draft a risk policy for a fresh adopter (``ch root policy``).

The other ``ch root`` verbs sign, verify and ship a document that already
exists. This one writes the document a new adopter does not have yet: the risk
policy that :func:`change_harness.policy.load_policy` classifies diffs with. Two
things make a hand-written first policy go wrong, and both are decided here:

* **It is incomplete.** The loader refuses a policy missing any of ``c0``,
  ``r3``, ``r2``, ``r1``, ``r0``, ``default_risk``; a first attempt usually
  forgets a tier or a required type. So every one of those fields is filled
  from the repository as it is on disk, never left for the adopter to guess.
* **It cannot be told apart from a policy that merely loads.** Loading only
  proves the shape. Before anything is written, the draft is validated against
  ``spec/v0.1/policy-profile.schema.json`` and then actually loaded through
  ``load_policy``; either failure aborts the run with the offending field
  named and nothing on disk. A draft that cannot be loaded is not written at
  all, rather than written and explained.

Discovery is intentionally shallow and boring: it lists the first two path
components of the repository's own directories and buckets the ones whose names
are conventional (deploy, infra, migrations ... for R3; src, lib, api ... for
R2; tests, docs ... for R0). Nothing is inferred from file contents, git
history, or a network call, so the same tree always yields the same draft.

``default_risk`` is ``R1``. It is the risk of a new contributor's ordinary,
non-terrible change, and R1 is the strictest tier that still admits a
review-only path; ``C0`` would make every path the drafter did not enumerate
undefined-until-edited, which is the failure this command exists to prevent,
and R2 would block a typo fix in an unlisted file. Raise it with
``--default-risk`` when the repository is more sensitive than that.

Writing is off by default: the draft is printed as JSON and nothing touches the
disk. ``--apply`` writes ``root/policy.json`` (UTF-8, no BOM) and refuses to
overwrite an existing file unless ``--force`` is given.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

POLICY_SCHEMA = "change-harness/policy/v0.1"
POLICY_SCHEMA_FILE = "policy-profile.schema.json"
DEFAULT_OUTPUT = Path("root") / "policy.json"
DEFAULT_DEFAULT_RISK = "R1"

# Conventional directory names, most-specific first. A name is claimed by the
# first tier that lists it, so order is also the tie-break.
TIER_DIRECTORY_NAMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "r3",
        (
            "deploy",
            "deployment",
            "deployments",
            "infra",
            "infrastructure",
            "terraform",
            "k8s",
            "kubernetes",
            "helm",
            "migrations",
            "db",
            "release",
            "platform",
            "ops",
        ),
    ),
    (
        "r2",
        (
            "src",
            "lib",
            "app",
            "apps",
            "pkg",
            "packages",
            "internal",
            "cmd",
            "api",
            "server",
            "client",
            "services",
            "adapters",
            "web",
            "mobile",
            "schema",
            "schemas",
            "config",
            "scripts",
            "tools",
            # Application-code layouts that are exactly as sensitive as
            # ``src/`` and ``app/``. A service repository whose code lives in
            # one of these used to get ``matched=[]`` and fell through to
            # ``default_risk`` (R1, one reviewer) - the shallowest depth for
            # the most sensitive tree in the repo (#483).
            "backend",
            "frontend",
            "core",
            "engine",
            "workers",
            "jobs",
            "handlers",
            "controllers",
            "models",
            "modules",
            "components",
            "domain",
            "tasks",
            "consumers",
            "usecases",
            # This repository's own layouts that were also unnamed. They are
            # adopter content here, not scaffolding: ``profiles/`` and
            # ``integrations/`` hold gate configuration, ``upstream/`` holds
            # mirrored source. Leaving any of them unnamed made the tree the
            # command is run against the one tree it could not classify.
            "profiles",
            "integrations",
            "upstream",
        ),
    ),
    (
        "r1",
        (
            "tests",
            "test",
            "spec",
            "specs",
            "__tests__",
            "examples",
            "example",
            "samples",
            "fixtures",
        ),
    ),
    (
        "r0",
        (
            "docs",
            "doc",
            "documentation",
            "changelog",
            "website",
            # Brand marks and logos: presentation assets, as inert as the docs
            # they illustrate. Unnamed, the directory fell to default_risk.
            "brand",
            "assets",
        ),
    ),
)

# Tail patterns every repository gets, whether or not the directory exists yet:
# a policy is authored once and then outlives the tree it was written against.
TAIL_PATTERNS: dict[str, tuple[str, ...]] = {
    "r3": (),
    "r2": ("**/*.proto", "**/*.graphql", "**/*.sql"),
    "r1": (),
    "r0": ("**/*.md", "**/*.mdx", "**/*.rst", "**/*.txt", "LICENSE*", "CHANGELOG*"),
}

# Scaffolding the loader/harness owns. Hard-coded because these paths are not
# conventional, and dropping any of them would put the adopter's own gate
# configuration back inside the risk tier it is gating.
RESERVED_C0 = (
    # ADR 0033: reviewed establishment records. A record is what admits a
    # deployment's installation, so a change to one has the same blast radius
    # as a change to ``root/`` and must never land below the C0 tier.
    "establishments/**",
    "root/**",
    "policies/**",
    ".github/**",
    "gate/**",
    "scripts/gate/**",
    "secrets/**",
    "**/secrets/**",
    "*.pem",
    "**/*.pem",
    "*.key",
    "**/*.key",
    ".env",
    ".env.*",
    "**/.env",
    "**/.env.*",
    "uv.lock",
    "poetry.lock",
    "Package.resolved",
    "package-lock.json",
    "npm-shrinkwrap.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
    "Cargo.lock",
    "go.sum",
    "Gemfile.lock",
    "composer.lock",
    "mix.lock",
    "pubspec.lock",
    "flake.lock",
    "requirements*.txt",
    "conftest.py",
    "**/conftest.py",
    "Dockerfile",
    "Dockerfile.*",
    "**/Dockerfile",
    "**/Dockerfile.*",
    "docker-compose*.yml",
    "docker-compose*.yaml",
    ".gitattributes",
    ".gitmodules",
    ".pre-commit-config.yaml",
)

R3 = "R3"
R2 = "R2"
R1 = "R1"
R0 = "R0"
C0 = "C0"
RISK_VALUES = (R0, R1, R2, R3, C0)

# Directories that are never adopter content: VCS metadata, venvs, caches.
SKIP_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".tox",
        ".nox",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        "target",
        "site-packages",
    }
)
MAX_DEPTH = 2


class RootPolicyError(RuntimeError):
    """The draft cannot be produced or must not be written."""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class Draft:
    """A policy document plus the one fact a caller needs to act on it."""

    document: dict[str, Any]
    output: Path
    exists: bool

    def describe(self) -> dict[str, Any]:
        return {
            "output": str(self.output),
            "exists": self.exists,
            "policy": self.document,
        }


def _directory_names(root: Path) -> Iterable[tuple[str, int]]:
    """Yield ``(relative_path, depth)`` for adopter directories to depth 2.

    Sorting keeps the draft stable across filesystems that return entries in a
    different order.
    """
    stack: list[tuple[Path, int]] = [(root, 0)]
    found: list[tuple[str, int]] = []
    while stack:
        current, depth = stack.pop()
        if depth >= MAX_DEPTH:
            continue
        try:
            entries = sorted(current.iterdir(), key=lambda item: item.name)
        except OSError:
            continue
        children: list[Path] = []
        for entry in entries:
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            if not is_dir or entry.is_symlink():
                continue
            if entry.name in SKIP_DIRECTORIES or entry.name.startswith("."):
                continue
            relative = entry.relative_to(root).as_posix()
            found.append((relative, depth + 1))
            children.append(entry)
        for child in reversed(children):
            stack.append((child, depth + 1))
    for relative, depth in sorted(found):
        yield relative, depth


def _tier_for_name(name: str) -> str | None:
    lowered = name.lower()
    for tier, names in TIER_DIRECTORY_NAMES:
        if lowered in names:
            return tier
    return None


def _per_tier_paths(root: Path) -> dict[str, list[str]]:
    tiers: dict[str, list[str]] = {"r3": [], "r2": [], "r1": [], "r0": []}
    seen: set[str] = set()
    for relative, _depth in _directory_names(root):
        if relative in seen:
            continue
        seen.add(relative)
        tier = _tier_for_name(relative.rsplit("/", 1)[-1])
        if tier is not None:
            tiers[tier].append(f"{relative}/**")
    for tier, tail in TAIL_PATTERNS.items():
        for pattern in tail:
            if pattern not in tiers[tier]:
                tiers[tier].append(pattern)
    return tiers


def _dedupe(items: Iterable[str]) -> list[str]:
    ordered: list[str] = []
    for item in items:
        if item not in ordered:
            ordered.append(item)
    return ordered


def draft_policy(
    root: Path | str,
    *,
    identity: Path | str | None = None,
    profile: str | None = None,
    default_risk: str = DEFAULT_DEFAULT_RISK,
    output: Path | str | None = None,
) -> Draft:
    """Build the policy document for ``root`` from the tree on disk.

    ``root`` is the directory the draft is written under. ``identity`` is the
    directory whose listing defines the tiers; it defaults to ``root`` and is
    named separately so a nested module resolves to the repository that owns
    it rather than to whichever directory the command started in.

    Pure with respect to the filesystem apart from reading directory names: it
    never writes and never loads git history.
    """
    if default_risk not in RISK_VALUES:
        raise RootPolicyError(
            f"default_risk must be one of {', '.join(RISK_VALUES)}",
            field="default_risk",
        )
    base = Path(root)
    if not base.is_dir():
        raise RootPolicyError(f"not a directory: {base}")
    scope = Path(identity) if identity is not None else base
    if not scope.is_dir():
        raise RootPolicyError(f"not a directory: {scope}")

    tiers = _per_tier_paths(scope)
    name = profile or scope.resolve().name or "adopter"
    document: dict[str, Any] = {
        "schema": POLICY_SCHEMA,
        "profile": name,
        "autonomy": "L5",
        "risk_ceiling": R3,
        "default_risk": default_risk,
        "c0": list(RESERVED_C0),
        "r3": _dedupe(tiers["r3"]),
        "r2": _dedupe(tiers["r2"]),
        "r1": _dedupe(tiers["r1"]),
        "r0": _dedupe(tiers["r0"]),
    }
    target = Path(output) if output is not None else base / DEFAULT_OUTPUT
    if not target.is_absolute():
        target = base / target
    return Draft(document=document, output=target, exists=target.exists())


def _load_schema(schema_path: Path) -> dict[str, Any]:
    try:
        return json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RootPolicyError(f"cannot read policy schema {schema_path}: {exc}") from exc


def find_schema() -> Path:
    """Locate ``spec/v0.1/policy-profile.schema.json`` and prove it is there.

    Two layouts ship the schema and they differ by one level:

    * a checkout keeps it beside ``src`` — ``<repo>/spec/v0.1/...``, which is
      ``parents[2]`` from this module;
    * an install puts it beside *sysconfig's data dir* — ``<prefix>/share/
      change-harness/spec/v0.1/...`` (see ``[tool.setuptools.data-files]``).

    ``parents[2]`` alone silently resolves to ``<prefix>/Lib`` once installed,
    so the installed case is looked up explicitly instead of guessed. When
    neither exists the caller gets the same "cannot read policy schema" error
    it would get from a bad ``--schema``, naming every path that was tried.
    """
    package_root = Path(__file__).resolve().parents[2]
    tried: list[Path] = []
    checkout = package_root / "spec" / "v0.1" / POLICY_SCHEMA_FILE
    tried.append(checkout)
    if checkout.is_file():
        return checkout
    try:
        import sysconfig

        data_prefix = Path(sysconfig.get_path("data"))
    except (ImportError, KeyError):
        data_prefix = None
    if data_prefix is not None:
        installed = data_prefix / "share" / "change-harness" / "spec" / "v0.1" / POLICY_SCHEMA_FILE
        tried.append(installed)
        if installed.is_file():
            return installed
    raise RootPolicyError(
        "policy schema not found; looked in "
        + ", ".join(str(path) for path in tried)
        + "; pass --schema to name it"
    )


def _schema_errors(
    document: Mapping[str, Any], schema: Mapping[str, Any], path: str = "$"
) -> list[str]:
    """Validate ``document`` against the policy schema's supported subset.

    Covers exactly what the policy schema uses: ``type``, ``required``,
    ``properties``, ``additionalProperties: false``, ``const``, ``enum``,
    ``minLength``, ``$ref`` into ``#/$defs``, ``items`` and ``oneOf``. Kept
    local so the command depends on no third-party validator, and so a schema
    keyword this does not understand fails loudly rather than silently passing.
    """
    defs = schema.get("$defs", {})
    errors: list[str] = []

    def resolve(node: Mapping[str, Any]) -> Mapping[str, Any]:
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            target = defs.get(ref.split("/", 2)[-1])
            if isinstance(target, dict):
                return target
        return node

    def check(value: Any, node: Mapping[str, Any], where: str) -> None:
        node = resolve(node)
        unsupported = set(node) - {
            "$ref",
            "type",
            "required",
            "properties",
            "additionalProperties",
            "const",
            "enum",
            "minLength",
            "items",
            "oneOf",
            "title",
            "description",
            "$schema",
            "$id",
            "$defs",
        }
        if unsupported and where != path:
            # Top-level metadata ($comment, $title synonyms, ...) is ignored, but a
            # keyword this validator does not implement inside a subschema would
            # silently weaken the check (e.g. `pattern` dropped = any string
            # accepted). Fail loudly instead: --schema takes any file.
            raise RootPolicyError(
                f"policy schema {where}: unsupported keyword(s) "
                + ", ".join(sorted(unsupported))
            )
        del unsupported  # top-level metadata; sub-schemas only use known keys

        if "oneOf" in node:
            branches = node["oneOf"]
            for branch in branches:
                before = len(errors)
                check(value, branch, where)
                if len(errors) == before:
                    return
                del errors[before:]
            errors.append(f"{where}: does not match any allowed shape")
            return

        expected = node.get("type")
        if expected == "object":
            if not isinstance(value, dict):
                errors.append(f"{where}: must be an object")
                return
            required = node.get("required", [])
            for key in required:
                if key not in value:
                    errors.append(f"{where}.{key}: missing required field")
            properties = node.get("properties", {})
            additional = node.get("additionalProperties", True)
            if additional is False:
                for key in value:
                    if key not in properties:
                        errors.append(f"{where}.{key}: unknown field")
            for key, sub in properties.items():
                if key in value:
                    check(value[key], sub, f"{where}.{key}")
            return
        if expected == "array":
            if not isinstance(value, list):
                errors.append(f"{where}: must be a list")
                return
            items = node.get("items")
            if isinstance(items, dict):
                for index, item in enumerate(value):
                    check(item, items, f"{where}[{index}]")
            return
        if expected == "string":
            if not isinstance(value, str):
                errors.append(f"{where}: must be a string")
                return
            minimum = node.get("minLength")
            if isinstance(minimum, int) and len(value) < minimum:
                errors.append(f"{where}: shorter than {minimum}")
        if "const" in node and value != node["const"]:
            errors.append(f"{where}: must equal {node['const']!r}")
        if "enum" in node and value not in node["enum"]:
            errors.append(f"{where}: must be one of {node['enum']}")

    check(dict(document), schema, path)
    return errors


def validate_draft(
    document: Mapping[str, Any],
    *,
    schema_path: Path | None = None,
    load: bool = True,
) -> None:
    """Refuse a draft that does not match the schema or does not load.

    The two checks answer different questions and both are required: the schema
    says a *consumer* will accept the document, ``load_policy`` says this build
    of the harness can classify with it. A draft that passes one and not the
    other is exactly the "written, then broken on first use" failure.
    """
    import tempfile

    schema = _load_schema(schema_path or find_schema())
    errors = _schema_errors(document, schema)
    if errors:
        field = errors[0].split(":", 1)[0]
        joined = "; ".join(errors[:5])
        raise RootPolicyError(f"policy draft violates the schema: {joined}", field=field)
    if not load:
        return

    from .policy import PolicyError, load_policy

    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "policy.json"
        probe.write_text(
            json.dumps(dict(document), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        try:
            load_policy(probe)
        except (PolicyError, ValueError, OSError) as exc:
            raise RootPolicyError(
                f"policy draft does not load: {exc}", field=_field_from_error(str(exc))
            ) from exc


def _field_from_error(message: str) -> str | None:
    for marker in ("policy field ", "policy missing "):
        if marker in message:
            rest = message.split(marker, 1)[1].split(" ", 1)[0]
            return rest.strip()
    return None


def render(document: Mapping[str, Any]) -> str:
    """Serialise exactly as it is written: UTF-8 text, no BOM, trailing newline."""
    return json.dumps(dict(document), indent=2, sort_keys=True) + "\n"


def write_policy(draft: Draft, *, force: bool = False) -> Path:
    """Write the draft to ``draft.output`` after re-validating it.

    Validation happens here, not in the caller, so there is no path from a
    document to the disk that skips it. ``newline="\\n"`` and ``utf-8`` keep the
    bytes identical on every platform and clear of a BOM.
    """
    validate_draft(draft.document)
    if draft.output.exists() and not force:
        raise RootPolicyError(
            f"{draft.output} already exists; pass --force to replace it",
            field=str(draft.output),
        )
    payload = render(draft.document)
    draft.output.parent.mkdir(parents=True, exist_ok=True)
    with draft.output.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)
    return draft.output
