"""Contract checks for the service-authority package layout and OpenAPI file."""

from __future__ import annotations

import importlib
import sys
import tomllib
import unittest

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

from service_support import REPO_ROOT as ROOT

SERVICE = ROOT / "services" / "control-plane"
SERVICES = SERVICE / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "d" * 64
EVIDENCE = "sha256:" + "e" * 64
PERMIT = "sha256:" + "f" * 64


class PackageLayoutTests(unittest.TestCase):
    def test_requested_packages_exist(self) -> None:
        root = SERVICES / "control_plane"
        for relative in (
            "api",
            "remote_ui",
            "auth",
            "tenancy",
            "audit",
            "webhooks",
            "persistence",
            "signer_client",
            "publication_requests",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((root / relative / "__init__.py").is_file())

    def test_old_import_paths_remain_compatible(self) -> None:
        pairs = (
            ("control_plane.app", "create_app"),
            ("control_plane.web", "RemoteUI"),
            ("control_plane.store", "Store"),
            ("control_plane.tenants", "TenantBinding"),
            ("control_plane.credentials", "InstallationTokenProvider"),
        )
        for module_name, attribute in pairs:
            with self.subTest(module=module_name):
                module = importlib.import_module(module_name)
                self.assertTrue(hasattr(module, attribute))

    def test_service_packages_are_separate_distributions(self) -> None:
        root = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        include = root["tool"]["setuptools"]["packages"]["find"]["include"]
        self.assertEqual(include, ["change_harness*"])
        for name, script in (
            ("signer", "change-harness-signer"),
            ("publisher", "change-harness-publisher"),
            ("merger", "change-harness-merger"),
        ):
            with self.subTest(service=name):
                metadata = tomllib.loads(
                    (ROOT / "services" / name / "pyproject.toml").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertIn(script, metadata["project"]["scripts"])
                self.assertNotEqual(
                    metadata["project"]["name"], "change-harness"
                )


@unittest.skipUnless(yaml is not None, "PyYAML is not installed")
class OpenAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.path = SERVICE / "api" / "openapi.yaml"
        cls.document = yaml.safe_load(cls.path.read_text(encoding="utf-8"))

    def test_openapi_is_valid_and_versioned(self) -> None:
        self.assertEqual(self.document["openapi"], "3.1.0")
        self.assertEqual(
            self.document["info"]["version"], "0.1.0.dev0"
        )
        self.assertTrue(self.document["paths"])

    def test_documents_health_version_and_read_surfaces(self) -> None:
        paths = self.document["paths"]
        for path in (
            "/healthz",
            "/readyz",
            "/version",
            "/webhooks/{provider}",
            "/ui/config",
            "/ui/evidence",
            "/ui/publication",
            "/ui/audit",
            "/ui/api/publication",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)

    def test_no_authority_mutation_or_secret_surface(self) -> None:
        for path, methods in self.document["paths"].items():
            lowered = path.lower()
            with self.subTest(path=path):
                for forbidden in ("merge", "approve", "sign", "key"):
                    self.assertNotIn(forbidden, lowered)
                self.assertNotIn("put", methods)
                self.assertNotIn("delete", methods)
        text = self.path.read_text(encoding="utf-8").lower()
        for forbidden in ("private_key", "app_private", "begin private key"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, text)


class PublicationRequestTests(unittest.TestCase):
    def document(self, **overrides: object) -> dict[str, object]:
        values: dict[str, object] = {
            "tenant_id": "tenant-one",
            "provider": "github",
            "repo": "owner/repo",
            "change_id": "pr-7",
            "base_sha": BASE,
            "head_sha": HEAD,
            "tree_sha": TREE,
            "policy_digest": POLICY,
            "delivery_id": "delivery-1",
            "evidence_digest": EVIDENCE,
            "permit_digest": PERMIT,
        }
        values.update(overrides)
        return values

    def test_store_is_idempotent_per_delivery(self) -> None:
        module = importlib.import_module("control_plane.publication_requests")
        store = module.InMemoryPublicationRequestStore()
        first = store.submit(module.PublicationRequest(**self.document()))
        second = store.submit(module.PublicationRequest(**self.document()))
        self.assertEqual(first, second)
        self.assertEqual(len(store.pending("tenant-one")), 1)
        with self.assertRaises(module.PublicationRequestError):
            store.submit(
                module.PublicationRequest(
                    **self.document(head_sha="9" * 40)
                )
            )

    def test_store_is_tenant_scoped_and_never_authorizes_merge(self) -> None:
        module = importlib.import_module("control_plane.publication_requests")
        store = module.InMemoryPublicationRequestStore()
        row = store.submit(module.PublicationRequest(**self.document()))
        self.assertIsNone(store.get("tenant-two", row.delivery_id))
        self.assertFalse(row.to_dict()["authorizes_merge"])
        self.assertEqual(row.state, "pending")
        published = store.mark("tenant-one", row.delivery_id, "published")
        self.assertEqual(published.state, "published")
        self.assertEqual(store.pending("tenant-one"), ())


class VersionSurfaceTests(unittest.TestCase):
    def test_version_constants_match_packaging(self) -> None:
        api = importlib.import_module("control_plane.api")
        metadata = tomllib.loads(
            (SERVICE / "pyproject.toml").read_text(encoding="utf-8")
        )
        self.assertEqual(api.SERVICE_VERSION, metadata["project"]["version"])
        self.assertEqual(api.SERVICE_API_VERSION, "v1")

    def test_create_app_exposes_version_when_fastapi_is_available(self) -> None:
        app_module = importlib.import_module("control_plane.api.app")
        if not app_module.FASTAPI_AVAILABLE:
            self.skipTest("FastAPI is not installed")
        from fastapi.testclient import TestClient

        env = {
            "CHANGE_HARNESS_PROVIDERS": "github",
            "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": "webhook-secret",
            "CHANGE_HARNESS_EXPECTED_REPO": "owner/repo",
        }
        from unittest import mock

        with mock.patch.dict("os.environ", env, clear=False):
            client = TestClient(app_module.create_app())
            response = client.get("/version")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["version"], "0.1.0.dev0")
        self.assertEqual(response.json()["api_version"], "v1")


if __name__ == "__main__":
    unittest.main()
