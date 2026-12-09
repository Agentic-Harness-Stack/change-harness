from __future__ import annotations

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

from change_harness.evidence.junit import (
    JunitError,
    JunitParseError,
    build_junit,
    build_junit_bytes,
    parse_junit,
)

RESULTS = [
    {"id": "pkg.SampleTests.alpha", "status": "passed", "duration": 0.125},
    {
        "id": "pkg.SampleTests.beta",
        "status": "failed",
        "duration": 1.5,
        "message": "expected 1\nactual 2",
    },
    {
        "id": "pkg.SampleTests.gamma",
        "status": "error",
        "duration": 0.0,
        "message": "boom",
    },
    {
        "id": "pkg.SampleTests.delta",
        "status": "skipped",
        "duration": 0.0,
        "message": "not today",
    },
]


def write_xml(directory: str, text: str) -> Path:
    path = Path(directory) / "junit.xml"
    path.write_text(text, encoding="utf-8")
    return path


class BuildAndParseTests(unittest.TestCase):
    def test_valid_roundtrip_preserves_cases_and_counters(self) -> None:
        xml = build_junit(RESULTS)
        with tempfile.TemporaryDirectory() as tmp:
            report = parse_junit(write_xml(tmp, xml))

        self.assertEqual(report["tests"], 4)
        self.assertEqual(report["total_count"], 4)
        self.assertEqual(report["failures"], 1)
        self.assertEqual(report["errors"], 1)
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(report.tests, 4)
        self.assertEqual(report.testcases, report.results)
        self.assertEqual(report.cases, report.results)

        by_id = {case["id"]: case for case in report["testcases"]}
        self.assertEqual(set(by_id), {case["id"] for case in RESULTS})
        self.assertEqual(by_id["pkg.SampleTests.alpha"]["status"], "passed")
        self.assertEqual(by_id["pkg.SampleTests.beta"]["status"], "failed")
        self.assertEqual(by_id["pkg.SampleTests.gamma"]["status"], "error")
        self.assertEqual(by_id["pkg.SampleTests.delta"]["status"], "skipped")
        self.assertEqual(
            by_id["pkg.SampleTests.beta"]["message"], "expected 1\nactual 2"
        )
        self.assertEqual(by_id["pkg.SampleTests.beta"]["duration"], 1.5)

    def test_build_parse_build_is_stable(self) -> None:
        xml = build_junit(RESULTS)
        with tempfile.TemporaryDirectory() as tmp:
            report = parse_junit(write_xml(tmp, xml))

        self.assertEqual(build_junit(report), xml)

    def test_deterministic_bytes_regardless_of_input_order(self) -> None:
        forward = build_junit(RESULTS)
        reverse = build_junit(list(reversed(RESULTS)))

        self.assertEqual(forward, reverse)
        self.assertEqual(forward.encode("utf-8"), reverse.encode("utf-8"))
        self.assertTrue(forward.startswith('<?xml version="1.0" encoding="utf-8"?>'))
        self.assertNotIn("\r", forward)

    def test_build_junit_bytes_matches_text_encoding(self) -> None:
        self.assertEqual(
            build_junit_bytes(RESULTS), build_junit(RESULTS).encode("utf-8")
        )

    def test_parse_accepts_xml_text_and_bytes(self) -> None:
        xml = build_junit(RESULTS)
        self.assertEqual(parse_junit(xml)["tests"], 4)
        self.assertEqual(parse_junit(xml.encode("utf-8"))["tests"], 4)

    def test_result_objects_are_supported(self) -> None:
        results = [
            SimpleNamespace(
                id="pkg.ObjTests.one",
                status="passed",
                duration=0.25,
                message="",
            )
        ]
        report = parse_junit(build_junit(results))
        self.assertEqual(report["testcases"][0]["id"], "pkg.ObjTests.one")
        self.assertEqual(report["testcases"][0]["duration"], 0.25)

    def test_empty_results_are_valid_and_deterministic(self) -> None:
        xml = build_junit([])
        report = parse_junit(xml)
        self.assertEqual(report["tests"], 0)
        self.assertEqual(report["testcases"], [])
        self.assertEqual(xml, build_junit([]))


