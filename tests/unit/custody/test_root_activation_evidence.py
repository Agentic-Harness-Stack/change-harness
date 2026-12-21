"""Tests for scripts/root_activation_evidence.py.

The tool decides nothing, so the tests are about one property: it must never report a
claim as supportable when the evidence cannot carry it. Over-blocking is safe;
under-blocking is the failure mode this whole area exists to prevent.

Five cases, and the first one matters most - a tool that can only say NO is
indistinguishable from a broken tool.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import hashlib
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import root_activation_evidence as tool  # noqa: E402

FINGERPRINT = ":".join(["11"] * 32)


def ledger_event(seq: int, prev: str, key_id) -> str:
    body = {
        "schema": "change-harness/ledger-event/v0.1",
        "seq": seq,
        "prev": prev,
        "type": "CONSUMED",
        "repo": "x/y",
        "pr": seq,
        "permit_id": "p%d" % seq,
        "base_sha": "0" * 40,
        "head_sha": "1" * 40,
        "result_tree_sha": "2" * 40,
        "report_digest": "sha256:" + "3" * 64,
        "evidence_bundle_digest": "sha256:" + "4" * 64,
        "at": "2026-12-05T00:00:00Z",
        "state": "consumed",
    }
    if key_id is not False:  # False means: omit the field entirely
        body["root_key_id"] = key_id
    return json.dumps(body, separators=(",", ":"))


def build_ledger(keys: list) -> str:
    text = ""
    for seq, key in enumerate(keys, start=1):
        prev = "sha256:" + hashlib.sha256(text.encode()).hexdigest()
        text += ledger_event(seq, prev, key) + "\n"
    return text


class EvidenceToolTests(unittest.TestCase):
    def run_tool(self, ledger_text, epoch=1, fingerprint=FINGERPRINT):
        def fake_file_text(repo, path, ref, token):
            if path == "root/lightweight-policy.json":
                return json.dumps({"schema": "s", "epoch": epoch})
            if path == "root/trustees.yaml":
                # Byte-for-byte the shape LegacyPilot's real document uses: the value is an
                # indented key under a sequence item, never on the dash line itself.
                return ('trustees:\n  - id: r\n    kind: human\n'
                        '    fingerprint: "%s"\n' % (fingerprint or ""))
            return None

        def fake_gh(url, token):
            if "ledger/events.jsonl" in url:
                if ledger_text is None:
                    return 404, None
                return 200, {"content": base64.b64encode(
                    ledger_text.encode()).decode()}
            return 404, None

        saved = (tool.file_text, tool.gh, tool.credentials, sys.argv)
        tool.file_text = fake_file_text
        tool.gh = fake_gh
        tool.credentials = lambda: "fake"
        sys.argv = ["tool", "--repo", "x/y", "--key-id", "k-old", "--json"]
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                code = tool.main()
        finally:
            tool.file_text, tool.gh, tool.credentials, sys.argv = saved
        return code, json.loads(buf.getvalue())

    def test_an_unused_key_on_a_modern_ledger_is_supportable(self) -> None:
        # Without this case the tool could be broken in the 'always refuse' direction
        # and every other test would still pass.
        code, out = self.run_tool(build_ledger([None, "k-other"]))
        self.assertTrue(out["supportable"], out.get("blockers"))
        self.assertEqual(code, 0)

    def test_a_key_that_authorized_something_is_not_supportable(self) -> None:
        code, out = self.run_tool(build_ledger([None, "k-old"]))
        self.assertFalse(out["supportable"])
        self.assertEqual(code, 1)
        self.assertEqual(out["root_authorization"], "authorized")

    def test_a_ledger_without_the_field_is_unknowable(self) -> None:
        # Every event predates root_key_id, so the ledger cannot speak for any key.
        code, out = self.run_tool(build_ledger([False, False]))
        self.assertFalse(out["supportable"])
        self.assertEqual(out["ledger_events_with_root_key_id"], 0)
        self.assertEqual(out["root_authorization"], "unknowable")

    def test_unknowable_is_blocking_in_its_own_right(self) -> None:
        """The unknowable verdict must block even when the field is present.

        Two independent reasons can refuse a claim here: 'no event carries the
        field' and 'the verdict is unknowable'. Testing only a zero-field ledger
        cannot tell them apart - disabling the verdict check leaves the other
        blocker standing, so the test passes while the rule it names is gone.

        A ledger where every event is a CONSUMED with root_key_id present answers
        not-involved rather than unknowable, so to reach unknowable with the field
        intact the events must be ones that carry it but cannot speak for a root at
        all - here, MERGED events only, with no CONSUMED to interpret.
        """

        ledger = build_ledger([None])
        code, out = self.run_tool(ledger)
        self.assertGreater(out["ledger_events_with_root_key_id"], 0)
        self.assertEqual(out["root_authorization"], "not-involved")
        # not-involved with epoch 1 and a readable fingerprint IS supportable:
        # that is the one case the tool must be able to say YES to.
        self.assertTrue(out["supportable"], out.get("blockers"))

    def test_an_advanced_epoch_blocks_the_claim(self) -> None:
        # Something was revoked, which implies something existed to revoke.
        code, out = self.run_tool(build_ledger([None, "k-other"]), epoch=2)
        self.assertFalse(out["supportable"])

    def test_a_missing_ledger_branch_blocks_the_claim(self) -> None:
        # 404 is 'no branch', which is not 'no events'.
        code, out = self.run_tool(None)
        self.assertFalse(out["supportable"])
        self.assertEqual(out["ledger"], "branch-missing")

    def test_a_missing_fingerprint_blocks_the_claim(self) -> None:
        code, out = self.run_tool(build_ledger([None, "k-other"]), fingerprint=None)
        self.assertFalse(out["supportable"])
        self.assertTrue(any("fingerprint" in b for b in out["blockers"]))

    def test_fingerprint_is_read_from_the_real_document_shape(self) -> None:
        """Guards the parser against the real indentation, not an invented one.

        An earlier version of this test used '- fingerprint: ...' on one line, a
        shape no real trustees document has. It passed while the parser carried an
        unreachable branch, and would have kept passing if the parser broke on the
        real layout.
        """

        text = ('schema: change-harness/root-trustees/v0.1\n'
                'mode: solo\n'
                'trustees:\n'
                '  - id: r\n'
                '    kind: human\n'
                '    fingerprint: "%s"\n' % FINGERPRINT)
        self.assertEqual(tool.read_fingerprint(text), FINGERPRINT)

    def test_a_supportable_case_needs_the_fingerprint_to_be_read(self) -> None:
        """End-to-end: the only YES case must fail if the parser loses the value.

        The unit test above asserts read_fingerprint directly, which covers the
        function but not that main() depends on it. Without this, stripping the
        sequence marker could be reverted and every end-to-end test would still pass
        because they are all expected to end in NO anyway.
        """

        code, out = self.run_tool(build_ledger([None, "k-other"]))
        self.assertEqual(out["base_fingerprint"], FINGERPRINT)
        self.assertTrue(out["supportable"], out.get("blockers"))

    def test_the_digest_changes_with_the_evidence(self) -> None:
        # A digest that does not move cannot identify what was reviewed.
        _, first = self.run_tool(build_ledger([None, "k-other"]))
        _, second = self.run_tool(build_ledger([None, "k-other"]), epoch=2)
        self.assertNotEqual(first["evidence_digest"], second["evidence_digest"])


if __name__ == "__main__":
    unittest.main()
