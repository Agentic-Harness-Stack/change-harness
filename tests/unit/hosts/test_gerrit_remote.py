from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from change_harness.gerrit_remote import (
    DEFAULT_SSH_PORT,
    GerritRemoteError,
    looks_like_gerrit_remote,
    normalize_project,
    parse_gerrit_remote,
    parse_gitreview,
    parse_gitweb_url,
    read_gitreview,
    resolve_gerrit_remote,
)
from change_harness.hosts.consumer_config import (
    ConsumerConfig,
    ConsumerConfigError,
)
from change_harness.local_ui.identity_provisioner import host_from_remote_url


TARGET_GITWEB = (
    "https://gerrit.example.test/gitweb?p=team%2Fproject.git;a=summary"
)


class GitwebParsingTests(unittest.TestCase):
    def test_target_gitweb_url_yields_canonical_project_and_origin(self) -> None:
        remote = parse_gitweb_url(TARGET_GITWEB)
        self.assertEqual(remote.project, "team/project")
        self.assertEqual(remote.web_base_url, "https://gerrit.example.test")
        self.assertEqual(remote.source, "gitweb")
        self.assertEqual(
            parse_gerrit_remote(TARGET_GITWEB).project, "team/project"
        )
        self.assertTrue(looks_like_gerrit_remote(TARGET_GITWEB))

    def test_gitweb_url_requires_project_parameter(self) -> None:
        with self.assertRaises(GerritRemoteError):
            parse_gitweb_url("https://gerrit.example.test/gitweb;a=summary")
        with self.assertRaises(GerritRemoteError):
            parse_gitweb_url("https://gerrit.example.test/summary")


class CloneRemoteParsingTests(unittest.TestCase):
    def test_ssh_remote_keeps_user_and_port(self) -> None:
        remote = parse_gerrit_remote(
            "ssh://git@gerrit.example.test:29418/team/project.git"
        )
        self.assertEqual(remote.project, "team/project")
        self.assertEqual(remote.ssh_host, "gerrit.example.test")
        self.assertEqual(remote.ssh_port, DEFAULT_SSH_PORT)
        self.assertEqual(remote.ssh_user, "git")
        self.assertIsNone(remote.web_base_url)

    def test_scp_remote_and_https_remote(self) -> None:
        scp = parse_gerrit_remote("git@code.example.internal:team/project.git")
        self.assertEqual(scp.project, "team/project")
        self.assertEqual(scp.ssh_port, DEFAULT_SSH_PORT)
        web = parse_gerrit_remote(
            "https://code.example.internal/a/team/project"
        )
        self.assertEqual(web.project, "team/project")
        self.assertEqual(web.web_base_url, "https://code.example.internal")

    def test_private_hostname_is_not_guessed_as_gerrit_without_signal(self) -> None:
        remote = "https://code.example.internal/team/project"
        self.assertFalse(looks_like_gerrit_remote(remote))
        self.assertFalse(looks_like_gerrit_remote("git@code.example.internal:team/project"))
        self.assertEqual(
            host_from_remote_url(remote), "unknown"
        )
        self.assertEqual(
            host_from_remote_url(
                "https://code.example.internal/gitweb?p=team%2Fproject.git;a=summary"
            ),
            "gerrit",
        )

    def test_rejects_credentials_bad_ports_and_non_project_paths(self) -> None:
        bad_values = (
            "https://user:secret@gerrit.example/team/project",
            "ssh://git:secret@gerrit.example:29418/team/project",
            "ssh://git@gerrit.example:99999/team/project",
            "https://gerrit.example/c/team/project/+/42",
            "https://gerrit.example/gitweb",
            "not a remote",
            "file:///tmp/repo",
        )
        for value in bad_values:
            with self.subTest(value=value):
                with self.assertRaises(GerritRemoteError):
                    parse_gerrit_remote(value)


class GitreviewTests(unittest.TestCase):
    def test_gitreview_supplies_project_and_ssh_endpoint(self) -> None:
        remote = parse_gitreview(
            "[gerrit]\n"
            "host=gerrit.example.internal\n"
            "port=29418\n"
            "project=team/project.git\n"
            "defaultbranch=master\n"
            "username=review-bot\n"
        )
        self.assertEqual(remote.project, "team/project")
        self.assertEqual(remote.ssh_host, "gerrit.example.internal")
        self.assertEqual(remote.ssh_port, 29418)
        self.assertEqual(remote.default_branch, "master")
        self.assertEqual(remote.username, "review-bot")

    def test_read_resolve_and_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".gitreview").write_text(
                "[gerrit]\nhost=gerrit.example.internal\n"
                "project=team/project\n",
                encoding="utf-8",
            )
            self.assertEqual(read_gitreview(root).project, "team/project")
            resolved = resolve_gerrit_remote(
                "ssh://git@gerrit.example.internal:29418/team/project",
                root=root,
            )
            self.assertEqual(resolved.project, "team/project")
            self.assertIsNone(resolved.web_base_url)
            with self.assertRaises(GerritRemoteError):
                resolve_gerrit_remote(
                    "https://gerrit.example.internal/other/project",
                    root=root,
                )
            with self.assertRaises(GerritRemoteError):
                resolve_gerrit_remote(root=root, project="team/other")

    def test_invalid_gitreview(self) -> None:
        for text in (
            "[gerrit]\nproject=team/project\n",
            "[gerrit]\nhost=gerrit.example\n",
            "[gerrit]\nhost=gerrit.example\nproject=../escape\n",
            "[gerrit]\nhost=gerrit.example\nproject=a/b\nport=0\n",
        ):
            with self.subTest(text=text):
                with self.assertRaises(GerritRemoteError):
                    parse_gitreview(text)

    def test_normalize_project_rejects_unsafe_paths(self) -> None:
        self.assertEqual(normalize_project(" /team/project.git/ "), "team/project")
        for value in ("", "/", "..", "team//project", "-team/demo", "team/a b"):
            with self.subTest(value=value):
                with self.assertRaises(GerritRemoteError):
                    normalize_project(value)


class ConsumerConfigGerritTests(unittest.TestCase):
    def test_explicit_private_gerrit_config_is_non_secret(self) -> None:
        config = ConsumerConfig.from_mapping(
            {
                "schema": "change-harness/consumer/v0.1",
                "repository": "team/project",
                "provider": "gerrit",
                "gerrit": {
                    "project": "team/project",
                    "web_base_url": "https://gerrit.example.test",
                    "event_mode": "poll",
                    "label": "Verified",
                },
            }
        )
        self.assertEqual(config.provider, "gerrit")
        self.assertEqual(config.gerrit["project"], "team/project")

    def test_gerrit_config_rejects_secrets_and_unknown_fields(self) -> None:
        base = {
            "schema": "change-harness/consumer/v0.1",
            "repository": "team/project",
            "provider": "gerrit",
        }
        for gerrit in (
            {"project": "team/project", "http_password": "secret"},
            {"project": "team/project", "token": "secret"},
            {"project": "team/project", "username": "bot"},
            {"project": "team/project", "unknown": True},
            {"project": "team/project", "event_mode": "magic"},
            {"project": "team/project", "ssh_port": 0},
        ):
            with self.subTest(gerrit=gerrit):
                with self.assertRaises(ConsumerConfigError):
                    ConsumerConfig.from_mapping({**base, "gerrit": gerrit})


if __name__ == "__main__":
    unittest.main()
