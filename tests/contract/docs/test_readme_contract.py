from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import re
import unittest
from pathlib import Path

REPO = repo_root()
README = REPO / "README.md"
README_ZH = REPO / "README.zh-CN.md"

# The section names follow the positioning rewrite (#761): ``What you get``
# became ``Capabilities``, ``Compare`` became ``How it fits with other tools``,
# ``Community`` became ``Community and contributing``, and the standalone
# ``Status`` section folded into the above-the-fold ``Pre-release · target
# state`` marker plus the ``program-status`` badge. The information those
# sections used to carry is still asserted by
# ``test_target_state_marker_above_fold`` and ``test_day_one_scope_is_explicit``;
# only the heading wording moved.
EN_SECTIONS = [
    "Why it is needed",
    "How it works",
    "Quickstart",
    "Capabilities",
    "How it fits with other tools",
    "Trust model",
    "Documentation",
    "Community and contributing",
    "License",
]

ZH_SECTIONS = [
    "为什么需要",
    "如何工作",
    "快速开始",
    "核心能力",
    "与其他方案的关系",
    "信任模型",
    "文档",
    "社区与贡献",
    "许可",
]

STALE_PHRASES = [
    "today (v0.1 preview)",
]

REQUIRED_EN = [
    "merge gate",
    "change control plane",
    "github",
    "gitlab",
    "gerrit",
    "managed",
    "day one",
    "permit",
    "ledger",
    "adjudicator",
    "merger",
    "c0",
]

REQUIRED_ZH = [
    "合并门禁",
    "控制平面",
    "github",
    "gitlab",
    "gerrit",
    "托管",
    "首日",
    "许可",
    "账本",
    "adjudicator",
    "merger",
    "c0",
]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def h2_sections(text: str) -> list[str]:
    return [match.strip() for match in re.findall(r"^## (.+)$", text, re.M)]


def headings(text: str) -> list[str]:
    return [match.strip() for match in re.findall(r"^#{1,6} (.+)$", text, re.M)]


def slug(heading: str) -> str:
    text = re.sub(r"<[^>]+>", "", heading.strip().lower())
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"\s+", "-", text)


def relative_links(text: str) -> list[str]:
    links = re.findall(r"(?<!!)\[[^\]]*\]\(([^)]+)\)", text)
    return [
        link
        for link in links
        if not link.startswith(("http://", "https://", "mailto:", "#"))
    ]


def anchor_links(text: str) -> list[str]:
    return re.findall(r"\]\(#([^)]+)\)", text)


def image_sources(text: str) -> list[str]:
    sources = re.findall(r'<img[^>]*\bsrc="([^"]+)"', text)
    sources += re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
    return [
        source
        for source in sources
        if not source.startswith(("http://", "https://", "data:"))
    ]


class ReadmeContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.en = read(README)
        self.zh = read(README_ZH)

    def test_bilingual_h2_parity(self) -> None:
        self.assertEqual(EN_SECTIONS, h2_sections(self.en))
        self.assertEqual(ZH_SECTIONS, h2_sections(self.zh))

    def test_relative_links_resolve(self) -> None:
        missing = []
        for name, text in (("README.md", self.en), ("README.zh-CN.md", self.zh)):
            for link in relative_links(text):
                target = link.split("#", 1)[0].split("?", 1)[0]
                if not target or target.startswith("/"):
                    continue
                if not (REPO / target).exists():
                    missing.append(f"{name}: {link}")
        self.assertEqual([], missing)

    def test_anchor_links_resolve(self) -> None:
        missing = []
        for name, text in (("README.md", self.en), ("README.zh-CN.md", self.zh)):
            anchors = {slug(heading) for heading in headings(text)}
            for anchor in anchor_links(text):
                if anchor not in anchors:
                    missing.append(f"{name}: #{anchor}")
        self.assertEqual([], missing)

    def test_images_resolve(self) -> None:
        missing = []
        for name, text in (("README.md", self.en), ("README.zh-CN.md", self.zh)):
            for source in image_sources(text):
                target = source.split("#", 1)[0].split("?", 1)[0]
                if target and not (REPO / target).exists():
                    missing.append(f"{name}: {source}")
        self.assertEqual([], missing)

    def test_code_fences_balanced(self) -> None:
        for name, text in (("README.md", self.en), ("README.zh-CN.md", self.zh)):
            self.assertEqual(0, text.count("```") % 2, name)

    def test_target_state_marker_above_fold(self) -> None:
        en_top = "\n".join(self.en.splitlines()[:25]).lower()
        zh_top = "\n".join(self.zh.splitlines()[:25])
        self.assertIn("pre-release · target state", en_top)
        self.assertIn("预发布 · 目标态", zh_top)

    def test_no_old_today_table(self) -> None:
        lowered = (self.en + "\n" + self.zh).lower()
        present = [phrase for phrase in STALE_PHRASES if phrase in lowered]
        self.assertEqual([], present)

    def test_day_one_scope_is_explicit(self) -> None:
        en = self.en.lower()
        zh = self.zh.lower()
        for term in ("github", "gitlab", "gerrit", "managed"):
            self.assertIn(term, en, term)
        for term in ("github", "gitlab", "gerrit", "托管", "首日"):
            self.assertIn(term, zh, term)
        self.assertGreaterEqual(en.count("day one"), 2)
        self.assertGreaterEqual(zh.count("首日"), 2)
        self.assertIn("launch scope", en)
        self.assertIn("发布范围", zh)

    def test_audience_and_comparison_scope_present(self) -> None:
        en = re.sub(r"\s+", " ", self.en.lower())
        zh = re.sub(r"\s+", " ", self.zh).lower()
        self.assertIn("platform, devex, and security teams", en)
        self.assertIn("平台、devex 和安全团队", zh)
        self.assertIn("native/default capability", en)
        self.assertIn("原生/默认能力", zh)

    def test_core_contract_terms_present(self) -> None:
        en = self.en.lower()
        zh = self.zh
        for term in REQUIRED_EN:
            self.assertIn(term, en, term)
        for term in REQUIRED_ZH:
            self.assertIn(term.lower(), zh.lower(), term)
        self.assertRegex(en, r"r0[–-]r3")
        self.assertRegex(zh.lower(), r"r0[–-]r3")

    def test_status_and_launch_gates_links_present(self) -> None:
        for name, text in (("README.md", self.en), ("README.zh-CN.md", self.zh)):
            self.assertIn("docs/program-status.md", text, name)
            self.assertIn("docs/operations/gate/launch-gates.md", text, name)

    def test_language_switch_present(self) -> None:
        self.assertIn("README.zh-CN.md", self.en)
        self.assertIn("README.md", self.zh)


if __name__ == "__main__":
    unittest.main()
