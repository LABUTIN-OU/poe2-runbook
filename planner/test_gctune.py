# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Предел памяти ответов одного состояния (gctune.py, задание 37) — на учебном герое крафта (test_craftdesk.DeskCase):
очистка памяти состояния ответа окна не меняет, меняет только время; предел; памяти craftdesk._DEAR и _KEEP_FIRST — с
пределом; решения шагов модуля пути — в пределе, готовые ответы пути — со своим пределом; путь после очистки — те же
числа.

Запуск: python -X utf8 -m unittest planner.test_gctune"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import gctune  # noqa: E402
import i18n  # noqa: E402
import test_craftcore  # noqa: E402
import test_craftdesk  # noqa: E402
from test_craftdesk import mod_text  # noqa: E402


class GcCase(test_craftdesk.DeskCase):
    def copies(self):
        c = self.cat
        return [test_craftcore.helmet([mod_text(c, 'IncreasedMana7', 85),
                                       mod_text(c, 'GlobalMinionSpellSkillGemLevel2')]),
                test_craftcore.helmet([mod_text(c, 'IncreasedAccuracy5', 135)]),
                test_craftcore.sceptre([mod_text(c, 'LocalIncreasedSpiritPercent6', 52)], 152),
                test_craftcore.LION]

    def window(self, text, ts):
        """Слова окна ответа на копию: ответ окна и ответ каждой строки слота — как их увидит страница."""
        with self.app.cond:
            self.assertTrue(self.app.take_copy(text, ts=ts))
            cp = self.app.view('ru')['copy']
            rows = [(r['slot'], r.get('verdict'), r.get('answer')) for r in cp['rows']]
            got = {'answer': cp.get('answer'), 'rows': rows}
        return json.dumps(i18n.render(got, 'ru', None, plain=True), ensure_ascii=False, sort_keys=True, default=str)


class TrimTest(GcCase):
    def test_answers_same_after_trim(self):
        """Очистка растущих памятей состояния (свои памяти Desk окна, память ядра, подписи) ответа окна не меняет:
        те же копии после неё — те же слова; память состояния после неё — почти пуста."""
        texts = self.copies()
        before = [self.window(t, 100.0 + i) for i, t in enumerate(texts)]
        grown = gctune.size(self.app)
        self.assertGreater(grown, 100)
        gctune.trim(self.app)
        self.assertLess(gctune.size(self.app), grown / 10.0)
        for m in (craftdesk._CHEAP, craftdesk._DEAR, craftdesk._KEEP_FIRST):
            m.clear()                       # и памяти модулей: ответ считается заново целиком
        after = [self.window(t, 200.0 + i) for i, t in enumerate(texts)]
        self.assertEqual(after, before)

    def test_after_copy_by_limit(self):
        """after_copy чистит, только когда растущих записей больше предела; иначе ничего не трогает."""
        self.window(self.copies()[0], 100.0)
        n = gctune.size(self.app)
        self.assertFalse(gctune.after_copy(self.app, limit=n + 1))
        self.assertEqual(gctune.size(self.app), n)
        self.assertTrue(gctune.after_copy(self.app, limit=0))
        self.assertLess(gctune.size(self.app), n)


class SideTest(unittest.TestCase):
    def test_dear_and_keep_first_bounded(self):
        """craftdesk._DEAR и _KEEP_FIRST (по подписи состояния, без своего предела) — не больше SIDE записей."""
        saved = {k: dict(getattr(craftdesk, k)) for k in ('_DEAR', '_KEEP_FIRST')}
        try:
            for k in saved:
                m = getattr(craftdesk, k)
                m.clear()
                m.update({('проба', i): None for i in range(gctune.SIDE + 1)})

            class App:                      # приложения нет: памяти состояния пусты
                cond = __import__('threading').Condition()
                _desks, _grow_mem = {}, (None, {})
            sig = dict(craftcore._SIG)
            self.assertFalse(gctune.after_copy(App(), limit=10 ** 9))
            self.assertEqual((len(craftdesk._DEAR), len(craftdesk._KEEP_FIRST)), (0, 0))
            craftcore._SIG.update(sig)
        finally:
            for k, m in saved.items():
                getattr(craftdesk, k).clear()
                getattr(craftdesk, k).update(m)

    def test_path_memories(self):
        """Решения шагов модуля пути (craftpath._STEP) — в пределе: растут — растёт счёт; очистка их снимает, готовые
        ответы пути (_PATH, свой предел) оставляет; путь, посчитанный заново после очистки, — те же числа (зерно — от
        подписей, решения ядра считаются заново)."""
        case = test_craftcore.CoreCase('setUp')
        case.setUp()
        keep = craftpath.N_MAX
        try:
            craftpath.N_MAX = 32
            craftpath._PATH.clear()
            craftpath._STEP.clear()
            core = case.core()
            key = core.d.keys['body']
            worn = core.d.worn[key]['item']
            bar = core.sure('body', key, worn)[0] or worn
            white = dict(core.d.white_of(worn.get('base_en'), core.d.ilvl), advanced=True)
            app = case.app
            r1 = craftpath.chance(core, 'body', key, white, bar)
            n = len(craftpath._STEP)
            self.assertGreater(n, 0)
            grown = gctune.size(app)
            steps = dict(craftpath._STEP)
            craftpath._STEP.clear()
            self.assertEqual(gctune.size(app), grown - n)      # решения шагов — в счёте предела
            craftpath._STEP.update(steps)
            kept = dict(craftpath._PATH)
            gctune.trim(app)
            self.assertEqual((craftpath._PATH, len(craftpath._STEP)), (kept, 0))
            craftpath._PATH.clear()         # как при своём пределе _PATH: путь считается заново, решения — холодные
            r2 = craftpath.chance(core, 'body', key, white, bar)
            same = ('p', 'n', 'wins', 'luck')
            self.assertEqual({k: r2[k] for k in same}, {k: r1[k] for k in same})
        finally:
            craftpath.N_MAX = keep
            case.tearDown()
            # и отложенные очистки учебного случая (DeskCase.setUp: подмена Desk.falls без Сферы астромантии, памяти):
            # без них подмена оставалась на весь прогон — проверки после этого модуля шли без сферы (задание 6)
            case.doCleanups()


if __name__ == '__main__':
    unittest.main()
