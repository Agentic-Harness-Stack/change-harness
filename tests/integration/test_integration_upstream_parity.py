"""Parity between the integration manifests and the upstream pin registry.

Each ``integrations/*.json`` manifest names the upstream project it adopts and,
when the component is pinned, the id of its entry in ``upstream/pins.yaml``.
Without this check the two registries can drift: a manifest can keep claiming
a repo, license, or channel that the pin registry no longer records. A
production integration must also carry a pin, because a production dependency
without registry provenance is exactly the untracked state the pin registry
exists to prevent.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path
from types import ModuleType

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
INTEGRATIONS = REPO / "integrations"
PINS = REPO / "upstream" / "pins.yaml"
UPSTREAM_CHECK = REPO / "upstream" / "upstream_check.py"


def load_upstream_check() -> ModuleType:
    """Load the stdlib-only pin parser without importing the pinned script."""

    spec = importlib.util.spec_from_file_location(
        "upstream_check_for_integration_parity", UPSTREAM_CHECK
    )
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


def upstream_pins() -> dict[str, dict[str, object]]:
    document = load_upstream_check().load_pins(PINS)
    return {pin["id"]: pin for pin in document["upstreams"]}


class IntegrationUpstreamParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pins = upstream_pins()
        cls.integrations = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in sorted(INTEGRATIONS.glob("*.json"))
        ]

    def test_non_null_pins_resolve_to_the_upstream_registry(self) -> None:
        for integration in self.integrations:
            upstream = integration["upstream"]
            pin_id = upstream["pin"]
            if pin_id is None:
                continue
            with self.subTest(integration=integration["id"], pin=pin_id):
                self.assertIn(
                    pin_id,
                    self.pins,
                    f"{integration['id']} names a pin missing from upstream/pins.yaml",
                )
                pin = self.pins[pin_id]
                self.assertEqual(
                    upstream["repo"],
                    pin["repo"],
                    f"{integration['id']} repo disagrees with pin {pin_id}",
                )
                self.assertEqual(
                    upstream["license"],
                    pin["license"],
                    f"{integration['id']} license disagrees with pin {pin_id}",
                )
                self.assertEqual(
                    upstream["channel"],
                    pin["channel"],
                    f"{integration['id']} channel disagrees with pin {pin_id}",
                )

    def test_production_integrations_cannot_have_a_null_pin(self) -> None:
        production = [
            integration
            for integration in self.integrations
            if integration["upstream"]["channel"] == "production"
        ]
        self.assertTrue(production, "no production integration is registered")
        for integration in production:
            with self.subTest(integration=integration["id"]):
                self.assertIsNotNone(
                    integration["upstream"]["pin"],
                    "a production integration must name an upstream pin",
                )


if __name__ == "__main__":
    unittest.main()
