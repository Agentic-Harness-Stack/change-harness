"""Every phase declared `externally_satisfied` must actually be run somewhere.

Why this exists
---------------
``profiles/change-harness.json`` declares ``"externally_satisfied": ["docs"]``.
The trust policy pins that file (``gate_scripts_digest``) and every CI workflow
(``gate_workflows_digest``), so nobody can change either one without a root/pin
update. That proves the *files* did not move. It proves nothing about the
sentence they spell together, and today the sentence is three unrelated strings:

1. the profile says ``docs.command == "make validate"``;
2. ``Makefile:validate`` runs ``python3 -m unittest tests.test_schemas -v``;
3. a step in ``ci.yml`` runs ``unittest discover -s tests``.

Nothing asserts (3) collects ``tests.test_schemas``. Anyone may narrow the
discover (``-p 'test_verify*.py'``), regenerate ``root/gates.lock`` because the
workflow digest changed, and the ``docs`` delegation becomes an IOU that no job
redeems. ADR 0024:117 says exactly this and calls the claim unproven.

These tests close that gap without pretending to more than they measure:

* they parse the profile with the shipped loader, so "one phase, named ``docs``"
  comes from the same code the gate uses;
* they resolve ``make <target>`` through ``Makefile`` to the real command;
* they parse every ``run:`` step of ``ci.yml`` and parse the ``unittest
  discover`` invocation in it;
* they run ``unittest.defaultTestLoader.discover`` over the workflow's own
  ``-s`` / ``-p`` / ``-t`` and ask whether the phase's module is in what came
  back.

Every step over ``tests`` must supply the phase, not merely one of them: the
file runs three discovers (the required job, 3.11, the self-hosted job), and
"some other step still finds the file" is what let a narrowed discover pass the
first draft of this test.

They do **not** claim the step is a required branch-protection check: that
lives in the GitHub ruleset, not in the tree. They claim the step exists, runs
discover, and that discover demonstrably yields the phase's tests.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import re
import shlex
import unittest
from pathlib import Path

from change_harness import verification as V

REPO_ROOT = repo_root()
SHIPPED_PROFILE = REPO_ROOT / "profiles" / "change-harness.json"
MAKEFILE = REPO_ROOT / "Makefile"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"


def _load_profile() -> V.VerificationProfile:
    return V.load_profile(SHIPPED_PROFILE)


def _makefile_recipes() -> dict[str, list[str]]:
    """``target -> command lines``, in file order, without the leading tab.

    Only the flat subset of GNU make this repository writes: a target line
    ``name: deps`` followed by tab-indented recipe lines. No rule parsing for
    variables beyond ``$(NAME)``, no includes -- neither appears in this file,
    and a test that guessed would be a worse oracle than a loud failure.
    """
    recipes: dict[str, list[str]] = {}
    current: str | None = None
    for line in MAKEFILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("\t"):
            if current is not None:
                recipes[current].append(line[1:])
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            current = None
            continue
        if stripped.endswith(":") or re.match(r"^[A-Za-z0-9_.$(){}-]+:(?:\s|$)", stripped):
            name_part = stripped.split(":", 1)[0].strip()
            if "=" in name_part or name_part.startswith("."):
                current = None
                continue
            current = name_part
            recipes.setdefault(current, [])
        else:
            current = None
    return recipes


def _resolve_make_target(command: str) -> list[str]:
    """Expand ``make <target>`` to the recipe's command lines.

    Raises ``AssertionError`` for a command this helper cannot resolve: an
    unparsed command must fail loudly, not silently pass.
    """
    words = shlex.split(command.strip())
    assert words and words[0] in {"make", "gmake"}, (
        f"externally satisfied phase command {command!r} is not a `make` "
        "invocation; this test only knows how to resolve make targets"
    )
    target = words[1]
    recipes = _makefile_recipes()
    assert target in recipes, f"{MAKEFILE.name} has no target {target!r}"
    return recipes[target]


_UNITTEST_RE = re.compile(
    r"(?:^|[\s;&|])(?:\S*/)?python[0-9.]*\s+-m\s+unittest\s+(?P<rest>.*)$"
)
_UNITTEST_TARGET_RE = re.compile(r"(?:^|[\s;&|])unittest\s+(?P<rest>.*)$")
# A command wrapped in a shell: `bash -c "python3 -m unittest ..."`. The inner
# command is what runs, so it is what has to be parsed. Without this the step
# returned None and dropped out of the comparison entirely (Bishop P2, r103).
_SHELL_WRAP_RE = re.compile(
    r"(?:^|[\s;&|])(?:bash|sh|zsh|dash)\s+-[a-z]*c\s+(?P<inner>.+)$"
)


def _unittest_args(text: str) -> list[str] | None:
    """The unittest argv tail, or None when ``text`` is not a unittest run.

    A token that merely *ends* in ``python3`` must not match: an earlier
    ``python`` + ``\\S*`` alternative matched ``-p 'test_verify*.py'``'s
    ``.py'`` half and dropped the step's real pattern, which turned the red
    proof green.
    """
    wrapped = _SHELL_WRAP_RE.search(text)
    if wrapped is not None:
        # Strip the shell quoting, then parse what it would actually run.
        try:
            inner = shlex.split(wrapped.group("inner"))
        except ValueError:  # pragma: no cover - defensive
            inner = []
        if len(inner) >= 1:
            nested = _unittest_args(" ".join(inner))
            if nested is not None:
                return nested
    match = _UNITTEST_RE.search(text) or _UNITTEST_TARGET_RE.search(text)
    if match is None:
        return None
    try:
        return shlex.split(match.group("rest"))
    except ValueError:  # pragma: no cover - defensive
        return None


def _parse_unittest_args(argv: list[str]) -> dict:
    """Split a unittest argv into {discover: bool, start, pattern, top, ids}."""
    parsed: dict = {"discover": False, "start": ".", "pattern": "test*.py", "top": None, "ids": []}
    if not argv:
        return parsed
    if argv[0] == "discover":
        parsed["discover"] = True
        index = 1
    elif argv[0] in {"run", "load"}:
        index = 1
    else:
        parsed["ids"] = [item for item in argv if not item.startswith("-")]
        return parsed
    while index < len(argv):
        item = argv[index]
        if parsed["discover"] and item in {"-s", "--start-directory"}:
            parsed["start"] = argv[index + 1]
            index += 2
        elif parsed["discover"] and item.startswith("--start-directory="):
            parsed["start"] = item.split("=", 1)[1]
            index += 1
        elif parsed["discover"] and item in {"-p", "--pattern"}:
            parsed["pattern"] = argv[index + 1]
            index += 2
        elif parsed["discover"] and item.startswith("--pattern="):
            parsed["pattern"] = item.split("=", 1)[1]
            index += 1
        elif parsed["discover"] and item in {"-t", "--top-level-directory"}:
            parsed["top"] = argv[index + 1]
            index += 2
        elif parsed["discover"] and item.startswith("--top-level-directory="):
            parsed["top"] = item.split("=", 1)[1]
            index += 1
        elif not item.startswith("-"):
            parsed["ids"].append(item)
            index += 1
        else:
            index += 1
    return parsed


def _workflow_run_steps(workflow: Path) -> list[str]:
    """Every scalar body of a ``run:`` key, block or inline.

    Hand-written block-YAML reader: this repository's workflows write ``run:``
    either inline (``run: python3 ...``), as a plain block, or as a literal
    block (``run: |``). It reads exactly those, which is all any step can be
    executed from. A step whose body it cannot find is simply absent from the
    list, and an absent step fails the assertion below.
    """
    lines = workflow.read_text(encoding="utf-8").splitlines()
    bodies: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        match = re.match(r"^(?P<indent>\s*)run:\s*(?P<rest>.*)$", line)
        if match is None:
            index += 1
            continue
        indent = len(match.group("indent"))
        rest = match.group("rest").strip()
        index += 1
        if rest and rest not in {"|", ">", "|-", ">-", "|+", ">+"}:
            bodies.append(rest)
            continue
        block: list[str] = []
        while index < len(lines):
            candidate = lines[index]
            if candidate.strip() and (len(candidate) - len(candidate.lstrip())) <= indent:
                break
            block.append(candidate)
            index += 1
        bodies.append("\n".join(block).strip("\n"))
    return bodies


def _discover_argv_for(workflow: Path) -> list[dict]:
    """Every parsed ``unittest discover`` invocation in the workflow's steps."""
    found: list[dict] = []
    for body in _workflow_run_steps(workflow):
        argv = _unittest_args(body)
        if argv is None:
            continue
        parsed = _parse_unittest_args(argv)
        if parsed["discover"]:
            found.append(parsed)
    return found


