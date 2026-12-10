"""Cross-language parity for the permit TTL ceiling (report F6).

``gate/github/merge_pr.mjs`` carries this comment:

    // The trust policy check fails CI if either side drifts from this value.

That claim was never tested: ``check_trust_policy.py`` compares the JSON policy
to its own Python constant and never reads the JS side, so an edit to the
merger's ``MAX_PERMIT_TTL_SECONDS`` alone would silently desynchronise the
issuer and the merger. This module makes the comment true: it extracts the JS
constant and asserts it agrees with both Python enforcers and the checked-in
trust policy.

The test is deliberately a *text* extraction rather than executing Node: it
must run under the hardened Python suite on every platform, with no toolchain
dependency.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path
from types import ModuleType

REPO = repo_root()
MJS = REPO / "gate" / "github" / "merge_pr.mjs"
TRUST_POLICY = REPO / "root" / "trust-policy.json"
TRUST_POLICY_SCRIPT = REPO / "scripts" / "check_trust_policy.py"
LIGHTWEIGHT_SCRIPT = REPO / "scripts" / "check_lightweight_trust.py"

_MJS_TTL = re.compile(
    r"^\s*export\s+const\s+MAX_PERMIT_TTL_SECONDS\s*=\s*(\d+)\s*;", re.MULTILINE
)


def _load_script(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def _mjs_ttl(text: str) -> int:
    found = _MJS_TTL.search(text)
    if found is None:
        raise AssertionError("merge_pr.mjs has no exported MAX_PERMIT_TTL_SECONDS")
    return int(found.group(1))


class CrossLanguageTtlParityTests(unittest.TestCase):
    def test_merger_ttl_matches_trust_policy_script(self) -> None:
        js_ttl = _mjs_ttl(MJS.read_text(encoding="utf-8"))
        module = _load_script(TRUST_POLICY_SCRIPT, "ttl_parity_trust_policy")
        self.assertEqual(js_ttl, module.MAX_PERMIT_TTL_SECONDS)

    def test_merger_ttl_matches_lightweight_script(self) -> None:
        js_ttl = _mjs_ttl(MJS.read_text(encoding="utf-8"))
        module = _load_script(LIGHTWEIGHT_SCRIPT, "ttl_parity_lightweight")
        self.assertEqual(js_ttl, module.MAX_PERMIT_TTL_SECONDS)

    def test_merger_ttl_matches_checked_in_policy(self) -> None:
        js_ttl = _mjs_ttl(MJS.read_text(encoding="utf-8"))
        policy = json.loads(TRUST_POLICY.read_text(encoding="utf-8"))
        self.assertEqual(
            js_ttl, policy["constraints"]["max_permit_ttl_seconds"]
        )

    def test_extraction_detects_a_drifted_merger_constant(self) -> None:
        # Guard the guard: a changed value must be extracted as changed. Build
        # the drifted text from the *current* value/format rather than a
        # hardcoded "600", so syncing all three sites or reformatting the
        # declaration does not produce a misleading false failure.
        original = MJS.read_text(encoding="utf-8")
        matched = _MJS_TTL.search(original)
        if matched is None:
            raise AssertionError("merge_pr.mjs has no exported MAX_PERMIT_TTL_SECONDS")
        current = int(matched.group(1))
        drift_value = current + 1
        # Replace only the number inside the matched declaration, preserving
        # whatever spacing/export form the file actually uses.
        declaration = matched.group(0)
        drifted_declaration = declaration.replace(str(current), str(drift_value), 1)
        drifted = original[: matched.start()] + drifted_declaration + original[matched.end() :]
        self.assertEqual(_mjs_ttl(drifted), drift_value)
        self.assertNotEqual(_mjs_ttl(drifted), current)


if __name__ == "__main__":
    unittest.main()