class EscapingTests(unittest.TestCase):
    def test_ids_and_messages_are_xml_escaped(self) -> None:
        test_id = 'test<&>"quoted\' and Ω'
        message = 'expected <tag attr="x">& value</tag>\nsecond & line'
        xml = build_junit(
            [{"id": test_id, "status": "failed", "duration": 0.0, "message": message}]
        )

        self.assertIn("&lt;", xml)
        self.assertIn("&amp;", xml)
        self.assertIn("&quot;", xml)
        self.assertNotIn("<tag", xml)

        report = parse_junit(xml)
        case = report["testcases"][0]
        self.assertEqual(case["id"], test_id)
        self.assertEqual(case["message"], message)


class StatusTests(unittest.TestCase):
    def test_failure_error_and_skipped_elements(self) -> None:
        xml = build_junit(RESULTS)
        root = ET.fromstring(xml)
        suite = root.find("testsuite")
        self.assertIsNotNone(suite)
        assert suite is not None
        self.assertEqual(suite.get("tests"), "4")
        self.assertEqual(suite.get("failures"), "1")
        self.assertEqual(suite.get("errors"), "1")
        self.assertEqual(suite.get("skipped"), "1")

        by_name = {case.get("name"): case for case in suite.findall("testcase")}
        self.assertIsNone(by_name["pkg.SampleTests.alpha"].find("failure"))
        self.assertIsNone(by_name["pkg.SampleTests.alpha"].find("error"))
        self.assertIsNone(by_name["pkg.SampleTests.alpha"].find("skipped"))

        failure = by_name["pkg.SampleTests.beta"].find("failure")
        self.assertIsNotNone(failure)
        assert failure is not None
        self.assertEqual(failure.get("message"), "expected 1\nactual 2")

        error = by_name["pkg.SampleTests.gamma"].find("error")
        self.assertIsNotNone(error)
        assert error is not None
        self.assertEqual(error.get("message"), "boom")

        skipped = by_name["pkg.SampleTests.delta"].find("skipped")
        self.assertIsNotNone(skipped)
        assert skipped is not None
        self.assertEqual(skipped.get("message"), "not today")


SUITE = (
    '<testsuites tests="1" failures="0" errors="0" skipped="0">'
    '<testsuite name="suite" tests="1" failures="0" errors="0" skipped="0">'
    '<testcase classname="pkg.SampleTests" name="pkg.SampleTests.one" time="0.1"/>'
    "</testsuite></testsuites>"
)


