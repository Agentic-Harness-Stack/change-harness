from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import inspect
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from change_harness.evidence import dsse
from change_harness.review import reviewers
from change_harness.review.reviewer_config import ReviewersConfig, ReviewerConfigError, ReviewerSpec
from change_harness.review.reviewers import (
    APPROVE,
    REJECT,
    REASON_CALLBACK_FAILED,
    REASON_UNKNOWN_CLAIMS,
    CommandReviewerAdapter,
    FakeReviewerAdapter,
    Finding,
    ReviewRequest,
    ReviewerError,
    ReviewerExecutionError,
    ReviewerOutput,
    ReviewerOutputError,
    evaluate_independence,
    orchestrate_review,
    parse_reviewer_output,
)

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "fake_reviewer.py"
BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40


def spec(seat: str, **overrides: Any) -> ReviewerSpec:
    values: dict[str, Any] = {
        "principal": f"agent:{seat}",
        "command": (sys.executable, str(SCRIPT)),
        "vendor": f"{seat}-vendor",
        "model_family": f"{seat}-model",
        "framework": f"{seat}-framework",
        "context": f"{seat}-context",
    }
    values.update(overrides)
    return ReviewerSpec(seat=seat, **values)


def config(*specs: ReviewerSpec) -> ReviewersConfig:
    return ReviewersConfig(tuple(specs))


def request(tmp: str, **overrides: Any) -> ReviewRequest:
    values: dict[str, Any] = {
        "repo": "Agentic-Harness-Stack/doc-harness",
        "change_id": "42",
        "base_sha": BASE,
        "head_sha": HEAD,
        "worktree": Path(tmp),
        "tree_sha": TREE,
    }
    values.update(overrides)
    return ReviewRequest(**values)


class RecordingCallback:
    def __init__(self, document: dict[str, Any] | None = None) -> None:
        self.document = document if document is not None else {"signature": "test-signature", "key_id": "test-key"}
        self.drafts: list[Any] = []

    def __call__(self, draft: Any) -> dict[str, Any]:
        self.drafts.append(draft)
        return self.document


