from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError
from types import MappingProxyType

from change_harness.policy.identity import (
    IdentityPort,
    Principal,
    StaticIdentityPort,
    normalize_oidc_claims,
)

GITHUB_ISSUER = "https://token.actions.githubusercontent.com"
GITHUB_AUDIENCE = "https://github.com/example"
GITHUB_SUBJECT = "repo:example/change-harness:ref:refs/heads/main"

GITLAB_ISSUER = "https://gitlab.example.com"
GITLAB_AUDIENCE = "change-harness"
GITLAB_SUBJECT = "project_path:example/change-harness:ref_type:branch:ref:main"

SPIFFE_SUBJECT = "spiffe://example.org/ns/ci/sa/change-harness"


def github_claims(**overrides: object) -> dict[str, object]:
    claims: dict[str, object] = {
        "iss": GITHUB_ISSUER,
        "aud": GITHUB_AUDIENCE,
        "sub": GITHUB_SUBJECT,
        "repository": "example/change-harness",
        "ref": "refs/heads/main",
    }
    claims.update(overrides)
    return claims


def gitlab_claims(**overrides: object) -> dict[str, object]:
    claims: dict[str, object] = {
        "iss": GITLAB_ISSUER,
        "aud": [GITLAB_ISSUER, GITLAB_AUDIENCE],
        "sub": GITLAB_SUBJECT,
        "principal_kind": "agent",
        "agent_seat": "reviewer-1",
        "namespace_id": "42",
    }
    claims.update(overrides)
    return claims


def make_principal(**overrides: object) -> Principal:
    values: dict[str, object] = {
        "principal": "alice",
        "kind": "human",
        "issuer": GITHUB_ISSUER,
        "subject": "alice",
        "audience": GITHUB_AUDIENCE,
        "claims": {"role": "owner"},
    }
    values.update(overrides)
    return Principal(**values)


class PrincipalTests(unittest.TestCase):
    def test_is_frozen_with_read_only_claims(self) -> None:
        principal = make_principal()

        self.assertIsInstance(principal.claims, MappingProxyType)
        with self.assertRaises(FrozenInstanceError):
            principal.principal = "bob"
        with self.assertRaises(TypeError):
            principal.claims["role"] = "admin"

    def test_defaults_optional_fields_and_empty_claims(self) -> None:
        principal = Principal(
            principal="svc",
            kind="service",
            issuer=GITLAB_ISSUER,
            subject=GITLAB_SUBJECT,
            audience=GITLAB_AUDIENCE,
        )

        self.assertIsNone(principal.seat)
        self.assertIsNone(principal.spiffe_id)
        self.assertEqual(dict(principal.claims), {})

    def test_rejects_invalid_kind_and_empty_required_fields(self) -> None:
        with self.assertRaises(ValueError):
            make_principal(kind="robot")
        with self.assertRaises(ValueError):
            make_principal(issuer=" ")
        with self.assertRaises(ValueError):
            make_principal(subject="")
        with self.assertRaises(ValueError):
            make_principal(audience="")


