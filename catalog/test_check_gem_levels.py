# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка сроков камней плана (check_gem_levels) идёт до конца на нынешнем виде плана: срок называет сама цель (need).

Запуск: python -m unittest catalog.test_check_gem_levels
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_gem_levels as check  # noqa: E402

PLAN = {
    'version': 2, 'title': 'Проба', 'hero': {'class': 'Sorceress'},
    'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки', 'gates': [{'title': 'Перед боссом', 'goals': ['gem9-nova']}]},
              {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'}],
    'goals': [{'id': 'skill-nova', 'kind': 'skill', 'group': 'Навыки', 'title': 'Кольцо льда (Ice Nova)', 'need': 'riverbank'},
              {'id': 'gem9-nova', 'part': 'level', 'for': 'skill-nova', 'group': 'Камни', 'title': 'Кольцо льда 9', 'need': 'clearfell'},
              {'id': 'gem5-nova', 'part': 'level', 'for': 'skill-nova', 'group': 'Камни', 'title': 'Кольцо льда 5'}],
}


@unittest.skipUnless((HERE / 'data' / 'current.txt').is_file(), 'каталог данных игры не собран')
class MainTest(unittest.TestCase):
    def test_a_plan_is_checked_to_the_end(self):
        """Камень 9 уровня к Клирфеллу — «недостижимо» и «рано»; у камня без срока проверять нечего; прежний список проверок шага срока не называет."""
        said = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'plan.json'
            path.write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')
            with mock.patch.object(sys, 'argv', ['check_gem_levels.py', '--plan', str(path)]), contextlib.redirect_stdout(said):
                self.assertEqual(check.main(), 0)
        notes = said.getvalue().partition('Проверено целей со сроком: ')[2].splitlines()
        self.assertEqual(notes[0], '2 | замечаний: 2')          # само умение и его 9-й уровень
        self.assertIn('НЕДОСТИЖИМО: камень 9 для «Кольцо льда» к шагу «Клирфелл»', notes[1])
        self.assertIn('РАНО ПО УРОВНЮ: камень 9', notes[2])


if __name__ == '__main__':
    unittest.main()