def _module_of_command(command: str) -> str:
    """The ``tests.test_x`` a phase command runs, e.g. from a resolved recipe."""
    for line in _resolve_make_target(command):
        argv = _unittest_args(line)
        if argv is None:
            continue
        parsed = _parse_unittest_args(argv)
        if parsed["ids"]:
            return parsed["ids"][0]
    raise AssertionError(
        f"phase command {command!r} resolves to {_resolve_make_target(command)!r}, "
        "which runs no unittest module id"
    )


def _module_file(module: str) -> Path:
    relative = Path(*module.split("."))
    candidate = REPO_ROOT / (str(relative) + ".py")
    assert candidate.is_file(), f"{module} does not resolve to {candidate}"
    return candidate


def _module_matches(test_type: type, module: str, wanted: Path) -> bool:
    """Whether a collected test class belongs to ``module``.

    Identity is the class's module name (``test_schemas`` under a top-level
    ``tests`` directory) or its file. ``tests.test_schemas`` and
    ``test_schemas`` are the same file; discovery names it by import root, and
    the phase command names it by repo root. Comparing strings would reject a
    true supply, so the file is the tie-breaker.
    """
    source = getattr(test_type, "__module__", "") or ""
    unprefixed = module[6:] if module.startswith("tests.") else module
    if source in {module, unprefixed, module.rsplit(".", 1)[-1]}:
        return True
    # A discover narrowed to ``tests/contract`` imports the file as
    # ``schemas.test_schemas``; the profile names it by its repo-root path. A
    # suffix match keeps the check tied to the file instead of the start dir.
    if source and (module.endswith("." + source) or source.endswith("." + module)):
        return True
    target = Path(getattr(test_type, "__file__", "") or "")
    if not target.name:
        return False
    try:
        return target.resolve() == wanted.resolve()
    except OSError:  # pragma: no cover - defensive
        return False