class NormalizeOidcClaimsTests(unittest.TestCase):
    def test_normalizes_github_claims_to_service_principal(self) -> None:
        claims = github_claims()

        principal = normalize_oidc_claims(
            claims,
            expected_issuer=GITHUB_ISSUER,
            expected_audience=GITHUB_AUDIENCE,
        )

        self.assertIsInstance(principal, Principal)
        self.assertEqual(principal.principal, GITHUB_SUBJECT)
        self.assertEqual(principal.kind, "service")
        self.assertEqual(principal.issuer, GITHUB_ISSUER)
        self.assertEqual(principal.subject, GITHUB_SUBJECT)
        self.assertEqual(principal.audience, GITHUB_AUDIENCE)
        self.assertIsNone(principal.seat)
        self.assertIsNone(principal.spiffe_id)
        self.assertEqual(principal.claims, claims)
        self.assertEqual(claims["repository"], "example/change-harness")

    def test_normalizes_gitlab_claims_with_audience_list_and_agent_seat(self) -> None:
        principal = normalize_oidc_claims(
            gitlab_claims(),
            expected_issuer=GITLAB_ISSUER,
            expected_audience=GITLAB_AUDIENCE,
        )

        self.assertEqual(principal.principal, GITLAB_SUBJECT)
        self.assertEqual(principal.kind, "agent")
        self.assertEqual(principal.issuer, GITLAB_ISSUER)
        self.assertEqual(principal.subject, GITLAB_SUBJECT)
        self.assertEqual(principal.audience, GITLAB_AUDIENCE)
        self.assertEqual(principal.seat, "reviewer-1")
        self.assertIsNone(principal.spiffe_id)

    def test_prefers_explicit_seat_claim(self) -> None:
        principal = normalize_oidc_claims(
            gitlab_claims(seat="merger-2"),
            expected_issuer=GITLAB_ISSUER,
            expected_audience=GITLAB_AUDIENCE,
        )

        self.assertEqual(principal.seat, "merger-2")

    def test_maps_optional_seat_claim_to_none_when_absent(self) -> None:
        principal = normalize_oidc_claims(
            github_claims(),
            expected_issuer=GITHUB_ISSUER,
            expected_audience=GITHUB_AUDIENCE,
        )

        self.assertIsNone(principal.seat)

    def test_rejects_wrong_issuer(self) -> None:
        with self.assertRaises(ValueError):
            normalize_oidc_claims(
                github_claims(),
                expected_issuer="https://issuer.example.com",
                expected_audience=GITHUB_AUDIENCE,
            )

    def test_rejects_audience_outside_string_or_list(self) -> None:
        with self.assertRaises(ValueError):
            normalize_oidc_claims(
                github_claims(),
                expected_issuer=GITHUB_ISSUER,
                expected_audience="https://other.example.com",
            )
        with self.assertRaises(ValueError):
            normalize_oidc_claims(
                gitlab_claims(),
                expected_issuer=GITLAB_ISSUER,
                expected_audience="https://other.example.com",
            )

    def test_rejects_missing_or_non_string_required_claims(self) -> None:
        for name in ("iss", "aud", "sub"):
            with self.subTest(name=name):
                claims = github_claims()
                del claims[name]
                with self.assertRaises(ValueError):
                    normalize_oidc_claims(
                        claims,
                        expected_issuer=GITHUB_ISSUER,
                        expected_audience=GITHUB_AUDIENCE,
                    )
            with self.subTest(name=name, invalid=True):
                with self.assertRaises(ValueError):
                    normalize_oidc_claims(
                        github_claims(**{name: 7}),
                        expected_issuer=GITHUB_ISSUER,
                        expected_audience=GITHUB_AUDIENCE,
                    )

    def test_rejects_empty_audience_list_and_non_string_members(self) -> None:
        with self.assertRaises(ValueError):
            normalize_oidc_claims(
                gitlab_claims(aud=[]),
                expected_issuer=GITLAB_ISSUER,
                expected_audience=GITLAB_AUDIENCE,
            )
        with self.assertRaises(ValueError):
            normalize_oidc_claims(
                gitlab_claims(aud=[GITLAB_ISSUER, 7]),
                expected_issuer=GITLAB_ISSUER,
                expected_audience=GITLAB_AUDIENCE,
            )

    def test_rejects_invalid_principal_kind(self) -> None:
        with self.assertRaises(ValueError):
            normalize_oidc_claims(
                github_claims(principal_kind="robot"),
                expected_issuer=GITHUB_ISSUER,
                expected_audience=GITHUB_AUDIENCE,
            )
        with self.assertRaises(ValueError):
            normalize_oidc_claims(
                github_claims(principal_kind=7),
                expected_issuer=GITHUB_ISSUER,
                expected_audience=GITHUB_AUDIENCE,
            )

    def test_spiffe_subject_becomes_spiffe_id(self) -> None:
        principal = normalize_oidc_claims(
            github_claims(sub=SPIFFE_SUBJECT),
            expected_issuer=GITHUB_ISSUER,
            expected_audience=GITHUB_AUDIENCE,
        )

        self.assertEqual(principal.subject, SPIFFE_SUBJECT)
        self.assertEqual(principal.spiffe_id, SPIFFE_SUBJECT)

    def test_non_spiffe_subject_has_no_spiffe_id(self) -> None:
        principal = normalize_oidc_claims(
            github_claims(),
            expected_issuer=GITHUB_ISSUER,
            expected_audience=GITHUB_AUDIENCE,
        )

        self.assertIsNone(principal.spiffe_id)

    def test_rejects_empty_or_non_mapping_claims(self) -> None:
        with self.assertRaises(ValueError):
            normalize_oidc_claims(
                {},
                expected_issuer=GITHUB_ISSUER,
                expected_audience=GITHUB_AUDIENCE,
            )
        with self.assertRaises(ValueError):
            normalize_oidc_claims(  # type: ignore[arg-type]
                ["not", "a", "mapping"],
                expected_issuer=GITHUB_ISSUER,
                expected_audience=GITHUB_AUDIENCE,
            )

    def test_is_deterministic_and_does_not_mutate_claims(self) -> None:
        claims = github_claims()

        first = normalize_oidc_claims(
            claims,
            expected_issuer=GITHUB_ISSUER,
            expected_audience=GITHUB_AUDIENCE,
        )
        second = normalize_oidc_claims(
            claims,
            expected_issuer=GITHUB_ISSUER,
            expected_audience=GITHUB_AUDIENCE,
        )

        self.assertEqual(first, second)
        self.assertEqual(claims, github_claims())
        self.assertIsNot(first.claims, claims)