class ParsingTests(unittest.TestCase):
    def test_json_findings_and_explicit_verdict(self) -> None:
        output = parse_reviewer_output(
            {
                "verdict": "APPROVE",
                "findings": [
                    {"rule_id": "r1", "severity": "warning", "message": "m", "path": "a.py", "line": 3}
                ],
                "comment": "human summary",
            }
        )
        self.assertEqual(output.verdict, APPROVE)
        self.assertEqual(output.format, "json")
        self.assertEqual(output.findings[0].severity, "warning")
        self.assertEqual(output.findings[0].line, 3)
        self.assertEqual(output.comments, ("human summary",))

    def test_error_finding_rejects_without_explicit_verdict(self) -> None:
        output = parse_reviewer_output(
            {"findings": [{"rule_id": "r1", "severity": "critical", "message": "bad"}]}
        )
        self.assertEqual(output.verdict, REJECT)
        self.assertEqual(output.findings[0].severity, "error")

    def test_missing_finding_severity_is_fail_closed(self) -> None:
        output = parse_reviewer_output(
            {"findings": [{"rule_id": "r1", "message": "unspecified"}]}
        )
        self.assertEqual(output.verdict, REJECT)
        self.assertEqual(output.findings[0].severity, "error")

    def test_comments_never_decide_the_verdict(self) -> None:
        with_error = parse_reviewer_output(
            {
                "comment": "LGTM, ship it",
                "findings": [{"rule_id": "r1", "severity": "error", "message": "bad"}],
            }
        )
        without_findings = parse_reviewer_output(
            {"comment": "blocking concern", "findings": []}
        )
        self.assertEqual(with_error.verdict, REJECT)
        self.assertEqual(without_findings.verdict, APPROVE)

    def test_comments_are_not_part_of_the_authority_digest(self) -> None:
        first = ReviewerOutput(APPROVE, (), comments=("looks good",))
        second = ReviewerOutput(APPROVE, (), comments=("different prose",))
        self.assertEqual(first.findings_digest, second.findings_digest)

    def test_prose_only_output_is_rejected(self) -> None:
        for text in ("LGTM", "approved by a human", ""):
            with self.subTest(text=text):
                with self.assertRaises(ReviewerOutputError):
                    parse_reviewer_output(text)

    def test_sarif_parsing_and_suppression(self) -> None:
        document = {
            "version": "2.1.0",
            "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
            "runs": [
                {
                    "tool": {"driver": {"name": "fake"}},
                    "results": [
                        {
                            "ruleId": "r1",
                            "level": "error",
                            "message": {"text": "bad"},
                            "locations": [
                                {
                                    "physicalLocation": {
                                        "artifactLocation": {"uri": "a.py"},
                                        "region": {"startLine": 7},
                                    }
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        output = parse_reviewer_output(document)
        self.assertEqual(output.verdict, REJECT)
        self.assertEqual(output.format, "sarif")
        self.assertEqual(output.findings[0].path, "a.py")
        self.assertEqual(output.findings[0].line, 7)

        document["runs"][0]["results"][0]["suppressions"] = [{"kind": "external"}]
        suppressed = parse_reviewer_output(document)
        self.assertEqual(suppressed.verdict, APPROVE)
        self.assertEqual(suppressed.findings, ())

    def test_unknown_severity_is_rejected(self) -> None:
        with self.assertRaises(ReviewerOutputError):
            parse_reviewer_output(
                {"findings": [{"rule_id": "r", "severity": "blocker", "message": "m"}]}
            )

    def test_list_of_findings_is_accepted(self) -> None:
        output = parse_reviewer_output(
            [{"rule_id": "r", "severity": "note", "message": "m"}]
        )
        self.assertEqual(output.verdict, APPROVE)

    def test_invalid_document_shapes_are_rejected(self) -> None:
        for document in (42, {"unrelated": []}, {"runs": "not-a-list"}):
            with self.subTest(document=document):
                with self.assertRaises(ReviewerOutputError):
                    parse_reviewer_output(document)  # type: ignore[arg-type]


class CommandAdapterTests(unittest.TestCase):
    def test_runs_the_fake_reviewer_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = CommandReviewerAdapter(
                env={
                    "FAKE_REVIEW_SEVERITY": "error",
                    "FAKE_REVIEW_COMMENT": "prose comment",
                }
            )
            output = adapter.run(reviewer=spec("a"), request=request(tmp))

        self.assertEqual(output.verdict, REJECT)
        self.assertEqual(output.findings[0].severity, "error")
        self.assertEqual(output.comments, ("prose comment",))
        self.assertEqual(output.findings[0].path, "README.md")

    def test_requires_an_existing_worktree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing"
            adapter = CommandReviewerAdapter()
            with self.assertRaises(ReviewerExecutionError):
                adapter.run(reviewer=spec("a"), request=request(str(missing)))

    def test_nonzero_exit_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = CommandReviewerAdapter(env={"FAKE_REVIEW_EXIT": "3"})
            with self.assertRaisesRegex(ReviewerExecutionError, "exit 3"):
                adapter.run(reviewer=spec("a"), request=request(tmp))

    def test_prose_stdout_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            def runner(command: list[str], **_: Any) -> SimpleNamespace:
                return SimpleNamespace(returncode=0, stdout="LGTM", stderr="")

            adapter = CommandReviewerAdapter(runner=runner)
            with self.assertRaises(ReviewerOutputError):
                adapter.run(reviewer=spec("a"), request=request(tmp))

    def test_no_output_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            def runner(command: list[str], **_: Any) -> SimpleNamespace:
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            adapter = CommandReviewerAdapter(runner=runner)
            with self.assertRaises(ReviewerExecutionError):
                adapter.run(reviewer=spec("a"), request=request(tmp))


class ReviewRequestTests(unittest.TestCase):
    def test_rejects_invalid_shas_and_digests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for field in ("base_sha", "head_sha", "tree_sha"):
                with self.subTest(field=field):
                    with self.assertRaises(ReviewerError):
                        request(tmp, **{field: "not-a-sha"})
            for field in ("policy_digest", "evidence_bundle_digest"):
                with self.subTest(field=field):
                    with self.assertRaises(ReviewerError):
                        request(tmp, **{field: "deadbeef"})

    def test_accepts_a_string_worktree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(request(tmp).worktree, Path(tmp))


class IndependenceTests(unittest.TestCase):
    def test_unknown_claims_do_not_count(self) -> None:
        result = evaluate_independence(
            spec("a", vendor=None, model_family=None, framework=None, context=None)
        )
        self.assertFalse(result.independent)
        self.assertIn(REASON_UNKNOWN_CLAIMS, result.reasons[0])
        self.assertEqual(
            result.unknown_dimensions,
            ("vendor", "model_family", "framework", "context"),
        )

    def test_accepted_seats_must_differ_in_every_dimension(self) -> None:
        first = spec("a")
        second = spec("b", vendor="a-vendor")
        result = evaluate_independence(second, accepted=(first,))
        self.assertFalse(result.independent)
        self.assertTrue(any("vendor" in reason for reason in result.reasons))

    def test_fully_distinct_claims_are_independent(self) -> None:
        result = evaluate_independence(spec("b"), accepted=(spec("a"),))
        self.assertTrue(result.independent)
        self.assertEqual(result.reasons, ())

    def test_author_only_conflict_helpers_are_gone(self) -> None:
        # ADR 0009 decisions 4 and 5: author/fixer admission inputs are retired.
        self.assertFalse(hasattr(reviewers, "role_conflicts"))
        self.assertFalse(hasattr(reviewers, "reviewer_may_approve"))
        for name in (
            "REASON_AUTHOR",
            "REASON_AUTHOR_SEAT",
            "REASON_FIXER",
            "REASON_FIXER_SEAT",
        ):
            self.assertFalse(hasattr(reviewers, name), name)

    def test_orchestrate_review_rejects_legacy_author_arguments(self) -> None:
        parameters = inspect.signature(orchestrate_review).parameters
        for name in ("author", "fixers", "author_seat", "fixer_seats"):
            self.assertNotIn(name, parameters)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TypeError):
                orchestrate_review(
                    config=config(spec("a")),
                    request=request(tmp),
                    author="agent:a",
                    adapter=FakeReviewerAdapter({"a": {"verdict": APPROVE}}),
                    attestation_callback=RecordingCallback(),
                )


class OrchestrationTests(unittest.TestCase):
    def test_happy_path_two_independent_reviewers(self) -> None:
        now = datetime(2026, 1, 1, tzinfo=UTC)
        callback = RecordingCallback()
        adapter = FakeReviewerAdapter(
            {
                "a": {"verdict": APPROVE, "findings": []},
                "b": {"findings": [{"rule_id": "r", "severity": "warning", "message": "m"}]},
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(spec("a"), spec("b")),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=callback,
                now=now,
            )

        self.assertTrue(session.ok)
        self.assertTrue(session.complete)
        self.assertEqual(session.counted_seats, ("a", "b"))
        self.assertEqual(session.counted_principals, ("agent:a", "agent:b"))
        self.assertEqual(len(session.attestations), 2)
        self.assertEqual([draft.reviewer.seat for draft in callback.drafts], ["a", "b"])
        first = callback.drafts[0].statement
        self.assertEqual(first["head_sha"], HEAD)
        self.assertEqual(first["tree_sha"], TREE)
        self.assertEqual(first["verdict"], APPROVE)
        self.assertEqual(first["issued_at"], "2026-01-01T00:00:00Z")
        self.assertEqual(first["expires_at"], "2026-01-01T01:00:00Z")
        self.assertEqual(callback.drafts[0].findings_digest, session.outcomes[0].findings_digest)
        self.assertEqual(session.outcomes[0].status, "approved")
        self.assertEqual(session.outcomes[1].status, "approved")

    def test_single_registered_reviewer_always_runs_and_counts(self) -> None:
        # ADR 0009 decision 1/4: author identity is not an admission input, so
        # no reviewer is skipped for being the author and none is abstained.
        now = datetime(2026, 1, 1, tzinfo=UTC)
        callback = RecordingCallback()
        adapter = FakeReviewerAdapter({"a": {"verdict": APPROVE}})
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(spec("a")),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=callback,
                now=now,
            )

        self.assertTrue(session.ok)
        self.assertTrue(session.complete)
        self.assertEqual(adapter.calls, [("a", HEAD)])
        self.assertEqual([draft.reviewer.seat for draft in callback.drafts], ["a"])
        self.assertEqual(session.outcomes[0].status, "approved")
        self.assertEqual(session.counted_seats, ("a",))
        self.assertEqual(session.counted_principals, ("agent:a",))
        self.assertEqual(session.reasons, ())
        # The review session has no notion of an author at all.
        self.assertFalse(hasattr(session, "author"))
        self.assertNotIn("author", session.attestations[0])

    def test_two_reviewers_with_distinct_principal_and_seat_both_attest(self) -> None:
        # Distinct principal+seat is the retained independence rule: both
        # reviewers run and both receive an attestation.
        now = datetime(2026, 1, 1, tzinfo=UTC)
        callback = RecordingCallback()
        adapter = FakeReviewerAdapter(
            {"a": {"verdict": APPROVE}, "b": {"verdict": APPROVE}}
        )
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(spec("a"), spec("b")),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=callback,
                now=now,
            )

        self.assertTrue(session.ok)
        self.assertTrue(session.complete)
        self.assertEqual(len(session.attestations), 2)
        self.assertEqual([o.seat for o in session.outcomes], ["a", "b"])
        self.assertEqual([o.principal for o in session.outcomes], ["agent:a", "agent:b"])
        self.assertEqual(session.counted_seats, ("a", "b"))
        self.assertTrue(all(o.counted for o in session.outcomes))
        self.assertEqual(session.reasons, ())

    def test_duplicate_principal_is_still_rejected(self) -> None:
        # Retained rule (ADR 0009 decision 2): independence is among reviewers.
        # Duplicate-principal is rejected twice over: the config layer refuses
        # it outright, and evaluate_independence (which orchestrate_review uses
        # to gate attestations) reports it for any accepted seat.
        twin = spec(
            "b",
            principal="agent:a",
            vendor="x-vendor",
            model_family="x-model",
            framework="x-framework",
            context="x-context",
        )
        with self.assertRaises(ReviewerConfigError) as caught:
            config(spec("a"), twin)
        self.assertIn("duplicate reviewer principal", str(caught.exception))

        result = evaluate_independence(twin, accepted=(spec("a"),))
        self.assertFalse(result.independent)
        self.assertEqual(result.reasons, ("DUPLICATE_PRINCIPAL: agent:a",))


    def test_unknown_claims_run_but_never_count(self) -> None:
        callback = RecordingCallback()
        adapter = FakeReviewerAdapter({"a": {"verdict": APPROVE}})
        unknown = spec("a", vendor=None, model_family=None, framework=None, context=None)
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(unknown),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=callback,
            )

        self.assertFalse(session.ok)
        self.assertFalse(session.complete)
        self.assertEqual(adapter.calls, [("a", HEAD)])
        self.assertEqual(callback.drafts, [])
        self.assertEqual(session.attestations, ())
        self.assertEqual(session.outcomes[0].status, "abstained")
        self.assertIn(REASON_UNKNOWN_CLAIMS, session.reasons[0])

    def test_shared_dimension_blocks_the_second_attestation(self) -> None:
        callback = RecordingCallback()
        adapter = FakeReviewerAdapter(
            {"a": {"verdict": APPROVE}, "b": {"verdict": APPROVE}}
        )
        first = spec("a")
        second = spec("b", context="a-context")
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(first, second),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=callback,
            )

        self.assertFalse(session.ok)
        self.assertEqual(session.counted_seats, ("a",))
        self.assertEqual(len(callback.drafts), 1)
        self.assertEqual(session.outcomes[1].status, "abstained")
        self.assertTrue(any("context" in reason for reason in session.reasons))

    def test_unsigned_or_failed_callback_is_an_error(self) -> None:
        for callback, expected in (
            (RecordingCallback({}), REASON_CALLBACK_FAILED),
            (lambda draft: {"not": "signed"}, REASON_CALLBACK_FAILED),
        ):
            with self.subTest(callback=callback):
                adapter = FakeReviewerAdapter({"a": {"verdict": APPROVE}})
                with tempfile.TemporaryDirectory() as tmp:
                    session = orchestrate_review(
                        config=config(spec("a")),
                        request=request(tmp),
                        adapter=adapter,
                        attestation_callback=callback,
                    )
                self.assertFalse(session.ok)
                self.assertEqual(session.outcomes[0].status, "error")
                self.assertTrue(any(expected in reason for reason in session.reasons))

    def test_callback_exception_does_not_leak_its_message(self) -> None:
        def broken(draft: Any) -> dict[str, Any]:
            raise RuntimeError("PRIVATE-KEY-MATERIAL")

        adapter = FakeReviewerAdapter({"a": {"verdict": APPROVE}})
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(spec("a")),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=broken,
            )
        self.assertFalse(session.ok)
        self.assertNotIn("PRIVATE-KEY-MATERIAL", " ".join(session.reasons))
        self.assertIn("RuntimeError", session.outcomes[0].reasons)

    def test_dsse_envelope_is_accepted_and_can_be_verified(self) -> None:
        def signer(payload: bytes) -> tuple[str, bytes]:
            return "kid", b"test-signature"

        def callback(draft: Any) -> dict[str, Any]:
            return {"envelope": dsse.create_envelope(dict(draft.statement), signer)}

        seen: list[dict[str, Any]] = []

        def verifier(document: dict[str, Any]) -> bool:
            seen.append(document)
            return True

        adapter = FakeReviewerAdapter({"a": {"verdict": APPROVE}})
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(spec("a")),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=callback,
                attestation_verifier=verifier,
            )
        self.assertTrue(session.ok)
        self.assertEqual(len(seen), 1)
        self.assertIn("envelope", session.attestations[0])

    def test_verifier_failure_is_an_error(self) -> None:
        callback = RecordingCallback()
        adapter = FakeReviewerAdapter({"a": {"verdict": APPROVE}})
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(spec("a")),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=callback,
                attestation_verifier=lambda document: False,
            )
        self.assertFalse(session.ok)
        self.assertEqual(session.attestations, ())
        self.assertEqual(session.outcomes[0].status, "error")

    def test_selection_is_deterministic_and_rejects_duplicates(self) -> None:
        callback = RecordingCallback()
        adapter = FakeReviewerAdapter(
            {"a": {"verdict": APPROVE}, "b": {"verdict": APPROVE}}
        )
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(spec("b"), spec("a")),
                request=request(tmp),
                adapter=adapter,
                attestation_callback=callback,
                seats=("b", "a"),
            )
        self.assertEqual(session.counted_seats, ("a", "b"))
        with self.assertRaises(ReviewerConfigError):
            with tempfile.TemporaryDirectory() as tmp:
                orchestrate_review(
                    config=config(spec("a"), spec("b")),
                    request=request(tmp),
                    adapter=adapter,
                    attestation_callback=callback,
                    seats=("a", "a"),
                )

    def test_unknown_seat_and_empty_selection_raise(self) -> None:
        callback = RecordingCallback()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ReviewerConfigError):
                orchestrate_review(
                    config=config(spec("a")),
                    request=request(tmp),
                    adapter=FakeReviewerAdapter({"a": {"verdict": APPROVE}}),
                    attestation_callback=callback,
                    seats=("missing",),
                )
            with self.assertRaises(ReviewerError):
                orchestrate_review(
                    config=ReviewersConfig(()),
                    request=request(tmp),
                    adapter=FakeReviewerAdapter({}),
                    attestation_callback=callback,
                )

    def test_adapter_error_is_contained(self) -> None:
        class BrokenAdapter:
            def run(self, *, reviewer: ReviewerSpec, request: ReviewRequest) -> ReviewerOutput:
                raise ReviewerExecutionError("adapter exploded")

        callback = RecordingCallback()
        with tempfile.TemporaryDirectory() as tmp:
            session = orchestrate_review(
                config=config(spec("a")),
                request=request(tmp),
                adapter=BrokenAdapter(),
                attestation_callback=callback,
            )
        self.assertFalse(session.ok)
        self.assertFalse(session.complete)
        self.assertEqual(session.outcomes[0].status, "error")
        self.assertEqual(callback.drafts, [])


class FakeAdapterTests(unittest.TestCase):
    def test_fake_adapter_returns_preset_output_and_records_calls(self) -> None:
        output = ReviewerOutput(APPROVE, (Finding("r", "note", "m"),))
        adapter = FakeReviewerAdapter({"a": output})
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIs(adapter.run(reviewer=spec("a"), request=request(tmp)), output)
        self.assertEqual(adapter.calls, [("a", HEAD)])

    def test_fake_adapter_can_key_by_principal(self) -> None:
        adapter = FakeReviewerAdapter({"agent:a": {"verdict": REJECT}})
        with tempfile.TemporaryDirectory() as tmp:
            output = adapter.run(reviewer=spec("a"), request=request(tmp))
        self.assertEqual(output.verdict, REJECT)

    def test_fake_adapter_without_output_fails(self) -> None:
        adapter = FakeReviewerAdapter({})
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ReviewerExecutionError):
                adapter.run(reviewer=spec("a"), request=request(tmp))


if __name__ == "__main__":
    unittest.main()