def _collects(discover_args: dict, module: str) -> tuple[bool, int]:
    """Run the real discover and report whether ``module``'s tests came back.

    The loader is the stdlib ``unittest.defaultTestLoader`` itself. Its
    ``_top_level_dir`` is cached when it is not None (set on the first
    ``discover`` and reused afterwards), so the narrowed invocation would
    return whatever the full one had already found. It is therefore reset to
    ``None`` before every call, which is what a fresh process would see.
    """
    loader = unittest.defaultTestLoader
    loader._top_level_dir = None  # type: ignore[attr-defined]
    start = REPO_ROOT / discover_args["start"]
    top = REPO_ROOT / (discover_args["top"] or discover_args["start"])
    suite = loader.discover(
        str(start), pattern=discover_args["pattern"], top_level_dir=str(top)
    )
    wanted = _module_file(module)
    hits = 0
    total = 0

    def walk(item) -> None:
        nonlocal hits, total
        for test in item:
            if isinstance(test, unittest.TestSuite):
                walk(test)
                continue
            total += 1
            if _module_matches(type(test), module, wanted):
                hits += 1

    walk(suite)
    return hits > 0, total


class MakefileIsReadable(unittest.TestCase):
    """The two parsers above are the oracle; prove they see the real file."""

    def test_validate_recipe_runs_test_schemas(self) -> None:
        self.assertEqual(
            _module_of_command("make validate"),
            "tests.contract.schemas.test_schemas",
            "Makefile target `validate` must still run the schema tests; the "
            "`docs` phase command is `make validate` and this test reads it",
        )

    def test_every_declared_phase_command_resolves(self) -> None:
        profile = _load_profile()
        for phase in profile.externally_satisfied:
            _module_of_command(profile.phases[phase].command)

    def test_ci_workflow_has_a_discover_step(self) -> None:
        invocations = _discover_argv_for(CI_WORKFLOW)
        self.assertTrue(
            invocations,
            "ci.yml must contain at least one `unittest discover` run step: it "
            "is the only job that supplies an `externally_satisfied` phase",
        )


