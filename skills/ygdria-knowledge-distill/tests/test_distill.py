from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import cli  # noqa: E402


SAMPLE_NOTE = """
> 来源类型：播客精要
> 原文链接：<https://example.com/podcast>
> 对应译文笔记：noteId `11111111-2222-3333-4444-555555555555`

## 核心判断与趋势结论

- **角色转变**：工程团队的重心由手写代码转向问题定义、架构权衡与多智能体协同（`[03:31]`）。

## 关键实践与一线案例

- **长循环验证**：明确目标与工具集后，智能体可持续运行多轮验证并收敛结果（`[17:06]`）。
- **风险与安全**：自主漏洞挖掘提升了修复压力，同时高阶模型对提示词注入的抵抗力增强（`[44:17]`）。

## 时间线与主题索引

| 时间戳 | 主题 | 核心内容摘要 |
| --- | --- | --- |
| `03:31` | 角色转变 | 手写代码比例下降，工程判断权重上升 |
| `44:17` | 安全防线 | 漏洞挖掘自动化与防御应对 |
""".strip()


class DistillTests(unittest.TestCase):
    def test_build_tags_and_calendar_folder(self) -> None:
        self.assertEqual(
            cli.build_tags("podcast", "AI工程, 播客精要, Simon Willison"),
            ["知识笔记", "播客精要", "AI工程", "Simon Willison"],
        )
        self.assertEqual(
            cli.default_calendar_folder(date(2026, 12, 8)),
            "日历/2026/12 - 十二月/08 - 周二",
        )

    def test_validate_knowledge_note_rejects_escapes_and_missing_sections(self) -> None:
        failures, _ = cli.validate_knowledge_note("有效标题", SAMPLE_NOTE)
        self.assertEqual(failures, [])

        bad = "> 来源类型：技术文章\n\n## 仅一个标题\n\n包含残留转义 0\\:00 与 Three\\.js。"
        bad_failures, _ = cli.validate_knowledge_note("<待定标题>", bad)
        self.assertTrue(any("占位符" in f for f in bad_failures))
        self.assertTrue(any("过短" in f for f in bad_failures))
        self.assertTrue(any("二级标题不足" in f for f in bad_failures))
        self.assertTrue(any("反斜杠转义" in f for f in bad_failures))

    def test_validate_allows_note_without_provenance_anchors(self) -> None:
        clean_no_anchor = "\n\n".join([
            "> 原文：<https://example.com/talk>",
            "## 核心判断与趋势结论",
            "手写代码比重下降，工程师职责转向问题定义、架构权衡与系统安全边界。" * 3,
            "## 关键实践与一线案例",
            "通过明确目标与工具循环，智能体可持续执行多轮测试与数值调优并收敛结果。" * 3,
            "## 可复用启发与适用边界",
            "面对长循环产物与自动漏洞挖掘浪潮，仍需工程经验审校关键决策。" * 2,
        ])
        failures, _ = cli.validate_knowledge_note("纯结构化知识笔记", clean_no_anchor)
        self.assertEqual(failures, [])

    def test_inject_provenance_and_dry_run_cli(self) -> None:
        raw_body = "\n".join([
            "## 核心命题",
            "本文总结构建自主编码智能体的核心架构决策与工具设计原则。" * 4,
            "## 架构与设计决策",
            "采用极简工具集配合明确的状态反馈循环，避免过度封装。" * 4,
            "## 适用边界与开放问题",
            "在复杂多模块重构场景下仍需人工审查关键架构边界。" * 3,
        ])
        with tempfile.TemporaryDirectory() as tmp:
            md_path = Path(tmp) / "note.md"
            md_path.write_text(raw_body, encoding="utf-8")

            from io import StringIO
            from contextlib import redirect_stdout

            buf = StringIO()
            with redirect_stdout(buf):
                rc = cli.main([
                    "publish",
                    "--input", str(md_path),
                    "--title", "用 Pi 构建 Pi",
                    "--kind", "article",
                    "--tags", "AI智能体,Pi",
                    "--source-url", "https://example.com/pi",
                    "--dry-run",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["action"], "dry-run")
            self.assertTrue(payload["gates"]["passed"])
            self.assertEqual(payload["tags"], ["知识笔记", "技术文章", "AI智能体", "Pi"])


if __name__ == "__main__":
    unittest.main()