class ValidationTests(unittest.TestCase):
    def test_suite_counter_mismatch_is_rejected(self) -> None:
        xml = SUITE.replace('tests="1" failures="0"', 'tests="2" failures="0"', 1)
        with self.assertRaises(JunitError):
            parse_junit(xml)

    def test_root_counter_mismatch_is_rejected(self) -> None:
        xml = SUITE.replace(
            '<testsuites tests="1"', '<testsuites tests="2"', 1
        )
        with self.assertRaises(JunitError):
            parse_junit(xml)

    def test_failure_counter_mismatch_is_rejected(self) -> None:
        xml = SUITE.replace(
            'tests="1" failures="0" errors="0" skipped="0">'
            '<testcase',
            'tests="1" failures="1" errors="0" skipped="0">'
            '<testcase',
            1,
        )
        with self.assertRaises(JunitError):
            parse_junit(xml)

    def test_error_counter_mismatch_is_rejected(self) -> None:
        xml = SUITE.replace(
            'failures="0" errors="0" skipped="0">'
            '<testcase',
            'failures="0" errors="1" skipped="0">'
            '<testcase',
            1,
        )
        with self.assertRaises(JunitError):
            parse_junit(xml)

    def test_skipped_counter_mismatch_is_rejected(self) -> None:
        xml = SUITE.replace(
            'failures="0" errors="0" skipped="0">'
            '<testcase',
            'failures="0" errors="0" skipped="1">'
            '<testcase',
            1,
        )
        with self.assertRaises(JunitError):
            parse_junit(xml)

    def test_duplicate_ids_are_rejected_when_building(self) -> None:
        results = [
            {"id": "pkg.SampleTests.one", "status": "passed", "duration": 0.0},
            {"id": "pkg.SampleTests.one", "status": "skipped", "duration": 0.0},
        ]
        with self.assertRaises(JunitError):
            build_junit(results)

    def test_duplicate_ids_are_rejected_when_parsing(self) -> None:
        xml = (
            '<testsuites tests="2" failures="0" errors="0" skipped="0">'
            '<testsuite name="suite" tests="2" failures="0" errors="0" skipped="0">'
            '<testcase classname="pkg.SampleTests" name="pkg.SampleTests.one"/>'
            '<testcase classname="pkg.SampleTests" name="pkg.SampleTests.one"/>'
            "</testsuite></testsuites>"
        )
        with self.assertRaises(JunitError):
            parse_junit(xml)

    def test_malformed_xml_is_rejected(self) -> None:
        with self.assertRaises(JunitParseError) as raised:
            parse_junit("<testsuites><testsuite></testsuites>")
        self.assertIn("malformed junit xml", str(raised.exception))
        with self.assertRaises(ET.ParseError):
            parse_junit("<testsuites><testsuite></testsuites>")

    def test_unexpected_root_is_rejected(self) -> None:
        with self.assertRaises(JunitError):
            parse_junit("<report/>")

    def test_non_finite_duration_is_rejected_when_building(self) -> None:
        for duration in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(duration=duration):
                with self.assertRaises(JunitError):
                    build_junit(
                        [{"id": "pkg.SampleTests.one", "status": "passed", "duration": duration}]
                    )

    def test_non_finite_duration_is_rejected_when_parsing(self) -> None:
        for raw in ("nan", "inf", "-inf", "Infinity"):
            xml = SUITE.replace('time="0.1"', f'time="{raw}"')
            with self.subTest(raw=raw):
                with self.assertRaises(JunitError):
                    parse_junit(xml)

    def test_negative_duration_is_rejected(self) -> None:
        with self.assertRaises(JunitError):
            build_junit(
                [{"id": "pkg.SampleTests.one", "status": "passed", "duration": -0.1}]
            )
        with self.assertRaises(JunitError):
            parse_junit(SUITE.replace('time="0.1"', 'time="-0.1"'))

    def test_total_count_mismatch_is_rejected(self) -> None:
        with self.assertRaises(JunitError):
            parse_junit(SUITE, total_count=2)
        self.assertEqual(parse_junit(SUITE, total_count=1)["total_count"], 1)
        self.assertEqual(parse_junit(SUITE, expected_total=1)["tests"], 1)

    def test_xml_invalid_control_characters_are_rejected(self) -> None:
        with self.assertRaises(JunitError):
            build_junit(
                [
                    {
                        "id": "pkg.SampleTests.one",
                        "status": "failed",
                        "duration": 0.0,
                        "message": "bad\x00message",
                    }
                ]
            )

    def test_invalid_status_is_rejected(self) -> None:
        with self.assertRaises(JunitError):
            build_junit(
                [{"id": "pkg.SampleTests.one", "status": "unknown", "duration": 0.0}]
            )

    def test_missing_suite_counters_are_treated_as_zero(self) -> None:
        xml = (
            '<testsuites><testsuite name="suite">'
            '<testcase classname="pkg.SampleTests" name="pkg.SampleTests.one"/>'
            "</testsuite></testsuites>"
        )
        with self.assertRaises(JunitError):
            parse_junit(xml)

    def test_root_testsuites_without_counters_is_accepted(self) -> None:
        xml = (
            "<testsuites>"
            '<testsuite name="suite" tests="1" failures="0" errors="0" skipped="0">'
            '<testcase classname="pkg.SampleTests" name="pkg.SampleTests.one"/>'
            "</testsuite></testsuites>"
        )
        report = parse_junit(xml)
        self.assertEqual(report["tests"], 1)

    def test_expected_ids_are_enforced(self) -> None:
        report = parse_junit(SUITE, expected_ids=["pkg.SampleTests.one"])
        self.assertEqual(report["tests"], 1)
        with self.assertRaises(JunitError):
            parse_junit(SUITE, expected_ids=["pkg.SampleTests.other"])

    def test_single_case_mapping_is_supported(self) -> None:
        xml = build_junit(
            {"id": "pkg.SampleTests.one", "status": "passed", "duration": 0.0}
        )
        self.assertEqual(parse_junit(xml)["tests"], 1)


if __name__ == "__main__":
    unittest.main()
