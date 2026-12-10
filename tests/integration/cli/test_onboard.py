"""Behavioural tests for ``ch onboard`` (steps 2-4 of the new-adopter path).

Every test runs the real CLI in a subprocess against a throwaway tree, because
the command's contract is what a fresh adopter sees: the stage list it prints,
the files it writes, and the fact that a second run writes nothing. Asserting on
a helper's return value would pass even if the parser never reached it.

The suite covers both directions of the idempotency probe: a run must report
``satisfied`` when the work is done (the tests here) and must report and write when
it is not (which a deleted probe would regress into a re-copy that these tests
catch, since the second run would then report ``applied``).
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from change_harness import onboard as onboard_module
from change_harness.onboard import Stage

REPO = repo_root()
CASES = TESTS_ROOT / "integration" / "adoption" / "test_onboard_cases.py"

SCAFFOLDED = {
    "root/apps.yaml",
    "root/authority.yaml",
    "root/gates.lock",
    "root/seat-registry.example.json",
    "root/standing-grants.example.json",
    "root/trustees.yaml",
    "profiles/change-harness.json",
    # Not a ``root/*.example.*`` copy: ``init_consumer_root`` skips it (the
    # harness's own policy is signed, not copyable), and ``ch onboard`` writes
    # it so step 6 of the runbook has a file to fill.
    "root/trust-policy.json",
}


def _absolutise_pythonpath(env: dict[str, str]) -> dict[str, str]:
    """Resolve relative PYTHONPATH entries against the repository root.

    Relative entries (the repo's standard ``PYTHONPATH=src`` invocation) only
    keep their meaning while the interpreter's working directory is the
    repository root. The child below deliberately runs inside a throwaway
    adopter tree, so any relative entry would silently resolve to
    ``<tree>/src`` and the subprocess would die with ``ModuleNotFoundError``
    before the CLI under test ever started. Absolute entries are returned
    unchanged, mirroring ``_absolutise_path_entry`` in ``scripts/ci_evidence.py``.
    """

    raw = env.get("PYTHONPATH")
    if not raw:
        return env
    entries = []
    for entry in raw.split(os.pathsep):
        if not entry:
            continue
        path = Path(entry)
        entries.append(str(path if path.is_absolute() else REPO / path))
    env["PYTHONPATH"] = os.pathsep.join(entries)
    return env


def cli(root: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "change_harness.cli", *argv],
        cwd=root,
        capture_output=True,
        text=True,
        env=_absolutise_pythonpath(dict(os.environ)),
    )


def files(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.parts
    }


class OnboardCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/acme/doc-harness.git"],
            cwd=self.root,
            check=True,
        )
        # ADR 0032: ``ch onboard`` reads the layout from the tree's own
        # ``layout:`` key and refuses to guess. Bootstrap writes this for every
        # new tree, so the fixture carries it; the no-key behaviour is pinned in
        # ``LayoutKeyTests`` and by the tests that deliberately remove it.
        # Default full, because most cases below assert the ``root/gates.lock``
        # file set; the lightweight cases rewrite the key themselves.
        self.write_layout("full")

    def write_layout(self, layout: str) -> None:
        (self.root / "change-harness.yaml").write_text(
            "layout: " + layout + "\n", encoding="utf-8"
        )

    def onboard(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return cli(self.root, ["onboard", *argv])

    def document(self, process: subprocess.CompletedProcess[str]) -> dict:
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        return json.loads(process.stdout)

    def document_with(self, expect: int, process: subprocess.CompletedProcess[str]) -> dict:
        """Parse the JSON even when the run is expected to report a failure.

        A run that fails a stage exits 1 and the document must still be
        readable. Pinning the code here keeps a silent change from turning
        into a passing test.
        """
        self.assertEqual(expect, process.returncode, process.stdout + process.stderr)
        return json.loads(process.stdout)

    def stage(self, document: dict, name: str) -> dict:
        for stage in document["stages"]:
            if stage["name"] == name:
                return stage
        raise AssertionError(f"no stage {name!r} in {document['stages']}")

    # -- the layout is read off the tree, not assumed ----------------------
    def test_tree_without_a_layout_key_blocks_and_says_how_to_set_one(self) -> None:
        """ADR 0032: a tree that already carries a root/ and no key is an error.

        A tree with *nothing* on disk is a different case -- see
        ``FreshTreeTests``, where ADR 0032's default applies because there is
        no existing root for the run to contradict.
        """
        (self.root / "change-harness.yaml").unlink()
        (self.root / "root").mkdir()
        (self.root / "root" / "trustees.yaml").write_text("trustees: []\n", encoding="utf-8")
        process = self.onboard("--json", "--apply")
        document = self.document_with(1, process)
        self.assertFalse(document["ok"])
        self.assertEqual(document["written"], [])
        layout = self.stage(document, "layout")
        self.assertEqual(layout["action"], "blocked")
        self.assertIn("ch bootstrap --layout", layout["detail"])
        # Nothing was scaffolded on a tree whose layout nobody stated.
        self.assertEqual(
            sorted(p.name for p in (self.root / "root").iterdir()), ["trustees.yaml"]
        )

    def test_onboard_never_writes_the_document_of_the_other_layout(self) -> None:
        """P1 r140: ``ch bootstrap`` defaults to shadow and tells the newcomer to
        scaffold ``--mode lightweight``, whose root carries no
        ``root/trust-policy.json``. ``ch onboard --apply`` then wrote one anyway
        (plus ``gates.lock``), so the tree held two policy documents and the
        one the signer reads was still absent.

        A lightweight tree keeps exactly the four lightweight templates plus
        the signed lightweight policy; nothing of the full layout appears.
        """
        lightweight = self.root / "root" / "lightweight-policy.json"
        lightweight.parent.mkdir(parents=True)
        lightweight.write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1"}),
            encoding="utf-8",
        )
        # ADR 0032: the tree states its layout; onboard reads that key.
        self.write_layout("lightweight")
        process = self.onboard("--json", "--apply")
        # Still the unfilled scaffold: readiness stays deferred, as for any
        # first --apply, and that is not what this test is about.
        document = self.document_with(0, process) if process.returncode == 0 else None
        if document is None:
            self.fail(process.stdout)
        written = set(document["written"])
        self.assertIn("root/lightweight-policy.json", files(self.root))
        self.assertNotIn("root/trust-policy.json", written)
        self.assertNotIn("root/gates.lock", written)
        self.assertFalse((self.root / "root" / "trust-policy.json").exists())
        self.assertFalse((self.root / "root" / "gates.lock").exists())
        # The scaffold must not write the other layout's documents; the file
        # the adopter already had stays theirs, untouched.
        scaffold_files = set(self.stage(document, "root-scaffold")["files"])
        self.assertIn("root/trustees.yaml", scaffold_files)
        self.assertNotIn("root/gates.lock", scaffold_files)
        self.assertNotIn("root/trust-policy.json", scaffold_files)

    def test_onboard_fills_the_full_layout_on_a_tree_that_has_one(self) -> None:
        """The other direction: a full tree still gets its policy template."""
        document = self.document(self.onboard("--json", "--apply"))
        self.assertIn("root/trust-policy.json", document["written"])
        self.assertFalse((self.root / "root" / "lightweight-policy.json").exists())

    # -- plan is the default and writes nothing ---------------------------
    def test_plan_is_default_and_writes_nothing(self) -> None:
        before = files(self.root)
        # A fresh tree's first command is the plan, and it must not fail: the
        # profile only appears on --apply, so readiness is deferred, not blocked.
        document = self.document_with(0, self.onboard("--json"))
        self.assertEqual(document["mode"], "plan")
        self.assertTrue(document["ok"], document["errors"])
        self.assertEqual(document["errors"], [])
        self.assertEqual(files(self.root), before)
        scaffold = self.stage(document, "root-scaffold")
        self.assertEqual(scaffold["action"], "planned")
        self.assertEqual(set(scaffold["files"]), SCAFFOLDED - {"profiles/change-harness.json"})
        profile = self.stage(document, "profile")
        self.assertEqual(profile["action"], "planned")
        self.assertEqual(profile["files"], ["profiles/change-harness.json"])
        # The profile is not missing: it is a file --apply will write, so the
        # readiness check is deferred rather than failed.
        readiness = self.stage(document, "readiness")
        self.assertEqual(readiness["action"], "deferred")
        self.assertIn("would be written by --apply", readiness["detail"])
        # Only writing stages are announced as the plan's write set.
        self.assertEqual(
            set(document["would_write"]),
            SCAFFOLDED,
            "plan must announce exactly the files --apply would create",
        )
        # The list form must not repeat a path: ``set`` above hides duplicates,
        # so a double-counted entry (the policy template is already in the
        # layout's plan) would still pass the set assertion while the printed
        # ``would_write`` list shows the same file twice.
        self.assertEqual(
            len(scaffold["files"]),
            len(set(scaffold["files"])),
            f"root-scaffold must not list a file twice: {scaffold['files']}",
        )

    def test_lightweight_plan_lists_the_policy_template_once(self) -> None:
        # The lightweight layout's policy document is already one of
        # ``LIGHTWEIGHT_TEMPLATES``, so the scaffold stage must not append it a
        # second time. A ``set`` comparison hides that; the printed list does
        # not, and a newcomer reads ``would_write`` literally.
        self.write_layout("lightweight")
        document = self.document_with(0, self.onboard("--json"))
        self.assertEqual(document["mode"], "plan")
        scaffold = self.stage(document, "root-scaffold")
        self.assertEqual(scaffold["action"], "planned")
        self.assertEqual(
            scaffold["files"].count("root/lightweight-policy.json"),
            1,
            f"policy template listed more than once: {scaffold['files']}",
        )
        self.assertEqual(
            document["would_write"].count("root/lightweight-policy.json"),
            1,
            f"would_write repeats the policy document: {document['would_write']}",
        )

    def test_plan_files_shape_per_layout_is_what_the_plan_depends_on(self) -> None:
        # The scaffold stage decides whether to append the policy document by
        # asking whether ``plan_files`` already lists it. That is a contract on
        # ``init_consumer_root.plan_files``: lightweight's template set carries
        # the policy, full's does not. Pin the shape so a change to the template
        # dicts cannot silently make the append decision wrong.
        from change_harness import onboard

        lightweight = {
            target.name
            for _source, target in onboard._plan_files(self.root, "lightweight")
        }
        full = {target.name for _source, target in onboard._plan_files(self.root, "full")}
        self.assertIn("lightweight-policy.json", lightweight)
        self.assertNotIn("trust-policy.json", lightweight)
        self.assertIn("gates.lock", full)
        self.assertNotIn("lightweight-policy.json", full)

    # -- apply writes the scaffold, then a second run is a no-op ----------
    def test_apply_writes_then_reports_every_stage_satisfied(self) -> None:
        applied = self.document(self.onboard("--apply", "--json"))
        self.assertEqual(applied["mode"], "apply")
        self.assertTrue(applied["ok"], applied["errors"])
        self.assertEqual(set(applied["written"]), SCAFFOLDED)
        # The tree also carries the ``change-harness.yaml`` that records its
        # layout: (ADR 0032); here it is the fixture's, and ch onboard reads it
        # rather than writing it.
        self.assertEqual(files(self.root), SCAFFOLDED | {"change-harness.yaml"})
        self.assertEqual(self.stage(applied, "root-scaffold")["action"], "applied")
        self.assertEqual(self.stage(applied, "profile")["action"], "applied")
        # The readiness stage runs the doctor's local layer. A tree this run
        # just scaffolded still holds the placeholders --apply planted, so the
        # FAIL is reported as deferred, not blocked: the placeholders stage
        # already names them and the run must not go red on its own output.
        readiness = self.stage(applied, "readiness")
        self.assertEqual(readiness["action"], "deferred")
        self.assertIn("still the unfilled scaffold", readiness["detail"])
        self.assertIn("gates.lock", readiness["detail"])
        # The policy the runbook tells the adopter to sign is written by the
        # apply, so step 6 never starts from a file that does not exist.
        self.assertTrue((self.root / "root" / "trust-policy.json").is_file())
        policy = self.stage(applied, "policy-bundle")
        self.assertEqual(policy["action"], "planned")
        self.assertIn("ch root sign", policy["detail"])

        snapshot = {name: (self.root / name).read_bytes() for name in SCAFFOLDED}
        again = self.document(self.onboard("--apply", "--json"))
        self.assertTrue(again["ok"], again["errors"])
        self.assertEqual(again["written"], [], "a second apply must not write")
        self.assertEqual(self.stage(again, "root-scaffold")["action"], "satisfied")
        self.assertEqual(self.stage(again, "profile")["action"], "placeholders")
        # Byte-identical: the retry must not re-render the profile or the root.
        self.assertEqual(
            snapshot, {name: (self.root / name).read_bytes() for name in SCAFFOLDED}
        )

        # And plan mode after apply says it would write nothing as well.
        plan = self.document(self.onboard("--json"))
        self.assertEqual(plan["would_write"], [])
        self.assertEqual(self.stage(plan, "root-scaffold")["action"], "satisfied")
        self.assertEqual(self.stage(plan, "profile")["action"], "placeholders")

    def fill_one_field(self, relative: str, token: str = "REPLACE_WITH_YOUR_TRUSTEE_ID") -> None:
        """Replace exactly one placeholder in one live root file (``FILLED``)."""
        path = self.root / relative
        text = path.read_text(encoding="utf-8")
        self.assertIn(token, text, f"{relative} should ship {token}")
        path.write_text(text.replace(token, "FILLED", 1), encoding="utf-8")
        # The token must really be gone: ``placeholder_open`` dedupes per file,
        # so a token still open somewhere else in the same file keeps the
        # audit's open list unchanged and would let a broken fix pass.
        self.assertNotIn(token, path.read_text(encoding="utf-8"))

    def test_one_field_filled_blocks_like_d5_says(self) -> None:
        """ADR 0023 D5: the moment any root file is filled, open tokens are FAIL.

        A tree whose ``trustees.yaml`` has one of its three placeholders filled
        is no longer "the scaffold as shipped". The audit must say ``blocked``
        (not ``planned``) and ``ch onboard`` must exit 1, even though most
        tokens are still open.
        """
        self.document(self.onboard("--apply", "--json"))
        self.fill_one_field("root/trustees.yaml")
        process = self.onboard("--json")
        document = self.document_with(1, process)
        audit = self.stage(document, "placeholders")
        self.assertEqual(audit["action"], "blocked", audit["detail"])
        self.assertIn("no longer the unfilled scaffold", audit["detail"])
        self.assertIn("root/trustees.yaml", audit["detail"])
        # The filled file's remaining tokens are still named; only the one that
        # was replaced is gone.
        self.assertIn("root/trustees.yaml:REPLACE_WITH_YOUR_KEY_ID", document["open"])
        self.assertNotIn("root/trustees.yaml:REPLACE_WITH_YOUR_TRUSTEE_ID", document["open"])
        self.assertEqual(self.stage(document, "readiness")["action"], "blocked")
        # And the same tree through --apply: a re-run cannot cure it either.
        applied = self.document_with(1, self.onboard("--apply", "--json"))
        self.assertEqual(applied["written"], [])
        self.assertEqual(self.stage(applied, "placeholders")["action"], "blocked")

    def test_apply_twice_on_a_fresh_tree_is_green_and_writes_nothing(self) -> None:
        """The first command a new adopter runs must not go red, twice over."""
        first = self.document(self.onboard("--apply", "--json"))
        self.assertEqual(set(first["written"]), SCAFFOLDED)
        self.assertEqual(self.stage(first, "placeholders")["action"], "planned")
        readiness = self.stage(first, "readiness")
        self.assertEqual(readiness["action"], "deferred", readiness["detail"])
        # The readiness detail repeats the doctor's FAIL even when deferred:
        # the adopter reads the same tokens `ch doctor` would print.
        self.assertIn("still the unfilled scaffold", readiness["detail"])
        self.assertIn("gates.lock", readiness["detail"])

        second = self.document(self.onboard("--apply", "--json"))
        self.assertEqual(second["written"], [])
        self.assertEqual(self.stage(second, "root-scaffold")["action"], "satisfied")
        self.assertEqual(self.stage(second, "placeholders")["action"], "planned")
        self.assertEqual(self.stage(second, "readiness")["action"], "deferred")

    # -- the policy template is written once and never overwritten --------
    def test_apply_writes_policy_template_and_leaves_it_alone_afterwards(
        self,
    ) -> None:
        self.document(self.onboard("--apply", "--json"))
        target = self.root / "root" / "trust-policy.json"
        self.assertIn("root/trust-policy.json", files(self.root))
        self.assertIn("REPLACE_WITH_", target.read_text(encoding="utf-8"))

        # An adopter who has filled it in must not lose the work to a re-run.
        # A done tree: a second --apply writes nothing and the filled policy
        # survives. (Mutation-tested loophole, recorded so it is not
        # re-introduced: an earlier version of this test only re-ran *plan*
        # mode -- which returns before any copy -- and stayed green even when
        # the overwrite guard was deleted.)
        target.write_text('{"filled": true}\n', encoding="utf-8")
        again = self.document(self.onboard("--apply", "--json"))
        self.assertEqual(again["written"], [], "a re-apply on a done tree writes nothing")
        self.assertEqual(target.read_text(encoding="utf-8"), '{"filled": true}\n')

    def test_missing_policy_template_is_restored_not_reported_satisfied(
        self,
    ) -> None:
        """A tree missing only ``root/trust-policy.json`` is not "done".

        ``POLICY_TEMPLATE`` is not one of ``plan_files`` targets, so comparing
        the two lengths alone calls such a tree finished and leaves the adopter
        with no policy to fill in or sign, while still printing ``satisfied``.
        """
        self.document(self.onboard("--apply", "--json"))
        target = self.root / "root" / "trust-policy.json"
        self.assertTrue(target.is_file())
        target.unlink()

        again = self.document(self.onboard("--apply", "--json"))
        self.assertTrue(again["ok"], again["errors"])
        self.assertNotEqual(
            self.stage(again, "root-scaffold")["action"],
            "satisfied",
            "a tree with no policy template is not a finished scaffold",
        )
        self.assertIn("root/trust-policy.json", files(self.root))
        self.assertIn("REPLACE_WITH_", target.read_text(encoding="utf-8"))

    # -- a filled tree passes readiness for real --------------------------
    def test_filled_tree_passes_local_readiness(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        subprocess.run([sys.executable, str(CASES), "fill", str(self.root)], check=True)
        document = self.document(self.onboard("--json"))
        readiness = self.stage(document, "readiness")
        self.assertEqual(readiness["action"], "satisfied", readiness["detail"])
        self.assertIn("local readiness PASS", readiness["detail"])

    # -- a tree the user broke is still FAIL, not deferred ----------------
    def test_unfilled_root_in_a_reused_tree_blocks_readiness(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        subprocess.run([sys.executable, str(CASES), "fill", str(self.root)], check=True)
        # Someone hand-edited gates.lock and left one digest as a placeholder
        # again. Every other root file is filled, so this is no longer "the
        # scaffold as shipped": it is a half-filled tree and must be a FAIL.
        lock = self.root / "root" / "gates.lock"
        lock.write_text(
            lock.read_text(encoding="utf-8")
            + "pins:\n  gate_scripts_digest: sha256:REPLACE_WITH_COMPUTED_DIGEST\n",
            encoding="utf-8",
        )
        process = self.onboard("--json")
        document = self.document_with(1, process)
        readiness = self.stage(document, "readiness")
        self.assertEqual(readiness["action"], "blocked", readiness["detail"])
        self.assertIn("gates.lock", readiness["detail"])

    # -- a tree carrying both layouts is blocked on readiness -------------- 
    def test_two_layouts_in_one_tree_blocks_readiness(self) -> None:
        """A tree that holds both policy documents cannot be signed for.

        ``ch root sign`` takes exactly one document, and nothing downstream can
        tell which of ``root/trust-policy.json`` and ``root/lightweight-policy.json``
        the deployment means. Readiness must therefore be ``blocked`` and name
        the file(s) the other scaffold wrote, so the fix (delete them) is
        obvious. This is the guard's only test: delete the block it covers and
        this assertion goes red on the second document the tree still carries.
        """
        # Start from a real, fully applied full-layout tree, then leave the
        # lightweight layout's authority document behind as the other scaffold
        # would: two roots in one tree.
        self.document(self.onboard("--apply", "--json"))
        subprocess.run([sys.executable, str(CASES), "fill", str(self.root)], check=True)
        lightweight = self.root / "root" / "lightweight-policy.json"
        lightweight.write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1"}),
            encoding="utf-8",
        )
        process = self.onboard("--json")
        document = self.document_with(1, process)
        readiness = self.stage(document, "readiness")
        self.assertEqual(readiness["action"], "blocked", readiness["detail"])
        # ADR 0032: the key says full; the stray lightweight document is the
        # other layout's authority, named as the file to delete.
        self.assertIn("root/lightweight-policy.json", readiness["detail"])
        self.assertIn("both layouts' authority documents", readiness["detail"])

    def test_lightweight_tree_with_leftover_gates_lock_is_not_the_adopters_work(
        self,
    ) -> None:
        """A lightweight tree that still carries ``root/gates.lock``.

        ``gates.lock`` is the full layout's gate pins; a lightweight tree does
        not ship it, so a leftover is the other scaffold's file. Counting its
        tokens as the adopter's own placeholders would turn a one-file mistake
        into "fill all these" and, worse, make the audit disagree with
        readiness (which names ``gates.lock`` as the file to delete). The audit
        must not list it, and readiness must be blocked on the two layouts.
        """
        lightweight = self.root / "root" / "lightweight-policy.json"
        lightweight.parent.mkdir(parents=True)
        lightweight.write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1"}),
            encoding="utf-8",
        )
        # ADR 0032: the tree states its layout; onboard reads that key.
        self.write_layout("lightweight")
        # Both scaffolds' shared files, then the full layout's gates.lock left
        # behind -- exactly what an earlier ``ch onboard`` did to a shadow tree.
        (self.root / "root" / "gates.lock").write_text(
            "mode: solo\npins:\n  gate_scripts_digest: sha256:REPLACE_WITH_COMPUTED_DIGEST\n",
            encoding="utf-8",
        )
        process = self.onboard("--json")
        document = self.document_with(1, process)
        audit = self.stage(document, "placeholders")
        # Foreign, so the audit never counts it as the adopter's work.
        self.assertNotIn("root/gates.lock:REPLACE_WITH_COMPUTED_DIGEST", document["open"])
        self.assertNotIn("root/gates.lock", audit["files"])
        readiness = self.stage(document, "readiness")
        self.assertEqual(readiness["action"], "blocked", readiness["detail"])
        # The leftover ``gates.lock`` is named as the file to delete; the
        # tree's own ``lightweight-policy.json`` is not a leftover.
        self.assertIn("root/gates.lock", readiness["detail"])
        self.assertNotIn("root/lightweight-policy.json", readiness["detail"])

    # -- next[] must not send an adopter into a loop -----------------------
    def test_next_actions_never_ask_for_an_apply_that_cannot_help(self) -> None:
        """A re-run is only advice when the re-run would change something.

        An unfilled scaffold defers readiness for two different reasons. Only
        one of them (the profile does not exist yet) is cured by ``--apply``;
        the other is the adopter's own work. Advice that says *re-run* after
        the profile is already written makes ``ch onboard --apply`` loop: each
        run reports the same deferred readiness and the same next line while
        writing nothing, and the adopter has no way to tell the command is
        waiting on them, not on itself.
        """
        applied = self.document(self.onboard("--apply", "--json"))
        self.assertEqual(self.stage(applied, "readiness")["action"], "deferred")
        # The apply run wrote the profile, so a re-run --apply has nothing new
        # to do: it must not be offered as the cure for a deferred readiness.
        self.assertFalse(
            any(
                "--apply" in action
                and "re-run" in action
                and "no --apply" not in action
                for action in applied["next"]
            ),
            applied["next"],
        )
        self.assertTrue(
            any("placeholders" in action for action in applied["next"]),
            applied["next"],
        )
        # Blocking item B1 (r136 review): the same work must not be named
        # twice. The scaffold is still unfilled, so the deferred readiness
        # must not add a second "fill the open placeholders" line.
        self.assertEqual(
            sum("fill the open placeholders" in action for action in applied["next"]),
            1,
            applied["next"],
        )

        # Same tree, plan mode: the profile exists (it reports ``placeholders``),
        # so the missing-profile advice is equally wrong here.
        plan = self.document(self.onboard("--json"))
        self.assertEqual(self.stage(plan, "profile")["action"], "placeholders")
        self.assertFalse(
            any(
                "--apply" in action
                and "re-run" in action
                and "no --apply" not in action
                for action in plan["next"]
            ),
            plan["next"],
        )

    def test_deferred_without_open_placeholders_still_names_the_way_out(self) -> None:
        """A deferred readiness whose cause is not the scaffold keeps its advice.

        Guard for the ``elif not placeholders.open`` arm: folding the whole
        deferred branch away would leave the adopter with a readiness that is
        neither satisfied nor blocked and no line saying what to do.
        """
        applied = self.document(self.onboard("--apply", "--json"))
        placeholders = self.stage(applied, "placeholders")
        readiness = self.stage(applied, "readiness")
        self.assertEqual(readiness["action"], "deferred")
        self.assertTrue(placeholders["open"], placeholders)
        actions = onboard_module._next_actions(
            [
                Stage("profile", "placeholders", ""),
                Stage("placeholders", "satisfied", "no placeholders remain"),
                Stage("readiness", "deferred", "waiting on something else"),
            ],
            apply=True,
        )
        self.assertEqual(
            actions,
            [
                "fill the open placeholders in root/*, then re-run ch doctor until "
                "it passes (no --apply run can clear them for you)"
            ],
        )

    def test_next_actions_still_ask_for_apply_when_the_profile_is_missing(self) -> None:
        # The one case the advice is right for: a plan run on a tree where
        # --apply would create the profile, so readiness cannot run at all yet.
        document = self.document(self.onboard("--json"))
        self.assertEqual(self.stage(document, "profile")["action"], "planned")
        self.assertTrue(
            any("re-run with --apply" in action for action in document["next"]),
            document["next"],
        )

    # -- a half-scaffolded tree is completed, never overwritten -----------
    def test_partial_scaffold_is_completed_without_clobbering(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        filled = self.root / "root" / "trustees.yaml"
        filled.write_text("schema: filled-by-hand\n", encoding="utf-8")
        # Start from the state that actually reaches the copy path: one live
        # file missing. Two of the scaffold's target names carry the
        # ``.example.`` suffix themselves, so the probe has to look at the
        # targets: a template glob calls this tree finished and leaves
        # ``apps.yaml`` missing while reporting ``satisfied``.
        (self.root / "root" / "apps.yaml").unlink()
        (self.root / "root" / "seat-registry.example.json").unlink()
        (self.root / "root" / "standing-grants.example.json").unlink()

        document = self.document(self.onboard("--apply", "--json"))
        self.assertTrue(document["ok"], document["errors"])
        self.assertEqual(self.stage(document, "root-scaffold")["action"], "applied")
        self.assertEqual(
            document["written"],
            [
                "root/apps.yaml",
                "root/seat-registry.example.json",
                "root/standing-grants.example.json",
            ],
        )
        self.assertTrue((self.root / "root" / "seat-registry.example.json").is_file())
        self.assertTrue((self.root / "root" / "apps.yaml").is_file())
        self.assertEqual(filled.read_text(encoding="utf-8"), "schema: filled-by-hand\n")

    # -- the placeholder audit names what still needs a human -------------
    def test_placeholder_audit_lists_open_tokens_without_writing(self) -> None:
        document = self.document(self.onboard("--apply", "--json"))
        audit = self.stage(document, "placeholders")
        self.assertEqual(audit["action"], "planned")
        self.assertIn("root/trustees.yaml:REPLACE_WITH_YOUR_TRUSTEE_ID", document["open"])
        self.assertIn("root/gates.lock:REPLACE_WITH_ROOT_FINGERPRINT", document["open"])
        # The audit is report-only: it must not appear in the written set.
        self.assertEqual(set(document["written"]), SCAFFOLDED)
        self.assertTrue(
            any("fill the open placeholders" in action for action in document["next"]),
            document["next"],
        )

    # -- a filled tree stops asking --------------------------------------
    def test_filled_placeholders_and_bundle_are_reported_done(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        subprocess.run([sys.executable, str(CASES), "fill", str(self.root)], check=True)
        document = self.document(self.onboard("--json"))
        self.assertEqual(self.stage(document, "placeholders")["action"], "satisfied")
        self.assertEqual(
            self.stage(document, "placeholders")["detail"], "no placeholders remain"
        )
        self.assertIn("sidecar bundle present", self.stage(document, "policy-bundle")["detail"])

    # -- a policy without a bundle says so -------------------------------
    def test_policy_without_sidecar_bundle_is_reported_not_signed(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        subprocess.run(
            [sys.executable, str(CASES), "fill", str(self.root), "--no-bundle"], check=True
        )
        document = self.document(self.onboard("--json"))
        bundle = self.stage(document, "policy-bundle")
        self.assertEqual(bundle["action"], "planned")
        self.assertIn("ch root sign", bundle["detail"])

    # -- this deployment's own tree is refused ---------------------------
    def test_self_hosted_tree_is_refused(self) -> None:
        (self.root / "root").mkdir()
        (self.root / "root" / "self-hosted.json").write_text(
            json.dumps({"schema": "change-harness/self-hosted/v0.1", "kind": "deployment"}),
            encoding="utf-8",
        )
        process = self.onboard("--apply", "--json")
        self.assertEqual(process.returncode, 2, process.stderr)
        document = json.loads(process.stdout)
        self.assertFalse(document["ok"])
        self.assertEqual(document["refused"], "root/self-hosted.json")
        self.assertIn("deployment instance", " ".join(document["errors"]))
        self.assertEqual(document["stages"], [])
        self.assertFalse((self.root / "profiles").exists())

    def test_missing_repo_refuses_to_guess(self) -> None:
        subprocess.run(
            ["git", "remote", "remove", "origin"], cwd=self.root, check=True
        )
        # The cwd (no --repo) has no remote to read a name from: the run warns
        # loudly and uses a placeholder instead of refusing to start, so the
        # scaffold still lands in this tree.
        process = self.onboard("--json")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("repository not inferable", process.stderr)
        document = self.document(process)
        self.assertEqual(document["repo"], f"local/{self.root.name}")
        # Plan is the default: the run resolves and reports, it writes nothing.
        self.assertEqual(document["mode"], "plan")
        self.assertFalse((self.root / "root").exists())

    # -- the doctor FAIL is surfaced, not swallowed ----------------------
    def test_local_readiness_failure_blocks_the_run(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        profile = self.root / "profiles" / "change-harness.json"
        payload = json.loads(profile.read_text(encoding="utf-8"))
        del payload["phases"]["tests"]
        profile.write_text(json.dumps(payload), encoding="utf-8")
        process = self.onboard("--json")
        self.assertEqual(process.returncode, 1)
        document = json.loads(process.stdout)
        readiness = self.stage(document, "readiness")
        self.assertEqual(readiness["action"], "blocked")
        self.assertIn("local readiness FAIL", readiness["detail"])
        self.assertTrue(any("readiness FAIL" in error for error in document["errors"]))


class FreshTreeTests(unittest.TestCase):
    """A tree with no ``root/`` at all is scaffolded, not blocked.

    The newcomer's very first command is ``ch onboard --apply`` on a repository
    that has never adopted change-harness. That tree cannot carry a ``layout:``
    key yet -- there was nothing to write it about -- so refusing to run would
    make the documented first step fail on a tree that is unambiguously fresh.
    ADR 0032 forbids *guessing which of two on-disk roots* is meant, and there
    are none; the default is recorded so no later command has to infer it.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/acme/doc-harness.git"],
            cwd=self.root,
            check=True,
        )

    def test_first_apply_on_a_tree_with_no_root_succeeds_and_records_the_layout(self) -> None:
        process = cli(self.root, ["onboard", "--json", "--apply"])
        document = json.loads(process.stdout)
        # ADR 0023 D5: the unfilled scaffold it just wrote is not a defect.
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        self.assertTrue(document["ok"])
        for name in ("root-scaffold", "placeholders"):
            stage = next(s for s in document["stages"] if s["name"] == name)
            self.assertEqual(stage["action"], "applied" if name == "root-scaffold" else "planned", stage)
        config = self.root / "change-harness.yaml"
        self.assertEqual(config.read_text(encoding="utf-8"), "layout: lightweight\n")
        self.assertIn("change-harness.yaml", document["written"])

    def test_second_run_reads_the_recorded_key_instead_of_guessing(self) -> None:
        cli(self.root, ["onboard", "--json", "--apply"])
        process = cli(self.root, ["onboard", "--json"])
        document = json.loads(process.stdout)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        self.assertNotIn("layout", [s["name"] for s in document["stages"] if s["action"] == "blocked"])

    def test_a_root_file_with_no_key_is_still_blocked(self) -> None:
        """The default is only for a tree with nothing on disk to contradict."""
        cli(self.root, ["onboard", "--json", "--apply"])
        (self.root / "change-harness.yaml").unlink()
        process = cli(self.root, ["onboard", "--json"])
        document = json.loads(process.stdout)
        self.assertEqual(process.returncode, 1, process.stdout + process.stderr)
        self.assertIn("ch bootstrap --layout", document["errors"][0])

    def test_any_file_in_root_makes_the_tree_established(self) -> None:
        """A file this module does not know still means somebody is using root/.

        ``root/root-eid`` is not in ``LIVE_ROOT_NAMES``; that is not a reason to
        decide the tree is fresh and scaffold it. ADR 0032: no guess where a
        tree may already mean something.
        """
        (self.root / "root").mkdir()
        (self.root / "root" / "root-eid").write_text("eid: 1\n", encoding="utf-8")
        process = cli(self.root, ["onboard", "--json", "--apply"])
        document = json.loads(process.stdout)
        self.assertEqual(process.returncode, 1, process.stdout + process.stderr)
        self.assertEqual(document["written"], [])
        self.assertEqual(sorted(p.name for p in (self.root / "root").iterdir()), ["root-eid"])

    def test_an_unreadable_config_blocks_instead_of_crashing(self) -> None:
        """A config the loader rejects is a named blocker with the JSON shape."""
        (self.root / "change-harness.yaml").write_text(
            "schema: change-harness/consumer/v0.1\n\tmode: shadow\n", encoding="utf-8"
        )
        process = cli(self.root, ["onboard", "--json", "--apply"])
        self.assertEqual(process.returncode, 1, process.stdout + process.stderr)
        self.assertNotIn("Traceback", process.stderr)
        document = json.loads(process.stdout)
        self.assertFalse(document["ok"])
        layout = next(s for s in document["stages"] if s["name"] == "layout")
        self.assertEqual(layout["action"], "blocked")
        self.assertIn("cannot be read", layout["detail"])


if __name__ == "__main__":
    unittest.main()
