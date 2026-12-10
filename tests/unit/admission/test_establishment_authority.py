"""The question the establishment path asks GitHub, and what its answers mean.

`_establishment_authority` decides whether a root may be installed, so its
answers are load-bearing:

    admin / maintain   -> True    (the actor may act on this repository)
    write / read / ...  -> False   (the actor may not, by role)
    no answer / error   -> None    (the question could not be answered)

`None` and `False` both refuse, but they are not the same finding, and the
caller reports them differently. Collapsing them would turn "GitHub was down"
into "you are not an administrator" - a false accusation dressed as a denial.

The transport is stubbed: no test here reaches the network. What is checked is
the mapping from a role name to an answer, and the URL the question is asked
about - the part a fork could try to redirect.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from change_harness import cli  # noqa: E402


def arguments(**over):
    base = dict(repository="owner/name", gate_token="tok")
    base.update(over)
    return cli.argparse.Namespace(**base)


class Responding:
    """A urlopen stand-in that answers with one role, or raises, or records."""

    def __init__(self, role=None, error=None):
        self.role = role
        self.error = error
        self.urls = []

    def __call__(self, request, timeout=None):
        self.urls.append(request.full_url)
        if self.error is not None:
            raise self.error
        body = json.dumps({"role_name": self.role}).encode("utf-8")
        return io.BytesIO(body)


def ask_with(role=None, error=None, **over):
    fake = Responding(role=role, error=error)
    with mock.patch("urllib.request.urlopen", fake):
        authority = cli._establishment_authority(arguments(**over))
        if authority is None:
            return None, fake
        return authority("someone"), fake


class EstablishmentAuthorityTest(unittest.TestCase):
    def test_admin_and_maintain_are_admitted(self) -> None:
        for role in ("admin", "maintain"):
            with self.subTest(role=role):
                self.assertIs(ask_with(role=role)[0], True)

    def test_write_is_not_enough_to_install_a_root(self) -> None:
        """write lets an account push a branch, not change the trust config."""
        self.assertIs(ask_with(role="write")[0], False)

    def test_an_unknown_role_is_a_refusal(self) -> None:
        self.assertIs(ask_with(role="read")[0], False)
        self.assertIs(ask_with(role="triage")[0], False)

    def test_a_missing_role_is_a_refusal_not_an_admission(self) -> None:
        """An empty payload must never read as "allowed"."""
        self.assertIs(ask_with(role=None)[0], False)

    def test_a_network_failure_is_unanswered_not_refused(self) -> None:
        """None, not False: the actor was never judged."""
        self.assertIsNone(
            ask_with(error=urllib.error.URLError("down"))[0])

    def test_no_actor_asks_nothing(self) -> None:
        authority = cli._establishment_authority(arguments())
        self.assertIsNotNone(authority)
        self.assertIsNone(authority(None))
        self.assertIsNone(authority(""))

    def test_without_a_repository_or_token_there_is_no_question(self) -> None:
        self.assertIsNone(cli._establishment_authority(
            arguments(repository=None)))
        self.assertIsNone(cli._establishment_authority(
            arguments(gate_token="")))
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": ""}):
            self.assertIsNone(cli._establishment_authority(
                cli.argparse.Namespace(repository="owner/name")))

    def test_the_token_falls_back_to_the_environment(self) -> None:
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "envtok"}):
            authority = cli._establishment_authority(
                cli.argparse.Namespace(repository="owner/name"))
        self.assertIsNotNone(authority)

    def test_the_question_is_asked_about_the_named_repository(self) -> None:
        """Not about a fork, and not about whatever the checkout points at."""
        _, fake = ask_with(role="admin", repository="the/real-one")
        self.assertEqual(len(fake.urls), 1)
        self.assertIn("/repos/the/real-one/collaborators/", fake.urls[0])

    def test_an_actor_is_percent_escaped(self) -> None:
        """A login is data in the path; it must not steer the request."""
        _, fake = ask_with(role="admin")
        self.assertIn("/collaborators/someone/permission", fake.urls[0])

    def test_a_login_with_a_slash_stays_one_path_segment(self) -> None:
        """A crafted login must not become two path segments of the URL."""
        fake = Responding(role="admin")
        with mock.patch("urllib.request.urlopen", fake):
            authority = cli._establishment_authority(arguments())
            authority("a/b")
        self.assertIn("/collaborators/a%2Fb/permission", fake.urls[0])
