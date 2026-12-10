"""Static guards for the signer deployment assets."""

from __future__ import annotations

import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
SIGNER = REPO / "deploy" / "signer"


def read(path) -> str:
    return path.read_text(encoding="utf-8")


class SignerPackagingTests(unittest.TestCase):
    def test_image_is_non_root_read_only_and_never_copies_a_key(self) -> None:
        text = read(SIGNER / "Dockerfile")

        for needle in (
            "USER 10002:10002",
            "EXPOSE 8770",
            "change-harness-signer",
            "HEALTHCHECK",
            "http://127.0.0.1:8770/healthz",
        ):
            self.assertIn(needle, text)
        self.assertIn("pip install ./services/signer", text)
        for forbidden in ("app-key", "private-key", "CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY_FILE"):
            self.assertNotIn(forbidden, text)

    def test_compose_mounts_only_the_key_and_hardens_the_container(self) -> None:
        text = read(SIGNER / "compose.yaml")

        for needle in (
            "127.0.0.1:8770:8770",
            "./secrets/app-key.pem:/run/secrets/github-app-key.pem:ro",
            'user: "10002:10002"',
            "read_only: true",
            "cap_drop:",
            "no-new-privileges:true",
            "CHANGE_HARNESS_SIGNER_HOST: 0.0.0.0",
            "http://127.0.0.1:8770/healthz",
        ):
            self.assertIn(needle, text)

    def test_control_plane_compose_has_an_opt_in_signer_profile(self) -> None:
        text = read(REPO / "deploy" / "control-plane" / "compose.yaml")

        self.assertIn("profiles: [signer]", text)
        self.assertIn("../signer/.env.signer", text)
        self.assertIn("../signer/secrets/app-key.pem", text)

    def test_env_example_has_placeholders_only(self) -> None:
        text = read(SIGNER / "signer.env.example")

        for key in (
            "CHANGE_HARNESS_SIGNER_APP_ID=",
            "CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY_FILE=",
            "CHANGE_HARNESS_SIGNER_SERVICE_TOKEN=",
        ):
            self.assertIn(key, text)
        self.assertIn("replace-with", text)

    def test_systemd_unit_is_hardened(self) -> None:
        text = read(REPO / "deploy" / "systemd" / "change-harness-signer.service")

        for needle in (
            "User=change-harness-signer",
            "EnvironmentFile=/etc/change-harness/signer.env",
            "ExecStart=/opt/change-harness-signer/venv/bin/change-harness-signer",
            "NoNewPrivileges=true",
            "ProtectSystem=strict",
            "CapabilityBoundingSet=",
            "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
        ):
            self.assertIn(needle, text)

    def test_deploy_index_and_control_plane_docs_link_the_signer(self) -> None:
        self.assertIn("| Signer |", read(REPO / "deploy" / "README.md"))
        self.assertIn("deploy/signer", read(REPO / "deploy" / "control-plane" / "README.md"))


if __name__ == "__main__":
    unittest.main()