class StaticIdentityPortTests(unittest.TestCase):
    def test_returns_exact_mapped_principal_for_known_token(self) -> None:
        principal = normalize_oidc_claims(
            github_claims(),
            expected_issuer=GITHUB_ISSUER,
            expected_audience=GITHUB_AUDIENCE,
        )
        port = StaticIdentityPort({"token-1": principal})

        verified = port.verify(
            "token-1",
            audience=GITHUB_AUDIENCE,
            issuer=GITHUB_ISSUER,
        )

        self.assertIs(verified, principal)

    def test_rejects_unknown_token_without_fallback(self) -> None:
        principal = make_principal()
        port = StaticIdentityPort({"token-1": principal})

        with self.assertRaises(ValueError):
            port.verify("token-2", audience=GITHUB_AUDIENCE, issuer=GITHUB_ISSUER)
        with self.assertRaises(ValueError):
            port.verify("", audience=GITHUB_AUDIENCE, issuer=GITHUB_ISSUER)

    def test_does_not_store_token_in_principal_claims(self) -> None:
        claims = github_claims()
        principal = normalize_oidc_claims(
            claims,
            expected_issuer=GITHUB_ISSUER,
            expected_audience=GITHUB_AUDIENCE,
        )
        raw_token = "raw-secret-token"
        port = StaticIdentityPort({raw_token: principal})

        verified = port.verify(
            raw_token,
            audience=GITHUB_AUDIENCE,
            issuer=GITHUB_ISSUER,
        )

        self.assertNotIn("token", verified.claims)
        self.assertNotIn(raw_token, verified.claims)
        self.assertNotIn(raw_token, verified.claims.values())
        self.assertEqual(verified.claims, claims)

    def test_implements_identity_port_protocol(self) -> None:
        port = StaticIdentityPort({})

        self.assertIsInstance(port, IdentityPort)

    def test_rejects_invalid_mapping_entries(self) -> None:
        with self.assertRaises(ValueError):
            StaticIdentityPort({"token": object()})  # type: ignore[dict-item]
        with self.assertRaises(ValueError):
            StaticIdentityPort({7: make_principal()})  # type: ignore[dict-item]


if __name__ == "__main__":
    unittest.main()
