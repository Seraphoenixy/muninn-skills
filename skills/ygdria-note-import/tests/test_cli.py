from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _util import SKILL_DIR

CLI = SKILL_DIR / "scripts" / "cli.py"
FIXTURE = SKILL_DIR / "tests" / "fixtures" / "sample_article.html"
URL = "https://example.com/test"


def run_cli(*args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=60,
    )


def extract(temp: Path) -> tuple[Path, dict]:
    bundle = temp / "sections.json"
    process = run_cli(
        URL, "--html-file", str(FIXTURE), "--extract", "--output", str(bundle)
    )
    if process.returncode != 0:
        raise AssertionError(process.stderr)
    return bundle, json.loads(bundle.read_text(encoding="utf-8"))


def write_translations(
    bundle: dict, path: Path, *, title: str | None = None, sections: list[dict] | None = None
) -> Path:
    payload = {
        "title": title if title is not None else bundle["title"],
        "sections": sections
        if sections is not None
        else [
            {"index": item["index"], "markdown": item["markdown"]}
            for item in bundle["sections"]
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


class CliTests(unittest.TestCase):
    def test_extract_writes_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bundle_path, bundle = extract(Path(temp))
            summary = json.loads(
                run_cli(
                    URL,
                    "--html-file",
                    str(FIXTURE),
                    "--extract",
                    "--output",
                    str(bundle_path),
                ).stdout
            )
            self.assertEqual(summary["title"], "Test Article")
            self.assertEqual(summary["url"], URL)
            self.assertEqual(summary["sections"], len(bundle["sections"]))
            self.assertEqual(bundle["bundle_version"], 1)
            self.assertEqual(bundle["canonical_url"], URL)
            self.assertEqual(bundle["author"], "Alice")
            self.assertIn("ssh-keygen", bundle["markdown"])
            self.assertEqual(
                [item["index"] for item in bundle["sections"]],
                list(range(len(bundle["sections"]))),
            )

    def test_dry_run_with_translations(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            bundle_path, bundle = extract(directory)
            translations = write_translations(bundle, directory / "translations.json")
            draft = directory / "draft.md"

            process = run_cli(
                "--bundle",
                str(bundle_path),
                "--translations",
                str(translations),
                "--dry-run",
                "--output",
                str(draft),
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            summary = json.loads(process.stdout)
            self.assertEqual(summary["title"], "Test Article")
            self.assertTrue(summary["gates"]["passed"], summary["gates"])

            content = draft.read_text(encoding="utf-8")
            self.assertTrue(content.startswith("> 原文：<https://example.com/test>"))
            self.assertIn("## First section", content)
            self.assertNotIn("# Test Article", content)
            self.assertIn("ssh-keygen", content)

    def test_translation_count_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            bundle_path, bundle = extract(directory)
            translations = write_translations(
                bundle,
                directory / "translations.json",
                sections=[
                    {"index": item["index"], "markdown": item["markdown"]}
                    for item in bundle["sections"][:-1]
                ],
            )
            process = run_cli(
                "--bundle",
                str(bundle_path),
                "--translations",
                str(translations),
                "--dry-run",
            )
            self.assertEqual(process.returncode, 4)
            self.assertIn("译文段数与分段包不一致", process.stderr)

    def test_gate_failure_blocks_output(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            bundle_path, bundle = extract(directory)
            sections = []
            for item in bundle["sections"]:
                markdown = item["markdown"].replace("## First section", "First section")
                sections.append({"index": item["index"], "markdown": markdown})
            translations = write_translations(
                bundle, directory / "translations.json", sections=sections
            )
            process = run_cli(
                "--bundle",
                str(bundle_path),
                "--translations",
                str(translations),
                "--dry-run",
            )
            self.assertEqual(process.returncode, 4)
            self.assertIn("标题数量不一致", process.stderr)

    def test_bundle_requires_translations(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bundle_path, _ = extract(Path(temp))
            process = run_cli("--bundle", str(bundle_path), "--dry-run")
            self.assertEqual(process.returncode, 2)
            self.assertIn("未提供译文", process.stderr)

    def test_url_must_match_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            bundle_path, bundle = extract(directory)
            translations = write_translations(bundle, directory / "translations.json")
            process = run_cli(
                "https://example.com/other",
                "--bundle",
                str(bundle_path),
                "--translations",
                str(translations),
                "--dry-run",
            )
            self.assertEqual(process.returncode, 2)
            self.assertIn("与分段包不一致", process.stderr)

    def test_chinese_article_direct_dry_run_skips_translation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            html_file = directory / "zh.html"
            html_file.write_text(
                """<!doctype html>
<html lang="zh-CN">
<head><title>中文测试文章</title></head>
<body>
  <article>
    <h1>中文测试文章</h1>
    <p>这是一篇用于离线测试的中文技术文章，用来验证中文页面在不提供译文文件时可以直接完成正文抽取、格式清理与笔记生成。正文需要包含足够多的汉字内容，以符合正文长度校验并触发中文语言识别。</p>
    <h2>第一节</h2>
    <p>这里包含足够长度的中文正文内容，确保不会触发正文过短校验，同时也不会被错误识别为英文文章或打上翻译标签。本段继续补充若干说明文字，用来验证分段、清理与直接导入流程在离线测试下稳定通过，并确认所有章节标题与段落格式均被完整保留。</p>
  </article>
</body>
</html>
""",
                encoding="utf-8",
            )
            bundle_path = directory / "zh-sections.json"
            extract_proc = run_cli(
                "https://example.com/zh",
                "--html-file",
                str(html_file),
                "--extract",
                "--output",
                str(bundle_path),
            )
            self.assertEqual(extract_proc.returncode, 0, extract_proc.stderr)
            extract_summary = json.loads(extract_proc.stdout)
            self.assertEqual(extract_summary["language"], "zh")

            draft = directory / "zh-draft.md"
            dry_proc = run_cli(
                "--bundle",
                str(bundle_path),
                "--dry-run",
                "--output",
                str(draft),
            )
            self.assertEqual(dry_proc.returncode, 0, dry_proc.stderr)
            dry_summary = json.loads(dry_proc.stdout)
            self.assertEqual(dry_summary["title"], "中文测试文章")
            self.assertEqual(dry_summary["tags"], ["网页文章"])
            self.assertTrue(dry_summary["gates"]["passed"], dry_summary["gates"])
            content = draft.read_text(encoding="utf-8")
            self.assertIn("## 第一节", content)
            self.assertNotIn("# 中文测试文章", content)


if __name__ == "__main__":
    unittest.main()
