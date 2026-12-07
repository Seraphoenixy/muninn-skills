from __future__ import annotations

import os
import unittest
from datetime import date
from unittest import mock

import _util  # noqa: F401

from web2note.config import default_calendar_folder, ygdria_config  # noqa: E402


class ConfigTests(unittest.TestCase):
    def test_default_calendar_folder_formats_date(self):
        self.assertEqual(
            default_calendar_folder(date(2026, 12, 7)),
            "日历/2026/12 - 十二月/07 - 周一",
        )
        self.assertEqual(
            default_calendar_folder(date(2026, 8, 2)),
            "日历/2026/08 - 八月/02 - 周日",
        )
        self.assertEqual(
            default_calendar_folder(date(2026, 1, 15)),
            "日历/2026/01 - 一月/15 - 周四",
        )

    def test_ygdria_config_uses_calendar_today_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = ygdria_config(config={})
        self.assertEqual(cfg.folder, default_calendar_folder())

    def test_ygdria_config_respects_explicit_folder_and_env(self):
        with mock.patch.dict(os.environ, {"MUNINN_YGDRIA_FOLDER": "自定义/目录"}, clear=True):
            self.assertEqual(ygdria_config(config={}).folder, "自定义/目录")
            self.assertEqual(
                ygdria_config(folder="参数/目录", config={}).folder,
                "参数/目录",
            )


if __name__ == "__main__":
    unittest.main()
