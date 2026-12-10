from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.review.reviewer_config import (
    INDEPENDENCE_DIMENSIONS,
    ReviewerConfigError,
    ReviewersConfig,
    ReviewerSpec,
    load_reviewers_config,
)

REPO_ROOT = repo_root()
EXAMPLE = REPO_ROOT / "tests" / "fixtures" / "reviewers.example.yaml"


def write_config(tmp: str, text: str) -> Path:
    path = Path(tmp) / "change-harness.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def reviewer_block(**overrides: object) -> str:
    values: dict[str, object] = {
        "seat": "primary_reviewer",
        "principal": "agent:kilo",
        "command": "['python', 'scripts/fake_reviewer.py']",
        "vendor": "kilo",
        "model_family": "kilo-flash",
        "framework": "kilo",
        "context": "review-primary",
    }
    values.update(overrides)
    lines = ["reviewers:", "  -"]
    for key, value in values.items():
        lines.append(f"    {key}: {value}")
    return "\n".join(lines) + "\n"


class ConfigLoadTests(unittest.TestCase):
    def test_example_fixture_loads(self) -> None:
        config = load_reviewers_config(EXAMPLE)

        self.assertEqual(len(config), 2)
        primary = config.for_seat("primary_reviewer")
        self.assertEqual(primary.principal, "agent:kilo")
        self.assertEqual(primary.command, ("python", "scripts/fake_reviewer.py"))
        self.assertEqual(primary.adapter, "kilo")
        docs = config.for_principal("agent:doubao")
        self.assertEqual(docs.command, ("python", "scripts/fake_reviewer.py"))
        self.assertEqual(docs.context, "review-docs")
        self.assertEqual(config.source, str(EXAMPLE))

    def test_reads_only_the_reviewers_block(self) -> None:
        text = (
            "schema: change-harness/config/v0.1\n"
            "notes: |\n"
            "  block scalars outside reviewers are ignored\n"
            "reviewers:\n"
            "  - seat: primary_reviewer\n"
            "    principal: agent:kilo\n"
            "    command: ['python', 'scripts/fake_reviewer.py']\n"
            "    vendor: kilo\n"
            "    model_family: kilo-flash\n"
            "    framework: kilo\n"
            "    context: review-primary\n"
            "tail: {ignored: true}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = load_reviewers_config(write_config(tmp, text))

        self.assertEqual([spec.seat for spec in config], ["primary_reviewer"])
        self.assertEqual(config.reviewers[0].command, ("python", "scripts/fake_reviewer.py"))

    def test_mapping_form_keyed_by_seat(self) -> None:
        text = (
            "reviewers:\n"
            "  docs_reviewer:\n"
            "    principal: agent:doubao\n"
            "    command: [python, scripts/fake_reviewer.py]\n"
            "    vendor: doubao\n"
            "    model_family: doubao-pro\n"
            "    framework: doubao\n"
            "    context: review-docs\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = load_reviewers_config(write_config(tmp, text))

        self.assertEqual(config.for_seat("docs_reviewer").principal, "agent:doubao")
        self.assertEqual(
            config.for_seat("docs_reviewer").command,
            ("python", "scripts/fake_reviewer.py"),
        )

    def test_json_document_is_accepted(self) -> None:
        document = {
            "schema": "change-harness/config/v0.1",
            "reviewers": [
                {
                    "seat": "primary_reviewer",
                    "principal": "agent:kilo",
                    "command": ["python", "scripts/fake_reviewer.py"],
                    "vendor": "kilo",
                    "model_family": "kilo-flash",
                    "framework": "kilo",
                    "context": "review-primary",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            config = load_reviewers_config(
                write_config(tmp, json.dumps(document, indent=2))
            )

        self.assertEqual(len(config), 1)

    def test_comments_quotes_and_inline_values(self) -> None:
        text = (
            "reviewers:\n"
            "  - seat: 'primary_reviewer'  # the seat\n"
            "    principal: \"agent:kilo\"\n"
            "    command: ['python', 'scripts/fake_reviewer.py']\n"
            "    vendor: kilo\n"
            "    model_family: kilo-flash\n"
            "    framework: kilo\n"
            "    context: \"review # primary\"\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = load_reviewers_config(write_config(tmp, text))

        self.assertEqual(config.reviewers[0].seat, "primary_reviewer")
        self.assertEqual(config.reviewers[0].context, "review # primary")

    def test_unknown_claims_remain_unknown(self) -> None:
        text = reviewer_block(vendor="null", context="null")
        with tempfile.TemporaryDirectory() as tmp:
            config = load_reviewers_config(write_config(tmp, text))

        spec = config.reviewers[0]
        self.assertIsNone(spec.vendor)
        self.assertIsNone(spec.context)
        self.assertEqual(
            spec.unknown_dimensions(),
            ("vendor", "context"),
        )
        self.assertFalse(spec.independent_claims_known)

    def test_model_alias_populates_model_family(self) -> None:
        text = reviewer_block(model="kilo-alias")
        text = text.replace("    model: kilo-alias\n", "    model: kilo-alias\n")
        text = text.replace("    model_family: kilo-flash\n", "")
        with tempfile.TemporaryDirectory() as tmp:
            config = load_reviewers_config(write_config(tmp, text))

        self.assertEqual(config.reviewers[0].model_family, "kilo-alias")

    def test_string_command_uses_shell_style_split(self) -> None:
        text = reviewer_block(command="'python scripts/fake_reviewer.py --flag'")
        with tempfile.TemporaryDirectory() as tmp:
            config = load_reviewers_config(write_config(tmp, text))

        self.assertEqual(
            config.reviewers[0].command,
            ("python", "scripts/fake_reviewer.py", "--flag"),
        )


class ConfigValidationTests(unittest.TestCase):
    def test_rejects_missing_reviewers_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ReviewerConfigError):
                load_reviewers_config(write_config(tmp, "schema: change-harness/config/v0.1\n"))

    def test_rejects_empty_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ReviewerConfigError):
                load_reviewers_config(write_config(tmp, "   \n"))

    def test_rejects_duplicate_seat(self) -> None:
        text = (
            "reviewers:\n"
            "  - seat: same\n    principal: agent:a\n    command: [python, x.py]\n"
            "  - seat: same\n    principal: agent:b\n    command: [python, x.py]\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ReviewerConfigError, "duplicate reviewer seat"):
                load_reviewers_config(write_config(tmp, text))

    def test_rejects_duplicate_principal(self) -> None:
        text = (
            "reviewers:\n"
            "  - seat: a\n    principal: agent:same\n    command: [python, x.py]\n"
            "  - seat: b\n    principal: agent:same\n    command: [python, x.py]\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(
                ReviewerConfigError, "duplicate reviewer principal"
            ):
                load_reviewers_config(write_config(tmp, text))

    def test_rejects_missing_or_empty_command(self) -> None:
        for command in ("", "[]", "null"):
            with self.subTest(command=command):
                text = reviewer_block(command=command)
                with tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaises(ReviewerConfigError):
                        load_reviewers_config(write_config(tmp, text))

    def test_rejects_tab_indentation_duplicate_keys_and_anchors(self) -> None:
        cases = {
            "tab": "reviewers:\n\t- seat: a\n",
            "duplicate": "reviewers:\n  - seat: a\n    seat: b\n    principal: p\n    command: [x]\n",
            "anchor": "reviewers: &seats\n  - seat: a\n",
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaises(ReviewerConfigError):
                        load_reviewers_config(write_config(tmp, text))

    def test_rejects_seat_mismatch_in_mapping_form(self) -> None:
        text = (
            "reviewers:\n"
            "  docs_reviewer:\n"
            "    seat: primary_reviewer\n"
            "    principal: agent:a\n"
            "    command: [python, x.py]\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ReviewerConfigError):
                load_reviewers_config(write_config(tmp, text))

    def test_unknown_seat_and_principal_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = load_reviewers_config(write_config(tmp, reviewer_block()))
        with self.assertRaises(ReviewerConfigError):
            config.for_seat("missing")
        with self.assertRaises(ReviewerConfigError):
            config.for_principal("agent:missing")

    def test_reviewer_spec_validates_dimensions_and_text(self) -> None:
        with self.assertRaises(ReviewerConfigError):
            ReviewerSpec("", "p", ("x",))
        with self.assertRaises(ReviewerConfigError):
            ReviewerSpec("s", "p", ())
        with self.assertRaises(ReviewerConfigError):
            ReviewerSpec("s", "p", ("x",)).claim("unknown")
        spec = ReviewerSpec("s", "p", ("x",), vendor="v")
        self.assertEqual(spec.claim("vendor"), "v")
        self.assertEqual(set(spec.claims()), set(INDEPENDENCE_DIMENSIONS))


class ReviewersConfigTests(unittest.TestCase):
    def test_requires_reviewer_specs(self) -> None:
        with self.assertRaises(ReviewerConfigError):
            ReviewersConfig((object(),))  # type: ignore[arg-type]

    def test_from_mapping_accepts_a_list(self) -> None:
        config = ReviewersConfig.from_mapping(
            {
                "reviewers": [
                    {
                        "seat": "a",
                        "principal": "agent:a",
                        "command": ["python", "x.py"],
                    }
                ]
            }
        )
        self.assertEqual(len(config), 1)


if __name__ == "__main__":
    unittest.main()