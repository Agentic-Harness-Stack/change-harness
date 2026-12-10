from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import stat
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "tools" / "upstream_watch.py"
TODAY = date(2026, 12, 7)

PINS = """version: 1
upstreams:
  - id: example-tool
    repo: example/tool
    kind: binary
    channel: canary
    status: active
    version: "1.0.0"
    ref: "v1.0.0"
    last_verified: "2026-01-01"
    expires: "2026-01-31"
    notes: >
      block scalar continuation must not leak into fields
      like kind: nonsense
  - id: example-api
    repo: example/api
    kind: api
    channel: production
    status: active
    version: "2022-11-28"
    ref: "X-Api-Version: 2022-11-28"
    last_verified: "2026-12-01"
    expires: "2027-01-01"
"""


def load_module():
    spec = importlib.util.spec_from_file_location("upstream_watch_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(spec.name, None)
    return module


class ParseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_parse_pins_ignores_block_scalar_continuation(self) -> None:
        pins = self.module.parse_pins(PINS)
        self.assertEqual([pin.id for pin in pins], ["example-tool", "example-api"])
        self.assertEqual(pins[0].kind, "binary")
        self.assertEqual(pins[0].expires, date(2026, 1, 31))
        self.assertEqual(pins[1].kind, "api")

    def test_repository_pins_parse(self) -> None:
        pins = self.module.parse_pins(
            (REPO_ROOT / "upstream" / "pins.yaml").read_text(encoding="utf-8")
        )
        self.assertGreaterEqual(len(pins), 2)
        self.assertEqual(pins[0].repo, "sigstore/cosign")


class EvaluateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self.pin = self.module.Pin(
            id="example-tool",
            repo="example/tool",
            kind="binary",
            channel="canary",
            status="active",
            version="1.0.0",
            ref="v1.0.0",
            last_verified=date(2026, 1, 1),
            expires=date(2026, 1, 31),
        )

    def test_expired_update_advisory_archive(self) -> None:
        state = self.module.PinState(
            latest_tag="v2.0.0",
            archived=True,
            advisories=(
                {
                    "ghsa_id": "GHSA-test",
                    "published_at": "2026-02-01T00:00:00Z",
                    "summary": "bad",
                },
            ),
        )
        codes = {finding.code for finding in self.module.evaluate_pin(self.pin, state, TODAY)}
        self.assertIn("pin-expired", codes)
        self.assertIn("update-available", codes)
        self.assertIn("security-advisory", codes)
        self.assertIn("upstream-archived", codes)
        self.assertIn("verification-stale", codes)

    def test_api_pin_skips_release_and_advisory(self) -> None:
        pin = self.module.Pin(
            id="example-api",
            repo="example/api",
            kind="api",
            channel="production",
            status="active",
            version="2022-11-28",
            ref="X-Api-Version: 2022-11-28",
            last_verified=date(2026, 12, 1),
            expires=date(2027, 6, 1),
        )
        state = self.module.PinState(latest_tag="v99", advisories=({"ghsa_id": "x", "published_at": "2026-12-02T00:00:00Z"},))
        self.assertEqual(self.module.evaluate_pin(pin, state, TODAY), [])

    def test_current_pin_has_no_findings(self) -> None:
        pin = self.module.Pin(
            id="example-tool",
            repo="example/tool",
            kind="binary",
            channel="canary",
            status="active",
            version="1.0.0",
            ref="v1.0.0",
            last_verified=date(2026, 12, 1),
            expires=date(2027, 6, 1),
        )
        state = self.module.PinState(latest_tag="v1.0.0")
        self.assertEqual(self.module.evaluate_pin(pin, state, TODAY), [])


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_cli_with_fake_gh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "upstream").mkdir()
            (root / "upstream" / "pins.yaml").write_text(PINS, encoding="utf-8")
            fake = root / "gh"
            fake.write_text(
                "#!/bin/sh\n"
                "case \"$2\" in\n"
                "  repos/example/tool) echo '{\"archived\":false,\"pushed_at\":\"2026-12-01T00:00:00Z\"}' ;;\n"
                "  repos/example/tool/releases/latest) echo '{\"tag_name\":\"v2.0.0\",\"published_at\":\"2026-12-01T00:00:00Z\",\"html_url\":\"https://example\"}' ;;\n"
                "  repos/example/tool/security-advisories*) echo '[{\"ghsa_id\":\"GHSA-test\",\"published_at\":\"2026-02-01T00:00:00Z\",\"summary\":\"bad\"}]' ;;\n"
                "  repos/example/api) echo '{\"archived\":false,\"pushed_at\":\"2026-12-01T00:00:00Z\"}' ;;\n"
                "  *) echo '{}' ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            out = root / "report.json"
            with contextlib.redirect_stderr(io.StringIO()):
                code = self.module.main(
                    ["--root", str(root), "--today", "2026-12-07", "--gh", str(fake), "--json", "--out", str(out)]
                )
            report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(report["schema"], "change-harness/upstream-watch-report/v0.1")
        codes = {finding["code"] for finding in report["findings"]}
        self.assertIn("pin-expired", codes)
        self.assertIn("security-advisory", codes)

    def test_fail_on_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "upstream").mkdir()
            (root / "upstream" / "pins.yaml").write_text(PINS, encoding="utf-8")
            fake = root / "gh"
            fake.write_text(
                "#!/bin/sh\n"
                "case \"$2\" in\n"
                "  repos/example/tool) echo '{\"archived\":false}' ;;\n"
                "  repos/example/tool/releases/latest) echo '{\"tag_name\":\"v2.0.0\"}' ;;\n"
                "  repos/example/tool/security-advisories*) echo '[]' ;;\n"
                "  repos/example/api) echo '{\"archived\":false}' ;;\n"
                "  *) echo '{}' ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                code = self.module.main(
                    ["--root", str(root), "--today", "2026-12-07", "--gh", str(fake), "--fail-on-issues"]
                )
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