class ParserSeesEveryStep(unittest.TestCase):
    """A parser that silently skips a step turns this whole check green.

    ``_unittest_args`` returns ``None`` for text it does not recognise. For a
    step that is not meant to be a unittest run that is correct; for a step
    that *is* one, it means the narrowing step vanished from the comparison and
    the remaining steps can still pass. The shapes below all reach the same
    loader, so a check that only looks at what it recognised can be walked
    around by rewriting one line.
    """

    SHAPES = [
        "python3 -m unittest discover -s tests",
        "PYTHONPATH=src python3 -m unittest discover -s tests -v",
        "set -euo pipefail\npython3 -m unimtest discover -s tests".replace("unimtest", "unittest"),
        'bash -c "python3 -m unittest discover -s tests"',
    ]

    def test_indirected_or_wrapped_discover_is_not_silently_dropped(self) -> None:
        unrecognised = [
            shape for shape in self.SHAPES if _unittest_args(shape) is None
        ]
        self.assertEqual(
            unrecognised,
            [],
            'a step that runs `unittest discover` but is not recognised is '
            'dropped from the comparison: narrowing it would leave the '
            'externally_satisfied check green. Shapes not recognised: '
            f"{unrecognised}. Extend _unittest_args, or fail here.",
        )


class DeclaredPhaseIsCollectedByCi(unittest.TestCase):
    """The claim the profile makes, checked against the tree it makes it in."""

    def test_every_externally_satisfied_phase_is_collected_by_ci(self) -> None:
        profile = _load_profile()
        declarations = json.loads(SHIPPED_PROFILE.read_text(encoding="utf-8"))
        declared = declarations.get("externally_satisfied", [])
        self.assertTrue(
            declared,
            "this repository declares at least one phase external; if that "
            "changed, this test should be deleted with the declaration, not "
            "left passing vacuously",
        )
        invocations = _discover_argv_for(CI_WORKFLOW)
        self.assertTrue(invocations, "ci.yml has no `unittest discover` step")

        for phase in profile.externally_satisfied:
            command = profile.phases[phase].command
            module = _module_of_command(command)
            for args in invocations:
                collected, total = _collects(args, module)
                # Every discover step, not any one of them. `ci.yml` runs
                # `discover -s tests` three times (the required `test` job, the
                # 3.11 job, the self-hosted job); "some step somewhere still
                # picks the file up" is not the claim. The claim is that each
                # step over `tests` supplies the phase, so narrowing any one of
                # them is a change that must fail here.
                self.assertTrue(
                    collected,
                    f"phase {phase!r} is declared externally_satisfied as "
                    f"{command!r} (= {module}), but a `unittest discover` step "
                    f"in ci.yml does not collect it "
                    f"(start={args['start']!r} pattern={args['pattern']!r} "
                    f"top={args['top']!r} -> {total} tests, none from {module}). "
                    "That delegation is an IOU with no redeemer: narrow the "
                    "discover, or stop declaring the phase external."
                )

    def test_narrowed_discover_would_fail(self) -> None:
        """The check above must be falsifiable, using a pattern that exists.

        A control: run the same machinery against a discovery that only picks
        up the verify suite. If ``tests.test_schemas`` came back from *that*,
        ``_collects`` would be answering "the tree contains the file" rather
        than "this invocation collects it", and the assertion above would be
        vacuous.
        """
        profile = _load_profile()
        module = _module_of_command(profile.phases["docs"].command)
        if not (REPO_ROOT / "tests" / "unit" / "admission" / "test_verify.py").is_file():
            self.skipTest("tests/unit/admission/test_verify.py absent; no control pattern to use")
        collected, _ = _collects(
            {"start": "tests", "pattern": "test_verify*.py", "top": None}, module
        )
        self.assertFalse(
            collected,
            "a discover narrowed to `test_verify*.py` still reported "
            f"{module}; the collection check cannot distinguish invocations",
        )


if __name__ == "__main__":
    unittest.main()
