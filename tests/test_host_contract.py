from __future__ import annotations

import hashlib
import unittest

from change_harness.host_contract import (
    CHECK_NAME,
    PROVIDERS,
    Decision,
    HostEvent,
    body_digest,
    canonical_bytes,
    document_digest,
)

BASE = "a" * 40
HEAD = "b" * 40
DIGEST = "sha256:" + "1" * 64
OTHER_DIGEST = "sha256:" + "2" * 64


def make_event(**overrides: object) -> HostEvent:
    values: dict[str, object] = {
        "provider": "github",
        "repo": "owner/repo",
        "change_id": "42",
        "base_sha": BASE,
        "head_sha": HEAD,
        "actor": "alice",
        "raw_digest": DIGEST,
        "labels": ("ready", "gate"),
    }
    values.update(overrides)
    return HostEvent(**values)  # type: ignore[arg-type]


class HostEventTests(unittest.TestCase):
    def test_normalizes_and_deduplicates_labels(self) -> None:
        event = make_event(
            provider="github",
            repo="group/subgroup/project",
            change_id="I0123456789abcdef",
            base_sha=BASE.upper(),
            head_sha=HEAD.upper(),
            labels=("ready", "gate", "ready"),
        )

        self.assertEqual(event.provider, "github")
        self.assertEqual(event.repo, "group/subgroup/project")
        self.assertEqual(event.change_id, "I0123456789abcdef")
        self.assertEqual(event.base_sha, BASE)
        self.assertEqual(event.head_sha, HEAD)
        self.assertEqual(event.labels, ("ready", "gate"))
        self.assertEqual(event.raw_digest, DIGEST)

    def test_accepts_each_known_provider(self) -> None:
        self.assertEqual(PROVIDERS, ("github", "gitlab", "gerrit"))
        for provider in PROVIDERS:
            with self.subTest(provider=provider):
                self.assertEqual(make_event(provider=provider).provider, provider)

    def test_rejects_malformed_or_unknown_provider(self) -> None:
        for provider in (
            "",
            "GitHub",
            "git hub",
            "1github",
            "custom",
            "bitbucket",
        ):
            with self.subTest(provider=provider):
                with self.assertRaises(ValueError):
                    make_event(provider=provider)

    def test_rejects_malformed_repository(self) -> None:
        for repo in ("", "/repo", "owner/", "owner//repo", "../repo", "owner/re\npo"):
            with self.subTest(repo=repo):
                with self.assertRaises(ValueError):
                    make_event(repo=repo)

    def test_rejects_malformed_sha(self) -> None:
        for name in ("base_sha", "head_sha"):
            for value in ("", "a" * 39, "g" * 40, 123):
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError):
                        make_event(**{name: value})

    def test_rejects_malformed_actor_and_change_id(self) -> None:
        for actor in ("", "   ", "alice\nadmin", None):
            with self.subTest(actor=actor):
                with self.assertRaises(ValueError):
                    make_event(actor=actor)
        for change_id in ("", "42 43", "line\nbreak"):
            with self.subTest(change_id=change_id):
                with self.assertRaises(ValueError):
                    make_event(change_id=change_id)

    def test_rejects_malformed_digest(self) -> None:
        for digest in (
            "",
            "1" * 64,
            "sha256:" + "A" * 64,
            "sha256:" + "1" * 63,
            "sha1:" + "1" * 40,
        ):
            with self.subTest(digest=digest):
                with self.assertRaises(ValueError):
                    make_event(raw_digest=digest)

    def test_rejects_malformed_labels(self) -> None:
        for labels in ("ready", b"ready", {"ready"}, (1,), ("",)):
            with self.subTest(labels=labels):
                with self.assertRaises(ValueError):
                    make_event(labels=labels)


class DecisionTests(unittest.TestCase):
    def test_defaults_and_normalization(self) -> None:
        decision = Decision(
            verdict="PASS",
            risk="r0",
            reasons=("policy passed", "policy passed"),
            evidence_digests=(DIGEST, DIGEST),
        )

        self.assertEqual(decision.verdict, "pass")
        self.assertEqual(decision.risk, "R0")
        self.assertEqual(decision.reasons, ("policy passed",))
        self.assertEqual(decision.evidence_digests, (DIGEST,))
        self.assertEqual(decision.check_name, CHECK_NAME)

    def test_accepts_each_verdict_and_risk(self) -> None:
        for verdict in ("pass", "fail", "unknown"):
            for risk in ("R0", "R1", "R2", "R3", "C0"):
                with self.subTest(verdict=verdict, risk=risk):
                    decision = Decision(verdict=verdict, risk=risk)
                    self.assertEqual(decision.verdict, verdict)
                    self.assertEqual(decision.risk, risk)

    def test_rejects_malformed_verdict_and_risk(self) -> None:
        for verdict in ("", "maybe", "neutral", 1, None):
            with self.subTest(verdict=verdict):
                with self.assertRaises(ValueError):
                    Decision(verdict=verdict, risk="R0")  # type: ignore[arg-type]
        for risk in ("", "r4", "C1", "critical", None):
            with self.subTest(risk=risk):
                with self.assertRaises(ValueError):
                    Decision(verdict="pass", risk=risk)  # type: ignore[arg-type]

    def test_rejects_malformed_reasons_and_evidence(self) -> None:
        for reasons in (("",), ("line\nbreak",), ("ok", 1)):
            with self.subTest(reasons=reasons):
                with self.assertRaises(ValueError):
                    Decision(
                        verdict="pass",
                        risk="R0",
                        reasons=reasons,  # type: ignore[arg-type]
                    )
        for digests in ((("1" * 64),), ("sha256:" + "G" * 64,)):
            with self.subTest(digests=digests):
                with self.assertRaises(ValueError):
                    Decision(
                        verdict="pass",
                        risk="R0",
                        evidence_digests=digests,
                    )

    def test_rejects_malformed_check_name(self) -> None:
        for name in ("", "change harness/verdict", "../verdict", 7):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    Decision(
                        verdict="pass",
                        risk="R0",
                        check_name=name,  # type: ignore[arg-type]
                    )


class DigestTests(unittest.TestCase):
    def test_body_digest_is_the_sha256_of_the_exact_bytes(self) -> None:
        self.assertEqual(
            body_digest(b""),
            "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )
        self.assertEqual(
            body_digest(b"change-harness"),
            "sha256:" + hashlib.sha256(b"change-harness").hexdigest(),
        )

    def test_body_digest_rejects_non_bytes(self) -> None:
        for body in ("text", 1, None):
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    body_digest(body)  # type: ignore[arg-type]

    def test_canonical_bytes_are_order_independent(self) -> None:
        first = {"b": [2, 1], "a": {"d": None, "c": True}}
        second = {"a": {"c": True, "d": None}, "b": [2, 1]}

        self.assertEqual(canonical_bytes(first), canonical_bytes(second))
        self.assertEqual(document_digest(first), document_digest(second))
        self.assertNotEqual(
            document_digest({"a": 1}), document_digest({"a": 2})
        )

    def test_document_digest_rejects_non_mapping(self) -> None:
        for document in ([], "document", None):
            with self.subTest(document=document):
                with self.assertRaises(ValueError):
                    document_digest(document)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
