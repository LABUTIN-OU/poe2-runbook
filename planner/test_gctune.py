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
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import gctune  # noqa: E402
import heromodel  # noqa: E402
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
        gctune.shed(self.app, 0)
        self.assertLess(gctune.size(self.app), grown / 10.0)
        for m in (craftdesk._CHEAP, craftdesk._DEAR, craftdesk._KEEP_FIRST):
            m.clear()                       # и памяти модулей: ответ считается заново целиком
        after = [self.window(t, 200.0 + i) for i, t in enumerate(texts)]
        self.assertEqual(after, before)

    def test_after_copy_by_limit(self):
        """after_copy говорит, больше ли предела растущих записей: лишнее уберёт поток пути, а под нажатием — только когда их вдвое больше."""
        self.window(self.copies()[0], 100.0)
        n = gctune.size(self.app)
        self.assertFalse(gctune.after_copy(self.app, limit=n))
        self.assertTrue(gctune.after_copy(self.app, limit=n - 1))
        self.assertEqual(gctune.size(self.app), n)
        self.assertTrue(gctune.after_copy(self.app, limit=n // 2 - 1))
        self.assertLess(gctune.size(self.app), n)

    def test_the_middle_goes_first(self):
        """shed: из каждой памяти уходит середина — вещи, которые уже посмотрели; первые записи, о надетом, и последние, о вещи, на которую смотрят
        сейчас, остаются, пока всех вместе не станет вдвое меньше предела; частями, между ними pause; времени дали мало — убрано не всё. Ответ
        окна тот же."""
        texts = self.copies()
        before = [self.window(t, 100.0 + i) for i, t in enumerate(texts)]
        memories = [m for m in gctune._growing(self.app) if m]
        ends, n = [(m, list(m), len(m)) for m in memories if len(m) > 20], gctune.size(self.app)
        self.assertGreater(len(ends), 5)
        calls = []
        with mock.patch.object(gctune, 'PART', 0.0):
            self.assertTrue(gctune.shed(self.app, n, pause=lambda: calls.append(gctune.size(self.app))))
        self.assertLessEqual(gctune.size(self.app), n / 2.0)
        self.assertEqual(calls, sorted(calls, reverse=True))
        self.assertGreater(len(calls), 2)
        for m, keys, was in ends:
            late = int(was // 2 * gctune.LATE)
            self.assertEqual(list(m), keys[:was // 2 - late] + keys[was - late:])
        self.assertFalse(gctune.shed(self.app, 2, seconds=0.0))
        self.assertGreater(gctune.size(self.app), 1)
        for m in (craftdesk._CHEAP, craftdesk._DEAR, craftdesk._KEEP_FIRST):
            m.clear()
        self.assertEqual([self.window(t, 200.0 + i) for i, t in enumerate(texts)], before)


class FamilyTest(GcCase):
    def test_the_limit_sees_every_copy(self):
        """Копии Desk — с мерой окна, против пары, другого уровня героя, зоны впереди — и короткий счёт ядра (Core._twin) держат свои памяти. Все они в
        пределе: выросла любая — вырос счёт, очистка снимает и её. Копии копий — тоже (до 01.01.2027 предел видел только сам Desk и копию руки)."""
        with self.app.cond:
            self.app.view('ru')
            d = self.app.desk_for('ru')
        key = d.keys['helmet']
        gauge = lambda sig: dict({k: d.window[k] for k in ('plan', 'worn', 'extra', 'limits')}, slot='helmet', key=key, base=None, sig=sig)     # noqa: E731
        zone = d.for_zone((d.ilvl or 1) + 5)
        copies = {'сам': d, 'мера': d.as_found(gauge('мера')), 'пара': d.for_gone((key,)), 'уровень': d.for_level(99), 'зона': zone,
                  'мера в зоне': zone.as_found(gauge('там'))}
        twin = craftcore.Core(d, memo=d.core._memo.setdefault('swift', {}).setdefault(0, {}))
        d.core._twin = twin
        gctune.shed(self.app, 0)
        for what, core in [(k, x.core) for k, x in copies.items()] + [('короткий', twin)]:
            with self.subTest(what):
                was = gctune.size(self.app)
                core._names.update((('проба', n), n) for n in range(300))
                self.assertEqual(gctune.size(self.app), was + 300)
                self.assertTrue(gctune.after_copy(self.app, limit=was + 299))
                gctune.shed(self.app, 0)
                self.assertEqual(len(core._names), 0)


    def test_what_an_item_costs_is_under_the_limit_too(self):
        """Перестанет ли с вещью работать надетое (Desk._costs), помнится о каждой вещи и каждом исходе её пути: до 01.01.2027 этой памяти не было ни
        в одном списке. Счёт пути делит её с Desk, от которого взят, и за собой не убирает: второму счёту той же вещи она готова."""
        with self.app.cond:
            self.app.view('ru')
            d = self.app.desk_for('ru')
        was, count = gctune.size(self.app), craftpath._Count(d.core)
        d._costs.update((('проба', n), True) for n in range(300))
        self.assertEqual(gctune.size(self.app), was + 300)
        self.assertIs(count.desk._costs, d._costs)
        count.dispose()
        self.assertEqual(gctune.size(self.app), was + 300)
        craftpath.release(d)
        self.assertEqual(len(d._costs), 0)

    def test_the_last_sets_are_few(self):
        """Итоги героя пересчитывают от последнего набора с тем же остальным надетым (Desk._hlast). Меняется первая вещь — остальное каждый раз другое, и
        наборы копились по одному на сравнение, по 30 КБ: помнится не больше LAST, и уходит тот, к которому дольше всех не обращались. Итоги —
        те же, что полным счётом."""
        with self.app.cond:
            self.app.view('ru')
            d = self.app.desk_for('ru')
        pairs = d.pairs()
        self.assertGreater(len(pairs), 1)
        with mock.patch.object(craftdesk, 'LAST', 3):
            for _ in range(12):
                mine = [(dict(pairs[0][0]), pairs[0][1]), *pairs[1:]]       # паспорт тот же, а вещь другая
                self.assertEqual(d.hero_totals(mine), heromodel.totals(d.cat, d.hero, mine, detail=False))
                d.hero_totals([*pairs[:-1], (dict(pairs[-1][0]), pairs[-1][1])])        # остальное — как надето: о нём спрашивают всё время
                self.assertLessEqual(len(d._hlast), 3)
        self.assertIn(tuple((id(p), c, getattr(c, 'place', None)) for p, c in pairs[:-1]), d._hlast)
        self.assertEqual(d.hero_totals(mine), heromodel.totals(d.cat, d.hero, mine, detail=False))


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
            gctune.shed(app, 0)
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
