"""Traversal through a delegable path must not reach a protected one.

`hard_protected_reason` and the scope/forbidden matchers all run on the raw
string. "templates/hosts/../../root/x" does not *start* with "root/", so the protected
table misses it, and "docs/design/../../.github/w" is still inside scope
"docs/design/**" by prefix. Either half alone would be survivable; together
they are a standing grant that admits paths it explicitly forbids.

These tests go through ``authorize_c0`` (the single entry the verifier uses)
and assert on the *refusal reason*, so a fix that refuses for an unrelated
cause does not pass by accident.
"""

from __future__ import annotations

import unittest

from change_harness.root import grants as grants_module

BASE_GRANT: dict[str, object] = {
    "schema": "change-harness/standing-grant/v0.1",
    "grant_id": "traversal-probe",
    "valid_from": "2026-11-01T00:00:00Z",
    "valid_until": "2027-02-28T23:59:59Z",
    "scopes": [{"paths": ["docs/design/**", "templates/hosts/**"], "risk": "C0-scoped"}],
    "forbidden_paths": ["root/**", ".github/**", "scripts/**"],
    "signature": "detached",
    "required_seats": ["qianwen", "workbuddy"],
}

SEATS = [
    {"seat": "qianwen", "principal": "agent-a", "key_id": "key-agent-a"},
    {"seat": "workbuddy", "principal": "agent-b", "key_id": "key-agent-b"},
]


def _authorize(paths: list[str], scopes: list[str] | None = None) -> tuple[bool, str]:
    grant = dict(BASE_GRANT)
    if scopes is not None:
        grant["scopes"] = [{"paths": scopes, "risk": "C0-scoped"}]
    return grants_module.authorize_c0(
        grant,
        paths,
        signature_verified=True,
        quorum_ok=True,
        seats=SEATS,
    )


class TraversalTests(unittest.TestCase):
    def test_escape_from_delegable_prefix_into_root_is_refused(self) -> None:
        ok, reason = _authorize(["templates/hosts/../../root/trustees.yaml"])
        self.assertFalse(ok)
        self.assertIn("protected C0 path is not delegable", reason)

    def test_escape_from_a_scope_prefix_into_github_is_refused(self) -> None:
        ok, reason = _authorize(["docs/design/../../.github/workflows/ci.yml"])
        self.assertFalse(ok)
        self.assertIn("protected C0 path is not delegable", reason)

    def test_wildcard_scope_does_not_admit_protected_paths_by_any_spelling(self) -> None:
        # "**" is the widest scope a grant can write, so with it the scope
        # check can never be the thing that refuses. Anything refused here is
        # caught by the protected table itself, on whatever spelling it took.
        for path in (
            "./root/trustees.yaml",
            "/root/trustees.yaml",
            "root\\trustees.yaml",
            "docs/../root/trustees.yaml",
        ):
            with self.subTest(path=path):
                ok, reason = _authorize([path], scopes=["**"])
                self.assertFalse(ok, f"{path} was admitted: {reason}")
                self.assertIn("protected C0 path is not delegable", reason)

    def test_double_dot_inside_an_allowed_path_still_resolves_inside(self) -> None:
        # A fix must not turn every ".." into a refusal: a path that resolves
        # back inside its own scope is a legitimate C0 change and the normal
        # spelling of it must keep working.
        ok, reason = _authorize(["templates/hosts/../hosts/renderer.py"])
        self.assertTrue(ok, reason)


if __name__ == "__main__":
    unittest.main()
