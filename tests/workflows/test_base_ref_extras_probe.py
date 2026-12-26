from __future__ import annotations

import unittest
try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
WORKFLOW = REPO / ".github" / "workflows" / "base-ref.yml"
TEMPLATE = REPO / "templates" / "hosts" / "github" / "base-ref.yml"


class BaseRefExtrasProbeTests(unittest.TestCase):
    def test_probes_declared_dev_and_test_extras(self) -> None:
        for path in (WORKFLOW, TEMPLATE):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=str(path)):
                self.assertIn("tomllib.loads(Path('base/pyproject.toml')", text)
                self.assertIn("for name in ('dev', 'test')", text)
                self.assertIn('base[$EXTRAS]', text)
                self.assertNotIn('if ! python -m pip install --quiet -e "base[test]"', text)


if __name__ == "__main__":
    unittest.main()
