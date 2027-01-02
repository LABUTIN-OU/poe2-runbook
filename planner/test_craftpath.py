# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Шанс всего пути крафта (craftpath.py, задание 34) — на учебном герое ядра (test_craftcore.CoreCase: скипетр «+2»
с духом, синяя тиара «+1», доспех с духом, холодом и рунами; этап «Карты»).

Путь идёт шагами самого ядра: первый шаг — шаг ядра предмету в работе; каждый ход — шаг ядра на каноническом
предмете состояния; исход хода — одна строка набора шага (число — в своей ступени); удача — «лучше планки»; тот же
предмет — то же число; память ядра окна счёт не трогает.

Запуск: python -X utf8 -m unittest planner.test_craftpath"""
import gc
import os
import random
import sys
import unittest
from collections import Counter
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import craftplan  # noqa: E402
import gctune  # noqa: E402
import test_craftcore  # noqa: E402

LUCK = ('catch', 'transmute', 'augment', 'regal', 'exalt', 'bone')


def explicit(item):
    return [m for m in (item or {}).get('mods') or () if m.get('kind') == 'explicit']


class PathCase(test_craftcore.CoreCase):
    """Учебный герой; память пути — своя на каждый тест; выборка — малая (тесты проверяют правила, не точность)."""

    def setUp(self):
        super().setUp()
        craftpath._PATH.clear()
        craftpath._STEP.clear()
        self._sample = craftpath.N_MAX
        craftpath.N_MAX = 64

    def tearDown(self):
        craftpath.N_MAX = self._sample
        super().tearDown()

    def slot(self, core, slot):
        """(место, надетое, планка — надетое как есть (удача пути — «НАДЕТЬ» окна), белая база слота уровня того, что
        падает). Шлем — той базы, что падает сейчас («Чародейская тиара», 97 энергощита): у надетой «Тиары волшебника» (90) путь
        не начался бы — «слабая база»."""
        key = core.d.keys[slot]
        worn = core.d.worn[key]['item']
        white = core.d.white_of('Sorcerous Tiara' if slot == 'helmet' else worn.get('base_en'), core.d.ilvl)
        return key, worn, worn, dict(white, advanced=True)

    def blue(self, core, white, rec_id):
        rec = next(m for m in core.parts(white)[1]['normal'] if m['id'] == rec_id)
        return dict(craftdesk.with_rec(core.d.cat, dict(white, rarity='magic'), rec, None, low=True), advanced=True)

    def even(self, core):
        """(место, белая база, планка) шлема, до которой доходит часть путей: синий с пятой ступенью энергощита. До самого надетого
        доходит один из двухсот."""
        key, _worn, _bar, white = self.slot(core, 'helmet')
        return key, white, self.blue(core, white, 'LocalIncreasedEnergyShieldPercent5')


class AnswerTest(PathCase):
    def test_same_item_same_number(self):
        """Тот же предмет — то же число: заново (память пути пуста, новое ядро того же состояния) — тот же ответ; второй
        вызов — из памяти."""
        core = self.core()
        key, white, bar = self.even(core)
        r1 = craftpath.chance(core, 'helmet', key, white, bar)
        self.assertTrue(0 < r1['wins'] < r1['n'], r1)
        self.assertEqual(craftpath.chance(core, 'helmet', key, white, bar), r1)
        craftpath._PATH.clear()
        craftpath._STEP.clear()
        core2 = self.core()
        key2, white2, bar2 = self.even(core2)
        r2 = craftpath.chance(core2, 'helmet', key2, white2, bar2)
        self.assertEqual({k: r2[k] for k in ('p', 'n', 'wins', 'luck', 'luckWin')},
                         {k: r1[k] for k in ('p', 'n', 'wins', 'luck', 'luckWin')})
        self.assertEqual(r2['first']['act'], r1['first']['act'])

    def test_seed_without_state_signature(self):
        """Зерно выборки — без подписи состояния программы (сборка 7): тот же предмет и та же планка под другой подписью
        состояния, что шагов не меняет (здесь — подмена Desk.memo_sig, как у другого языка страницы), — тот же ответ:
        шанс, путей, удач, шагов на удачу, первый шаг; ключ памяти ответов — свой у каждой подписи."""
        core = self.core()
        key, white, bar = self.even(core)
        r1 = craftpath.chance(core, 'helmet', key, white, bar)
        k1 = craftpath._keys(core, 'helmet', key, craftpath.plain_white(core, white), bar)
        sig = core.d.memo_sig()
        core.d.memo_sig = lambda: sig + ' · другой язык'
        try:
            k2 = craftpath._keys(core, 'helmet', key, craftpath.plain_white(core, white), bar)
            self.assertNotEqual(k1[1], k2[1])
            self.assertEqual(k1[2], k2[2])
            r2 = craftpath.chance(core, 'helmet', key, white, bar)
        finally:
            del core.d.memo_sig
        self.assertTrue(0 < r1['wins'] < r1['n'], r1)
        self.assertEqual({k: r2[k] for k in ('p', 'n', 'wins', 'luck', 'luckWin')},
                         {k: r1[k] for k in ('p', 'n', 'wins', 'luck', 'luckWin')})
        self.assertEqual((r2['first']['act'], tuple(r2['first'].get('tool') or ())),
                         (r1['first']['act'], tuple(r1['first'].get('tool') or ())))

    def test_the_word_comes_before_the_number(self):
        """Счёт с over кончается с удачей, после которой шанс наверняка больше over (больше нуля — с первой). Слово без числа — в early, готовым
        ответом (known) оно не считается; полный счёт потом — тот же до последнего числа. Шанс не больше over — счёт полный сразу."""
        core = self.core()
        key, white, bar = self.even(core)
        self.enterContext(mock.patch.object(craftpath, 'N_MAX', 200))

        def ask(name, *a, **kw):
            return getattr(craftpath, name)(core, 'helmet', key, white, bar, *a, **kw)
        whole, way = ask('chance'), craftpath._walk
        self.assertGreater(whole['wins'], 2)
        for over in (0.0, 1.0 / whole['n'], whole['p']):
            with self.subTest(over=over):
                craftpath._PATH.clear()
                craftpath._EARLY.clear()
                walks = []
                with mock.patch.object(craftpath, '_walk', side_effect=lambda *a, **k: walks.append(way(*a, **k)) or walks[-1]):
                    got = ask('chance', over=over)
                if over == whole['p']:
                    self.assertEqual((got, len(walks), ask('early', over)), (whole, whole['n'], None))
                    continue
                self.assertEqual((got['p'], walks[-1][0]), (None, True))        # последний путь — удача, что всё решила
                self.assertGreater(got['least'], over)
                self.assertLessEqual(sum(ok for ok, _k in walks), round(over * whole['n']) + 1)     # не позже, чем шанс точно больше over
                self.assertLess(len(walks), whole['n'])
                word = ask('early', over)
                self.assertEqual((word['p'], word['first']['act'], word['cheap']), (None, whole['first']['act'], whole['cheap']))
                self.assertEqual((ask('known'), ask('early', whole['p'])), (None, None))      # числа ещё нет, и о большем она не говорит
                self.assertEqual(ask('chance'), whole)

    def test_the_bounds_are_of_the_number_to_come(self):
        """Границы счёта с over (ahead) — о доле всей выборки, а не о бесконечной: готовое число в них на каждом шаге, под конец они сходятся к нему,
        и слову хватает меньше путей, чем одной границе Уилсона. «Не больше» смелее, чем «больше»: числа за ним нет, и слово не сменится."""
        rng, n = random.Random(1), 400
        for p in (0.0, 0.05, 0.2, 0.5, 0.97, 1.0):
            walks = [rng.random() < p for _ in range(n)]
            for r in range(1, n):
                least, most = craftpath.ahead(sum(walks[:r]), r, n)
                self.assertTrue(least - 1e-9 <= sum(walks) / n <= most + 1e-9, (p, r, least, most))
            self.assertLess(most - least, 0.01, p)
        self.assertGreater(craftpath.bounds(10, 106, craftpath.POOR)[1], 0.2)           # 10 удач из 106: больше 20% уже не станет
        self.assertLess(craftpath.ahead(10, 106, n)[1], 0.2)
        self.assertLess(craftpath.POOR, craftpath.SURE)
        self.assertEqual(craftpath.ahead(0, 1, 2), (0.0, 0.5))

    def test_a_count_that_will_surely_fall_short_stops(self):
        """Счёт с over кончается и тогда, когда до over шанс уже наверняка не дойдёт: числа нет, early молчит, low говорит «не больше». О пороге ниже
        настоящего шанса low молчит; полный счёт потом — тот же до последнего числа."""
        core = self.core()
        key, white, bar = self.even(core)
        self.enterContext(mock.patch.object(craftpath, 'N_MAX', 200))

        def ask(name, *a, **kw):
            return getattr(craftpath, name)(core, 'helmet', key, white, bar, *a, **kw)
        whole, way, walks = ask('chance'), craftpath._walk, []
        over = min(0.95, whole['p'] + 0.4)
        self.assertFalse(ask('low', over))                              # готовое число — не «не больше»: его знает known
        craftpath._PATH.clear()
        craftpath._EARLY.clear()
        with mock.patch.object(craftpath, '_walk', side_effect=lambda *a, **k: walks.append(way(*a, **k)) or walks[-1]):
            got = ask('chance', over=over)
        self.assertEqual((got['p'], got['most'] <= over, len(walks) < whole['n']), (None, True, True), got)
        self.assertEqual((ask('low', over), ask('early', over), ask('known')), (True, None, None))
        self.assertFalse(ask('low', whole['p'] / 2))
        self.assertEqual(ask('chance'), whole)

    def test_seed_of_slot_and_place(self):
        """Зерно выборки — одно на слот и место (сборка 8): у двух разных предметов, планок, миров расчёта, уходящих
        мест и подписей состояния на том же слоте и месте зерно одно (путь номер r — тот же поток случайных чисел), а
        ключи памяти решений и ответов — свои, полные, как прежде; у другого места зерно своё. Ответ ложится в память
        ответов по полному ключу: под другим миром расчёта его там нет."""
        core = self.core()
        key, worn, bar, white = self.slot(core, 'weapon')
        hkey, hworn, hbar, hwhite = self.slot(core, 'helmet')
        k1 = craftpath._keys(core, 'weapon', key, craftpath.plain_white(core, white), bar)
        sig, world, gone = core.d.memo_sig(), core.world, core.gone
        core.d.memo_sig = lambda: sig + ' · другая подпись'
        core.world, core.gone = {hkey: hworn}, (hkey,)
        try:
            k2 = craftpath._keys(core, 'weapon', key, worn, None)
        finally:
            del core.d.memo_sig
            core.world, core.gone = world, gone
        self.assertNotEqual(k1[0], k2[0])
        self.assertNotEqual(k1[1], k2[1])
        self.assertEqual(k1[2], k2[2])
        k3 = craftpath._keys(core, 'helmet', hkey, craftpath.plain_white(core, hwhite), hbar)
        self.assertNotEqual(k3[2], k1[2])
        r = craftpath.chance(core, 'weapon', key, white, bar)
        self.assertGreater(r['n'], 0)
        self.assertEqual(craftpath._PATH[k1[1]], r)
        core.world = {hkey: hworn}
        try:
            self.assertIsNone(craftpath.known(core, 'weapon', key, white, bar))
        finally:
            core.world = world
        self.assertEqual(craftpath.known(core, 'weapon', key, white, bar), r)

    def test_first_step_is_the_window_step(self):
        """Первый шаг пути — шаг окна на этом состоянии: «попробовать» синими сферами — сфера ступени Desk.cheap ({act,
        tool, lvl}); «оставить», редкий шаг, белый — первый из шагов ответа; «продать» — шаг ядра в работе (с
        Core.detail). Признак «дешёвый» — у первого шага и у ответа, по правилам price."""
        core = self.core()
        seen = Counter()
        for slot in ('weapon', 'helmet', 'body'):
            with self.subTest(slot):
                key, _worn, bar, white = self.slot(core, slot)
                got = craftpath.chance(core, slot, key, white, bar)
                ctx = craftpath._Count(core)
                try:
                    h = craftpath.word(ctx, slot, key, white)
                    want = craftpath.window_step(ctx, slot, key, white, h) if h['kind'] in ('keep', 'try') else None
                    if want is None:
                        want = core.pick(core.steps(slot, key, white, bar, True), 'normal')
                finally:
                    ctx.dispose()
                self.assertIsNotNone(want)
                first = got['first']
                if first is None:
                    # «продать», и ступень пути не пускает (правило 1в): причина — в ответе; «оставить» / «попробовать»
                    # ведут шагом окна
                    self.assertIn(got['why'], craftpath.WHY)
                    self.assertEqual(h['kind'], 'sell', got)
                    continue
                self.assertEqual((first['act'], tuple(first.get('tool') or ())),
                                 (want['act'], tuple(want.get('tool') or ())))
                self.assertEqual(first['cheap'], craftpath.cheap_step(core, want))
                self.assertEqual(got['cheap'], first['cheap'])
                seen[h['kind']] += 1
        self.assertTrue(seen)

    def test_light_word_inside_the_path(self):
        """Лёгкий режим слова окна (решение ведущей 05.12 о времени): есть у Desk.plain_word параметр light — модуль
        зовёт её с light=True на промежуточных состояниях пути, а первое состояние пути — словом целиком, раз (его шаг
        видит игрок; решение — в памяти); нет параметра — слово целиком везде. Слово здесь в обоих видах — прежнее слово
        окна (своя Desk.plain_word, когда она есть: у крючка hold_word — это plain_word и ступень пути; иначе
        Desk.hold_word): числа и первый шаг те же."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        plain = craftpath.chance(core, 'helmet', key, white, bar)
        calls = Counter()
        had = craftdesk.Desk.__dict__.get('plain_word')

        def light_word(desk, slot, key_, item, light=False):
            calls[light] += 1
            if had is None:
                return desk.hold_word(slot, key_, item)
            if light and craftpath._takes(had, 'light'):
                return had(desk, slot, key_, item, light=True)
            return had(desk, slot, key_, item)

        def full_word(desk, slot, key_, item):
            calls['full'] += 1
            return had(desk, slot, key_, item) if had is not None else desk.hold_word(slot, key_, item)

        try:
            for fn in (light_word, full_word):
                with self.subTest(fn.__name__):
                    craftdesk.Desk.plain_word = fn
                    craftpath._PATH.clear()
                    craftpath._STEP.clear()
                    got = craftpath.chance(core, 'helmet', key, white, bar)
                    self.assertEqual({k: got[k] for k in TickTest.FIELDS}, {k: plain[k] for k in TickTest.FIELDS})
                    self.assertEqual((got['first']['act'], tuple(got['first'].get('tool') or ())),
                                     (plain['first']['act'], tuple(plain['first'].get('tool') or ())))
        finally:
            if had is None:
                del craftdesk.Desk.plain_word
            else:
                craftdesk.Desk.plain_word = had
            craftpath._PATH.clear()
            craftpath._STEP.clear()
        self.assertEqual(calls[False], 1)       # первое состояние пути — словом целиком
        self.assertGreater(calls[True], 0)      # промежуточные — лёгким режимом
        self.assertGreater(calls['full'], 1)    # без параметра light — слово целиком везде

    def test_sample_and_stop(self):
        """Выборка — всегда N_MAX путей (правило 1в: раннего выхода нет); шанс — доля удачных, внутри своей границы;
        путь не начался — путей 0 и причина (why)."""
        core = self.core()
        for slot in ('weapon', 'helmet', 'body'):
            with self.subTest(slot):
                key, _worn, bar, white = self.slot(core, slot)
                r = craftpath.chance(core, slot, key, white, bar)
                if r['first'] is None:
                    self.assertEqual((r['n'], r['p']), (0, 0.0), r)
                    self.assertIn(r['why'], craftpath.WHY, r)
                    continue
                self.assertEqual((r['n'], r['why']), (craftpath.N_MAX, None), r)
                self.assertAlmostEqual(r['p'], r['wins'] / float(r['n']))
                self.assertEqual((r['lo'], r['hi']), craftpath.bounds(r['wins'], r['n']))
                self.assertTrue(r['lo'] <= r['p'] <= r['hi'], r)
                self.assertGreaterEqual(r['luck'], 0.0)

    def test_better_already_and_no_step(self):
        """Лучше планки уже сейчас — шанс 1, путей нет; шага у ядра нет (осквернённый предмет) — шанс 0, путей нет."""
        core = self.core()
        key, worn, bar, white = self.slot(core, 'helmet')
        r = craftpath.chance(core, 'helmet', key, dict(worn, advanced=True), None)
        self.assertEqual((r['p'], r['n']), (1.0, 0))
        r = craftpath.chance(core, 'helmet', key, dict(white, corrupted=True), bar)
        self.assertEqual((r['p'], r['n'], r['first']), (0.0, 0, None))

    def test_window_memory_untouched(self):
        """Счёт пути — на своём ядре (тот же Desk, те же узлы): память ядра окна не растёт; сборщик мусора — как был."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'body')
        before = [len(x) for x in (core._gain, core._side, core._vs, core._sure, core._goes)]
        on = gc.isenabled()
        craftpath.chance(core, 'body', key, white, bar)
        self.assertEqual([len(x) for x in (core._gain, core._side, core._vs, core._sure, core._goes)], before)
        self.assertEqual(gc.isenabled(), on)


class KnownTest(PathCase):
    """Готовый ответ без счёта (known, крючок окна): ключ — тот же, что у chance; путей не считает, памятей пути и окна
    не меняет; нет ответа — None, без ошибки."""

    def mems(self, core):
        """Длины памятей, что known не меняет: ответы и решения пути, память ядра окна, свои памяти Desk окна, памяти
        слова окна (craftdesk)."""
        out = [len(craftpath._PATH), len(craftpath._STEP)]
        out += [len(x) for x in (core._gain, core._side, core._vs, core._sure, core._goes)]
        out += [len(getattr(core.d, n, None) or ()) for n in craftpath.DESK_MEMO]
        return out + [len(getattr(craftdesk, n, None) or ()) for n in craftpath.DESK_SIDE]

    def ask(self, core, slot, key, item, bar):
        """known, когда счёт невозможен (_Count — не класс): посчитать путь known не может."""
        count = craftpath._Count
        craftpath._Count = None
        try:
            return craftpath.known(core, slot, key, item, bar)
        finally:
            craftpath._Count = count

    def test_known_before_and_after(self):
        """До счёта — None; после chance — тот же ответ (копией: правка ответа память не меняет), и у того же предмета
        новым словарём (новая копия) — тоже; known путей не считает и памятей не меняет. Белая база и синий."""
        core = self.core()
        key, worn, bar, white = self.slot(core, 'helmet')
        page = craftplan.page_of(core.d.cat, core.d.game.base(worn.get('base_en')))
        rec = craftplan.pool(page, core.d.ilvl, 'P', frozenset(), 0)[0]
        blue = dict(craftdesk.with_rec(core.d.cat, dict(white, rarity='magic'), rec, None, low=True), advanced=True)
        for item in (white, blue):
            with self.subTest(rarity=item.get('rarity')):
                before = self.mems(core)
                self.assertIsNone(self.ask(core, 'helmet', key, item, bar))
                self.assertEqual(self.mems(core), before)
                got = craftpath.chance(core, 'helmet', key, item, bar)
                before = self.mems(core)
                k = self.ask(core, 'helmet', key, item, bar)
                self.assertEqual(k, got)
                k['p'] = -1.0
                self.assertEqual(self.ask(core, 'helmet', key, dict(item), bar), got)
                self.assertEqual(self.mems(core), before)

    def test_known_after_stop_and_limits(self):
        """Счёт, остановленный tick, ответа не кладёт — known None. Предел памяти программы (gctune.shed: свои памяти
        Desk, _parts ядра, подписи предметов, решения шагов пути) ответов пути не чистит — known тот же, без ошибки.
        Память ответов, очищенная своим пределом (chance: больше 256 записей), — known None, без ошибки."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'body')
        self.assertIsNone(craftpath.chance(core, 'body', key, white, bar, tick=lambda: True))
        self.assertIsNone(self.ask(core, 'body', key, white, bar))
        got = craftpath.chance(core, 'body', key, white, bar)
        for m in [getattr(core.d, n, None) for n in gctune.DESK] + [getattr(core, '_parts', None), craftcore._SIG] + \
                [getattr(craftpath, n) for n in gctune.PATH]:
            if isinstance(m, dict):
                m.clear()
        self.assertEqual(self.ask(core, 'body', key, white, bar), got)
        for n in range(257):
            craftpath._PATH[('test', n)] = {}
        key2, _w2, bar2, white2 = self.slot(core, 'helmet')
        other = craftpath.chance(core, 'helmet', key2, white2, bar2)
        self.assertEqual(len(craftpath._PATH), 1)
        self.assertIsNone(self.ask(core, 'body', key, white, bar))
        self.assertEqual(self.ask(core, 'helmet', key2, white2, bar2), other)


class MemoryTest(PathCase):
    """Память модуля (сборка 6, задание 47): записи памяти решений прежней подписи состояния уходят при первом счёте под
    новой; предел записей — и у решений окна; пределы кэшей самого счёта ответов не меняют."""

    def test_purge_other_signature(self):
        """Записи _STEP с другой подписью состояния (первое в ключе) убирает первый счёт под новой подписью; свои —
        остаются."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        craftpath.chance(core, 'helmet', key, white, bar)
        sig = core.d.memo_sig()
        mine = len(craftpath._STEP)
        self.assertGreater(mine, 0)
        craftpath._STEP[('прежняя подпись', 'helmet')] = ({'act': 'augment'}, None)
        craftpath._NOW['sig'] = 'прежняя подпись'
        craftpath._PATH.clear()
        craftpath.chance(core, 'helmet', key, white, bar)
        self.assertNotIn(('прежняя подпись', 'helmet'), craftpath._STEP)
        self.assertTrue(all(k[0] == sig for k in craftpath._STEP))
        self.assertGreaterEqual(len(craftpath._STEP), mine)

    def test_a_spent_desk_gives_its_memory_back_in_parts(self):
        """release: Desk прошлого состояния отдаёт растущие памяти — свои, своего ядра и ядра копии с мерой окна — частями, между
        ними pause. Она прервала — остальное уходит в другой раз. Это кэши: ответ после них тот же."""
        class Stop(Exception):
            pass
        with self.app.cond:
            self.app.view('ru')
            kw = dict(self.app._desk_kw['ru'], icons=set(), grow={})
            d = craftdesk.Desk(*self.app._desk_args['ru'], lang='ru', **kw)
        key, _worn, _bar, white = self.slot(d.core, 'helmet')
        found = d.as_found(dict({k: d.window[k] for k in ('plan', 'worn', 'extra', 'limits')}, slot='helmet', key=key, base=None, sig='мера'))

        def answers():
            craftdesk._CHEAP.clear()
            return [{k: x.plain_word('helmet', key, white)[k] for k in ('kind', 'p')} for x in (d, found)]

        def held():
            own = [getattr(d, n) for n in craftpath.DESK_MEMO]
            return [len(m) for m in own + [getattr(x.core, n) for x in (d, found) for n in ('_gain', '_tot', '_sure', '_vs', '_clear', '_made')]]
        want, had, calls, drain = answers(), sum(held()), [], craftpath.DRAIN
        own = len(craftpath.DESK_MEMO)
        self.assertGreater(min(sum(held()[:own]), sum(held()[own:own + 6]), sum(held()[own + 6:])), 64)

        def pause():
            calls.append(sum(held()))
            if len(calls) == 2:
                raise Stop
        craftpath.DRAIN = 0.0                   # часть — 64 записи
        try:
            with self.assertRaises(Stop):
                craftpath.release(d, pause)
            self.assertTrue(had > calls[0] > calls[1] > 0, (had, calls))
            craftpath.release(d, lambda: calls.append(sum(held())))
        finally:
            craftpath.DRAIN = drain
        self.assertGreater(len(calls), 3)
        self.assertEqual(sum(held()), 0)
        self.assertEqual(answers(), want)

    def test_purge_keeps_the_other_measures_of_the_same_state(self):
        """Подпись меры окна (Desk.as_found) — пара: подпись состояния и подпись меры. Решения всех мер одного состояния живут вместе,
        решения прежнего состояния уходят, какой бы мерой их ни приняли."""
        self.addCleanup(craftpath._STEP.clear)
        self.addCleanup(craftpath._NOW.update, sig=craftpath._NOW['sig'])
        craftpath._STEP.clear()
        craftpath._STEP.update({('a', 'helmet'): 1, (('a', 'мера 1'), 'helmet'): 2, (('a', 'мера 2'), 'helmet'): 3,
                                ('b', 'helmet'): 4, (('b', 'мера 1'), 'helmet'): 5})
        craftpath._NOW['sig'] = 'b'
        craftpath._purge(('a', 'мера 1'))
        self.assertEqual(sorted(craftpath._STEP.values()), [1, 2, 3])
        craftpath._purge('a')
        craftpath._purge(('a', 'мера 2'))
        self.assertEqual(sorted(craftpath._STEP.values()), [1, 2, 3])

    def test_step_limit(self):
        """Записей памяти решений больше STEP_MAX — очистка перед записью: и у шага ядра, и у решения окна."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        keep = craftpath.STEP_MAX
        craftpath.STEP_MAX = 5
        try:
            craftpath.chance(core, 'helmet', key, white, bar)
            self.assertLessEqual(len(craftpath._STEP), 6)
        finally:
            craftpath.STEP_MAX = keep

    def test_bounds_keep_answers(self):
        """Пределы кэшей самого счёта (итоги героя, память ядра, подписи) — малыми: ответы те же байт в байт."""
        core = self.core()
        for slot in ('weapon', 'helmet'):
            with self.subTest(slot):
                key, _worn, bar, white = self.slot(core, slot)
                craftpath._PATH.clear()
                craftpath._STEP.clear()
                plain = craftpath.chance(core, slot, key, white, bar)
                keep = (craftpath.HTOT_MAX, craftpath.MEMO_MAX, craftpath.SIG_MAX)
                craftpath.HTOT_MAX, craftpath.MEMO_MAX, craftpath.SIG_MAX = 1, 1, 1
                try:
                    craftpath._PATH.clear()
                    craftpath._STEP.clear()
                    got = craftpath.chance(core, slot, key, white, bar)
                finally:
                    craftpath.HTOT_MAX, craftpath.MEMO_MAX, craftpath.SIG_MAX = keep
                self.assertEqual(got, plain)


class TickTest(PathCase):
    """Сборка 3: счёт вне общего замка — tick перед каждым шагом пути; True — счёт прекращён, ответа нет, в памяти
    ответов ничего; сборщик мусора счёт не трогает; подписи предметов счёта после него чистятся."""

    FIELDS = ('p', 'n', 'wins', 'lo', 'hi', 'luck', 'luckWin')

    def test_passive_tick_same_numbers(self):
        """tick, что ничего не прекращает, — те же числа и тот же первый шаг, что без него; зовётся до первого шага и
        перед каждым шагом пути."""
        core = self.core()
        for slot in ('weapon', 'body'):
            with self.subTest(slot):
                key, _worn, bar, white = self.slot(core, slot)
                plain = craftpath.chance(core, slot, key, white, bar)
                craftpath._PATH.clear()
                calls = []
                got = craftpath.chance(core, slot, key, white, bar, tick=lambda: calls.append(1) and False)
                self.assertEqual({k: got[k] for k in self.FIELDS}, {k: plain[k] for k in self.FIELDS})
                self.assertEqual((got['first'] or {}).get('act'), (plain['first'] or {}).get('act'))
                self.assertGreaterEqual(len(calls), plain['n'] + 1)     # и вложенные пути порога

    def test_tick_before_every_step(self):
        """tick — до первого шага и перед каждым шагом каждого пути, и вложенного (сборка 4, замер сессии «Крафт…»):
        зовов до уборки столько же, сколько решений «каким шагом дальше» в счёте (_next); в уборке — свои."""
        core = self.core()
        nxt, dispose = craftpath._next, craftpath._Count.dispose
        for slot in ('weapon', 'helmet'):
            with self.subTest(slot):
                key, _worn, bar, white = self.slot(core, slot)
                steps, calls, state = [0], [], {'in': False}

                def counted(*a, **k):
                    steps[0] += 1
                    return nxt(*a, **k)

                def watched(ctx):
                    state['in'] = True
                    try:
                        return dispose(ctx)
                    finally:
                        state['in'] = False

                craftpath._PATH.clear()
                craftpath._next, craftpath._Count.dispose = counted, watched
                try:
                    r = craftpath.chance(core, slot, key, white, bar,
                                         tick=lambda: (state['in'] or calls.append(1)) and False)
                finally:
                    craftpath._next, craftpath._Count.dispose = nxt, dispose
                self.assertGreater(steps[0], r['n'])
                self.assertEqual(len(calls), steps[0])

    def test_tick_in_cleanup(self):
        """Уборка счёта — частями (DRAIN), между частями — tick: зовётся и в уборке, её «прекратить» уборку не обрывает
        (память счёта и подписи предметов после неё пусты); числа те же."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        plain = craftpath.chance(core, 'helmet', key, white, bar)
        dispose, drain = craftpath._Count.dispose, craftpath.DRAIN
        state = {'in': False, 'calls': 0}

        def watched(ctx):
            state['in'] = True
            try:
                return dispose(ctx)
            finally:
                state['in'] = False

        def tick():
            state['calls'] += state['in']
            return state['in']              # в уборке — «прекратить»: уборка всё равно доводится до конца

        craftpath._Count.dispose = watched
        craftpath.DRAIN = 0.0               # часть — 64 записи
        try:
            craftpath._PATH.clear()
            craftpath._STEP.clear()
            got = craftpath.chance(core, 'helmet', key, white, bar, tick=tick)
        finally:
            craftpath._Count.dispose, craftpath.DRAIN = dispose, drain
        self.assertGreater(state['calls'], 0)
        self.assertEqual({k: got[k] for k in self.FIELDS}, {k: plain[k] for k in self.FIELDS})
        self.assertEqual(craftcore._SIG, {})

    def test_stop_gives_nothing(self):
        """tick вернула True — None; в памяти ответов (_PATH) ничего; следующий счёт без tick — те же числа, что у
        счёта, который никто не прерывал."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        plain = craftpath.chance(core, 'helmet', key, white, bar)
        self.assertEqual(plain['n'], craftpath.N_MAX)
        for after in (0, 1, 5, 12):
            with self.subTest(after=after):
                craftpath._PATH.clear()
                calls = []

                def tick():
                    calls.append(1)
                    return len(calls) > after
                self.assertIsNone(craftpath.chance(core, 'helmet', key, white, bar, tick=tick))
                self.assertEqual(len(calls), after + 1)
                self.assertEqual(craftpath._PATH, {})
                got = craftpath.chance(core, 'helmet', key, white, bar)
                self.assertEqual({k: got[k] for k in self.FIELDS}, {k: plain[k] for k in self.FIELDS})

    def test_collector_in_count_bounds(self):
        """Сборщик мусора на время счёта выключен, после — прежнее состояние; был выключен до счёта — выключен и после;
        счёт внутри счёта (второй поток) не включает его раньше внешнего; подписи предметов после счёта пусты."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        key2, _w2, bar2, white2 = self.slot(core, 'body')
        on = gc.isenabled()
        try:
            gc.enable()
            seen, inner = [], []

            def tick():
                seen.append(gc.isenabled())
                if not inner:
                    inner.append(craftpath.chance(core, 'body', key2, white2, bar2))
                    inner.append(gc.isenabled())        # внутренний кончился — внешний ещё идёт
                return False
            craftpath.chance(core, 'helmet', key, white, bar, tick=tick)
            self.assertTrue(seen)
            self.assertFalse(any(seen))
            self.assertFalse(inner[1])
            self.assertTrue(gc.isenabled())
            self.assertEqual(len(craftcore._SIG), 0)
            self.assertFalse(craftpath.busy())
            craftpath._PATH.clear()
            gc.disable()
            craftpath.chance(core, 'helmet', key, white, bar)
            self.assertFalse(gc.isenabled())
        finally:
            (gc.enable if on else gc.disable)()

    def test_the_words_of_the_warm_up_share_the_pause(self):
        """quiet — та же граница у слов прогрева (App._warm_run): внутри сборщик выключен и после вложенного счёта пути, снаружи
        — как был, и после сбоя тоже."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        on = gc.isenabled()
        try:
            for was in (True, False):
                (gc.enable if was else gc.disable)()
                with craftpath.quiet():
                    self.assertEqual((gc.isenabled(), craftpath.busy()), (False, True))
                    craftpath.chance(core, 'helmet', key, white, bar)
                    self.assertFalse(gc.isenabled())
                self.assertEqual((gc.isenabled(), craftpath.busy()), (was, False))
                with self.assertRaises(ValueError), craftpath.quiet():
                    raise ValueError
                self.assertEqual((gc.isenabled(), craftpath.busy()), (was, False))
        finally:
            (gc.enable if on else gc.disable)()

    def test_the_debt_of_the_pause_is_paid_when_asked(self):
        """debt — много ли молодых объектов оставили счёты без сборок, tidy — полная уборка, и долга нет. Мало объектов или
        сборщик выключен (идёт счёт) — ничего."""
        on, runs = gc.isenabled(), []

        def seen(phase, info):
            if phase == 'start':
                runs.append(info['generation'])
        gc.callbacks.append(seen)
        try:
            gc.enable()
            gc.collect()
            self.assertFalse(craftpath.debt())
            with craftpath.quiet():
                young = [[n] for n in range(craftpath.DEBT + 1000)]
                del runs[:]
                self.assertFalse(craftpath.debt())
                craftpath.tidy()
                self.assertEqual(runs, [])
            self.assertTrue(craftpath.debt())
            craftpath.tidy()
            self.assertEqual(runs[-1], 2)
            self.assertFalse(craftpath.debt())
            self.assertEqual(len(young), craftpath.DEBT + 1000)
        finally:
            gc.callbacks.remove(seen)
            (gc.enable if on else gc.disable)()

    def test_same_numbers_without_pause(self):
        """Числа пути от выключения сборщика не зависят: без него — те же до байта."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'body')
        paused = craftpath.chance(core, 'body', key, white, bar)
        craftpath._PATH.clear()
        craftpath._STEP.clear()
        keep = craftpath.PAUSE_GC
        try:
            craftpath.PAUSE_GC = False
            plain = craftpath.chance(core, 'body', key, white, bar)
        finally:
            craftpath.PAUSE_GC = keep
        self.assertEqual({k: plain[k] for k in self.FIELDS}, {k: paused[k] for k in self.FIELDS})


class StopsTest(PathCase):
    """Путь кончается там же, где окно: стопы только обрезают пути; каждый стоп — «продать» окна."""

    def test_path_not_below_window_orbs(self):
        """Шанс пути не ниже шанса окна синими сферами у того же предмета (путь их включает): удача синих сфер окна —
        «лучше надетого как есть» или «оставить», планка пути — надетое как есть (НАДЕТЬ окна); верхняя граница шанса
        пути (90%) — не ниже шанса окна."""
        core = self.core()
        seen = 0
        for slot in ('weapon', 'helmet'):
            key, worn, _bar, white = self.slot(core, slot)
            page = craftplan.page_of(core.d.cat, core.d.game.base(worn.get('base_en')))
            items = [white] + [dict(craftdesk.with_rec(core.d.cat, dict(white, rarity='magic'), m, None, low=True),
                                    advanced=True)
                               for m in craftplan.pool(page, core.d.ilvl, 'P', frozenset(), 0)[::8]]
            for it in items:
                if core.versus(slot, key, it, worn) == 'better':
                    continue
                h = core.d.hold_word(slot, key, it)
                if h['kind'] != 'try' or h.get('dear'):
                    continue
                with self.subTest(slot=slot, item=[m.get('lines') for m in it.get('mods') or ()]):
                    r = craftpath.chance(core, slot, key, it, worn)
                    self.assertGreaterEqual(r['hi'], h['p'] - 1e-9, (r, h['p']))
                    seen += 1
        self.assertGreater(seen, 2)

    def test_trace_is_the_counted_sample(self):
        """Со стопами окна trace — те же пути, что считает chance: удачных — wins, шагов на удачу — luck."""
        core = self.core()
        for slot in ('weapon', 'helmet'):
            with self.subTest(slot):
                key, _worn, bar, white = self.slot(core, slot)
                r = craftpath.chance(core, slot, key, white, bar)
                runs = craftpath.trace(core, slot, key, white, bar, r['n'])
                self.assertEqual(sum(x['ok'] for x in runs), r['wins'])
                self.assertAlmostEqual(sum(x['luck'] for x in runs) / float(r['n']), r['luck'])

    def test_every_stop_is_window_sell(self):
        """Путь кончился, хотя у ядра шаг есть, — на этом состоянии окно сказало бы «продать» (условие 3, потенциал,
        шаг на удачу ниже FLOOR) или своего шага у окна нет; предел шагов и снятий — не стоп окна."""
        core = self.core()
        seen = 0
        for slot in ('weapon', 'helmet', 'body'):
            key, _worn, bar, white = self.slot(core, slot)
            ctx = craftpath._Count(core)
            try:
                for path in craftpath.trace(core, slot, key, white, bar, runs=24):
                    last = path['moves'][-1]
                    if last['step'] is not None or len(path['moves']) < 2 or last['why'] in ('steps', 'clears'):
                        continue
                    if craftpath.step_of(ctx.core, slot, key, last['canon'], bar) is None:
                        continue
                    if sum(1 for m in path['moves'] if (m['step'] or {}).get('act') == 'clear') >= craftpath.CLEARS:
                        continue
                    seen += 1
                    w = craftpath.word(ctx, slot, key, last['mid'])
                    if last['why'] == 'nostep' and w['kind'] != 'sell':
                        self.assertIsNone(craftpath.window_step(ctx, slot, key, last['mid'], w))
                    else:
                        self.assertEqual(w['kind'], 'sell', last['why'])
            finally:
                ctx.dispose()
        self.assertGreaterEqual(seen, 0)


class RuleTest(PathCase):
    """Правило 1в: на «продать» — достойная база, потенциал, шаг ядра (дешёвый и верный — всегда, на удачу — по шансу
    самого шага); на «оставить» / «попробовать» — шаг окна без условий; потенциал — оценка сверху."""

    def stub(self, kind, cond=None, pot=True, step=None, ws=None):
        """_window на одном состоянии с подменой слова окна, условия 3, потенциала, шага ядра и шага окна: ((шаг,
        причина), что спрашивалось по порядку)."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        s0 = craftpath.State(white, (), 'normal', white)
        keep = (craftpath.word, craftpath.cond3_why, craftpath.potential, craftpath._decide, craftpath.window_step)
        calls = []
        craftpath.word = lambda ctx, slot, key_, item, light=False: {'kind': kind}
        craftpath.cond3_why = lambda *a: calls.append('cond3') or cond
        craftpath.potential = lambda *a: calls.append('potential') or pot
        craftpath._decide = lambda *a: calls.append('decide') or ('k', (step, None))
        craftpath.window_step = lambda *a: ws
        ctx = craftpath._Count(core)
        try:
            return craftpath._window(ctx, 'helmet', key, s0, bar, ('m',), False), calls
        finally:
            ctx.dispose()
            (craftpath.word, craftpath.cond3_why, craftpath.potential, craftpath._decide,
             craftpath.window_step) = keep

    def test_step_kinds(self):
        """Вид шага: дешёвый — превращение, усиление, ловля; на удачу — кость и Сфера возвышения; верный — сущность,
        Сфера царей, снятие очернённого, раскрытие (кость уже брошена)."""
        core = self.core()
        want = {'transmute': 'cheap', 'augment': 'cheap', 'catch': 'cheap', 'exalt': 'luck', 'bone': 'luck',
                'essence': 'sure', 'regal': 'sure', 'clear': 'sure'}
        for act, kind in want.items():
            self.assertEqual(craftpath.step_kind(core, {'act': act}), kind, act)
        self.assertEqual(craftpath.step_kind(core, {'act': 'bone', 'reveal': True}), 'sure')
        self.assertIsNone(craftpath.step_kind(core, None))

    def test_sell_rung(self):
        """«Продать»: условие 3, потенциал, шаг ядра — по порядку (что не выполнено — дальше не считается); дешёвый и
        верный шаг — всегда; на удачу — от FLOOR шанса самого шага (pTop); раскрытие — всегда."""
        cheap, sure = {'act': 'augment', 'tool': ('Orb of Augmentation',)}, {'act': 'essence'}
        low = {'act': 'exalt', 'pTop': craftpath.FLOOR - 0.01}
        high = {'act': 'bone', 'pTop': craftpath.FLOOR}
        reveal = {'act': 'bone', 'reveal': True, 'pTop': 0.01}
        self.assertEqual(self.stub('sell', cond='places'), ((None, 'places'), ['cond3']))
        self.assertEqual(self.stub('sell', pot=False), ((None, 'potential'), ['cond3', 'potential']))
        self.assertEqual(self.stub('sell', step=None)[0], (None, 'nostep'))
        for s in (cheap, sure, high, reveal):
            self.assertEqual(self.stub('sell', step=s), ((s, None), ['cond3', 'potential', 'decide']), s)
        self.assertEqual(self.stub('sell', step=low)[0], (None, 'luck'))

    def test_keep_and_try_without_rung(self):
        """«Оставить» и «попробовать» — шаг окна без условий ступени пути: окно ведёт дальше (условие 3 и потенциал не
        спрашиваются); «попробовать» без своего шага — путь кончен (nostep); «оставить» без своего — шаг ядра."""
        step = {'act': 'augment', 'tool': ('Orb of Augmentation',)}
        for kind in ('keep', 'try'):
            self.assertEqual(self.stub(kind, cond='places', pot=False, ws=step), ((step, None), []), kind)
        self.assertEqual(self.stub('try', ws=None), ((None, 'nostep'), []))
        self.assertEqual(self.stub('keep', ws=None, step=step), ((step, None), ['decide']))

    def targets(self, core, item, side):
        """Строки целей стороны side, что могут лечь на item (свойства — в core.reach)."""
        thing, page, st = core.parts(item)
        return [m for m in craftplan.pool(page, core.ilvl_of(thing), side, st['taken'], 0)
                if {x[0] for x in m.get('st') or ()} & core.reach]

    def test_compare_grows_with_stats(self):
        """Сравнение растёт со статами — на этом стоит оценка потенциала сверху: строка цели (и гибрид), добавленная
        предмету сверх мест верхом броска, ответ против надетого не ухудшает («лучше» остаётся «лучше», «то же» не
        становится «хуже»). Предметы — надетые, белые базы, синие с одной строкой; строки — обеих сторон."""
        core = self.core()
        rank = {'worse': 0, 'same': 1, 'worn': 1, 'better': 2}      # worn — сам надетый: «то же»
        checked, bad = 0, []
        for slot in ('weapon', 'helmet', 'body'):
            key, worn, _bar, white = self.slot(core, slot)
            items = [dict(worn, advanced=True), white]
            for side in craftcore.SIDES:
                for m in self.targets(core, white, side)[::7]:
                    b = craftdesk.with_rec(core.d.cat, dict(white, rarity='magic'), m, None)
                    if b is not None:
                        items.append(dict(b, advanced=True))
            for x in items:
                v0 = rank[core.versus(slot, key, x, worn)]
                for side in craftcore.SIDES:
                    for m in self.targets(core, x, side)[::5]:
                        top = dict(m, st=[[s, craftpath._top(lo, hi), craftpath._top(lo, hi)] for s, lo, hi in m['st']])
                        y = craftdesk.with_rec(core.d.cat, x, top, None)
                        if y is None:
                            continue
                        checked += 1
                        v1 = rank[core.versus(slot, key, dict(y, advanced=True), worn)]
                        if v1 < v0:
                            bad.append((slot, m.get('id'), v0, v1))
        self.assertGreater(checked, 20)
        self.assertEqual(bad, [])

    def test_potential_is_an_upper_bound(self):
        """Потенциал — оценка сверху: заполнение свободных мест строками целей (род — один раз, ступени по уровню
        предмета), что делает предмет лучше надетого, бывает только у предмета с потенциалом. Белые базы и синие с одной
        строкой учебного героя, по 30 случайных заполнений."""
        core = self.core()
        rng = random.Random(7)
        seen = 0
        for slot in ('weapon', 'helmet', 'body'):
            key, worn, _bar, white = self.slot(core, slot)
            items = [white]
            for m in self.targets(core, white, 'P')[::9]:
                b = craftdesk.with_rec(core.d.cat, dict(white, rarity='magic'), m, None)
                if b is not None:
                    items.append(dict(b, advanced=True))
            for x in items:
                pot = craftpath.potential(core, slot, key, x, worn)
                _thing, _page, st = core.parts(x)
                for _n in range(30):
                    y, fams = x, set(st['taken'])
                    for side in craftcore.SIDES:
                        free = 3 - st['used'][side]
                        pool = self.targets(core, x, side)
                        rng.shuffle(pool)
                        for m in pool:
                            if free <= 0:
                                break
                            if fams & set(m.get('fams') or ()):
                                continue
                            new = craftdesk.with_rec(core.d.cat, y, m, None)
                            if new is not None:
                                y, free = dict(new, rarity='rare', advanced=True), free - 1
                                fams |= set(m.get('fams') or ())
                    if core.versus(slot, key, y, worn) == 'better':
                        seen += 1
                        self.assertTrue(pot, (slot, [mm.get('lines') for mm in y.get('mods') or ()]))
        self.assertGreater(seen, 0)

    def test_no_room_no_potential(self):
        """Мест нет (белая база, все шесть — строки, что ни в один стат этапа не идут) и предмет не лучше надетого —
        потенциала нет: оценке нечего добавить."""
        core = self.core()
        seen = 0
        for slot in ('weapon', 'helmet', 'body'):
            key, worn, _bar, white = self.slot(core, slot)
            y, fams = white, set()
            thing, page, _st = core.parts(white)
            for side in craftcore.SIDES:
                free = 3
                for m in craftplan.pool(page, core.ilvl_of(thing), side, frozenset(), 0):
                    if free <= 0:
                        break
                    if {x[0] for x in m.get('st') or ()} & core.reach or fams & set(m.get('fams') or ()):
                        continue
                    new = craftdesk.with_rec(core.d.cat, y, m, None)
                    if new is not None:
                        y, free = dict(new, rarity='rare', advanced=True), free - 1
                        fams |= set(m.get('fams') or ())
            _t, _p, st = core.parts(y)
            if st['used'] != {'P': 3, 'S': 3} or core.versus(slot, key, y, worn) == 'better':
                continue
            seen += 1
            self.assertFalse(craftpath.potential(core, slot, key, y, worn), slot)
        self.assertGreater(seen, 0)

    def test_extra_line_is_junk_only(self):
        """«Лишняя строка» (пункт 2 правила 1в, решение ведущей 05.12) — только строка без пользы на стоящей стороне
        (Core.junk_sides); строка цели слабее той же у надетого (Core.loses) — не стоп."""
        core = self.core()
        weaker = junk = 0
        for slot in ('weapon', 'helmet'):
            key, _worn, _bar, white = self.slot(core, slot)
            thing, page, st = core.parts(white)
            for side in craftcore.SIDES:
                for m in craftplan.pool(page, core.ilvl_of(thing), side, st['taken'], 0)[::3]:
                    blue = craftdesk.with_rec(core.d.cat, dict(white, rarity='magic'), m, None, low=True)
                    if blue is None:
                        continue
                    blue = dict(blue, advanced=True)
                    if core.base_weak(slot, key, blue, core.sure(slot, key, blue)[0] or blue,
                                      core.bar(slot, key, blue)) is not None:
                        continue
                    why = craftpath.cond3_why(core, slot, key, blue)
                    if core.junk_sides(slot, key, blue):
                        junk += 1
                        self.assertEqual(why, 'places')
                    else:
                        weaker += core.loses(slot, key, blue, core.bar(slot, key, blue)['item'])
                        self.assertIsNone(why)
        self.assertGreater(junk, 0)
        self.assertGreater(weaker, 0)

    def test_the_step_of_a_blue_item_is_raw(self):
        """Шаг синего для пути — без отсева исходов по ответу окна (решение ведущей 05.12): его называет само ядро, Core._raw_magic, — его и
        спрашиваем, без подмен: подмена Core.steps не видела, что raw до ядра не доходит. Без raw часть синих шага не получает, и
        путь кончается на полдороге. Белому и жёлтому raw ничего не меняет."""
        core = self.core()
        dead = other = 0
        for slot in ('weapon', 'helmet', 'body'):
            key, _worn, bar, white = self.slot(core, slot)
            thing, page, st = core.parts(white)
            for side in craftcore.SIDES:
                for m in craftplan.pool(page, core.ilvl_of(thing), side, st['taken'], 0)[::4]:
                    blue = craftdesk.with_rec(core.d.cat, dict(white, rarity='magic'), m, None, low=True)
                    if blue is None:
                        continue
                    blue = dict(blue, advanced=True)
                    got, plain = craftpath.step_of(core, slot, key, blue, bar), core.pick(core.steps(slot, key, blue, bar, True), 'magic')
                    self.assertEqual(got, core.pick(core._steps(slot, key, blue, bar, True, raw=True), 'magic'), (slot, m['id']))
                    dead += got is not None and plain is None
                    other += got != plain
            self.assertEqual(craftpath.step_of(core, slot, key, white, bar), core.pick(core.steps(slot, key, white, bar, True), 'normal'))
        self.assertGreater(dead, 0)
        self.assertGreater(other, dead)

    def test_trace_reasons(self):
        """Каждый неудачный путь кончается причиной из WHY; удачный — без причины."""
        core = self.core()
        for slot in ('weapon', 'helmet'):
            key, _worn, bar, white = self.slot(core, slot)
            for path in craftpath.trace(core, slot, key, white, bar, runs=24):
                last = path['moves'][-1]
                if path['ok']:
                    self.assertNotIn('why', last)
                else:
                    self.assertIn(last.get('why'), craftpath.WHY)


class WalkTest(PathCase):
    """Механика хода — без стопов окна (как сборка 2): стопы окна проверяет StopsTest."""

    def setUp(self):
        super().setUp()
        self._stops = craftpath.STOPS
        craftpath.STOPS = False

    def tearDown(self):
        craftpath.STOPS = self._stops
        super().tearDown()

    def test_every_move_is_the_core_step(self):
        """Каждый ход пути — шаг ядра на каноническом предмете своего состояния (те же поля розыгрыша); у хода на удачу
        исход — одна новая строка (раскрытие — на месте нераскрытой, снятие — минус строка) с числом в своей ступени и
        на стороне шага, когда сторона шага задана; удача пути — «лучше» у последнего хода; шагов на удачу — ходы на
        удачу."""
        core = self.core()
        seen = Counter()
        for slot in ('weapon', 'helmet', 'body'):
            key, _worn, bar, white = self.slot(core, slot)
            for item in (white, self.blue(core, white, core.parts(white)[1]['normal'][3]['id'])):
                for run in craftpath.trace(core, slot, key, item, bar, 6):
                    prev, clears = item, 0
                    for mv in run['moves']:
                        s = mv['step']
                        real = craftpath._core_slim(core, slot, key, mv['canon'],
                                                    craftpath.step_of(core, slot, key, mv['canon'], bar))
                        if s is None and real is not None and real['act'] == 'clear' and craftpath.CLEARS is not None:
                            # снятий в пути уже CLEARS: следующее снятие — конец пути
                            self.assertEqual(clears, craftpath.CLEARS)
                            continue
                        self.assertEqual(s, real, (slot, mv['canon'].get('rarity')))
                        if s is None or mv['item'] is None:
                            continue
                        clears += s['act'] == 'clear'
                        seen[s['act']] += 1
                        n0, n1 = len(explicit(prev)), len(explicit(mv['item']))
                        if s['act'] == 'clear':
                            self.assertEqual(n1, n0 - 1)
                        elif s.get('reveal'):
                            self.assertEqual(n1, n0)
                        else:
                            self.assertEqual(n1, n0 + 1, s['act'])
                            m = explicit(mv['item'])[-1]
                            for rng_, vals in zip(m.get('ranges') or (), m.get('values') or ()):
                                for (lo, hi), x in zip(rng_, vals):
                                    self.assertTrue(min(lo, hi) - 1e-9 <= x <= max(lo, hi) + 1e-9,
                                                    (m['lines'], lo, hi, x))
                            # сторона задана: у Сферы возвышения — предзнаменованием, у Сферы усиления синего с одной
                            # строкой — единственным свободным местом
                            fixed = ((s['act'] == 'exalt' and s['tool'][1:2] and s['tool'][1])
                                     or (s['act'] == 'augment' and n0 == 1))
                            if fixed:
                                self.assertEqual(m['gen'], 'prefix' if s['side'] == 'P' else 'suffix', s['act'])
                            if s['act'] == 'bone':
                                self.assertEqual(m.get('how'), 'desecrated')
                            if s['act'] == 'essence':
                                self.assertEqual(m.get('how'), 'crafted')
                        prev = mv['item']
                    last = run['moves'][-1] if run['moves'] else None
                    self.assertEqual(run['ok'], bool(last and last['vs'] == 'better'))
                    lucky = sum(1 for mv in run['moves'] if mv['step'] and mv['step']['act'] in LUCK)
                    self.assertEqual(run['luck'], lucky)
        # на учебном герое путь проходит ловлю, Сферу усиления и кость
        self.assertTrue({'catch', 'augment', 'bone'} <= set(seen), seen)

    def test_clears_in_one_path(self):
        """Снятие очернённого (Предзнаменование света и Сфера отмены) и новая кость — шаг ядра; в одном пути снятий не
        больше CLEARS: следующее снятие — конец пути (дальше игрок не снимает). Скипетр учебного героя: ключ (уровень
        камней приспешников) — суффикс кости, мусорный вариант ядро советует снять."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'weapon')
        keep = craftpath.CLEARS
        try:
            for limit in (None, 1):
                craftpath.CLEARS = limit
                craftpath._STEP.clear()
                most = 0
                for run in craftpath.trace(core, 'weapon', key, white, bar, 8):
                    clears = sum(1 for mv in run['moves'] if mv['step'] and mv['step']['act'] == 'clear')
                    most = max(most, clears)
                    if limit is not None:
                        self.assertLessEqual(clears, limit)
                if limit is None:
                    self.assertGreater(most, 1)         # без предела ядро снимает и снимает
        finally:
            craftpath.CLEARS = keep

    def test_trace_is_the_counted_sample(self):
        """trace — те же пути, что считает chance: удачных среди первых n путей — wins."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'weapon')
        r = craftpath.chance(core, 'weapon', key, white, bar)
        runs = craftpath.trace(core, 'weapon', key, white, bar, r['n'])
        self.assertEqual(sum(x['ok'] for x in runs), r['wins'])
        self.assertAlmostEqual(sum(x['luck'] for x in runs) / float(r['n']), r['luck'])


class DrawTest(PathCase):
    def test_weights_and_rolls(self):
        """Строка — по весам набора; число — равномерно в ступени (целое у целых границ); варианты раскрытия — без
        повтора группы."""
        core = self.core()
        _key, _worn, _bar, white = self.slot(core, 'body')
        thing, page, st = core.parts(white)
        pool = craftplan.pool(page, core.ilvl_of(thing), 'P', st['taken'], 0)
        rng = random.Random(5)
        n = 20000
        got = Counter(craftpath._pick(pool, rng)['id'] for _ in range(n))
        total = float(sum(m['w'] for m in pool))
        for m in pool:
            share = m['w'] / total
            self.assertLess(abs(got[m['id']] / float(n) - share), 4 * (share * (1 - share) / n) ** 0.5 + 1e-3, m['id'])
        for m in pool:
            st0 = [x for x in m.get('st') or () if x[1] is not None and x[2] is not None]
            for _ in range(20):
                x = craftpath.roll(rng, m, self.cat)
                if len(st0) != 1:
                    self.assertIsNone(x)
                    continue
                lo, hi = sorted(st0[0][1:3])
                self.assertTrue(lo <= x <= hi, (m['id'], x))
                if float(lo).is_integer() and float(hi).is_integer():
                    self.assertIsInstance(x, int)
        for _ in range(200):
            opts = craftpath._options(pool, 3, rng)
            self.assertEqual(len(opts), 3)
            fams = [set(m.get('fams') or ()) for m in opts]
            self.assertFalse(any(a & b for i, a in enumerate(fams) for b in fams[i + 1:]))

    def test_a_roll_is_a_number_the_game_rolls(self):
        """Число строки, которое игра пересчитывает (похищение «5–5.9%» — это 500–590 сотых процента), бросается её шагом —
        91 число, а не «5 или 6» и не любая дробь; трети ступени — по этим же броскам. Строка без пересчёта — целые."""
        rec = {'st': [['base_mana_leech_from_physical_attack_damage_permyriad', 5, 5.9]]}
        rng = random.Random(7)
        got = Counter(craftpath.roll(rng, rec, self.cat) for _ in range(9100))
        self.assertEqual(sorted(got), [round(5 + n / 100.0, 2) for n in range(91)])
        self.assertLess(max(got.values()), 160)             # поровну: в среднем по 100
        self.assertEqual([craftpath._third(rec, x, self.cat) for x in (5, 5.3, 5.31, 5.6, 5.61, 5.9, None)], [0, 0, 1, 1, 2, 2, 1])
        self.assertEqual([craftpath._third_val(rec, t, self.cat) for t in range(3)], [5.15, 5.45, 5.75])
        life = {'st': [['base_maximum_life', 10, 14]]}
        self.assertEqual(sorted({craftpath.roll(rng, life, self.cat) for _ in range(200)}), [10, 11, 12, 13, 14])
        self.assertEqual([craftpath._third(life, x, self.cat) for x in range(10, 15)], [0, 0, 1, 1, 2])
        self.assertEqual([craftpath._third_val(life, t, self.cat) for t in range(3)], [10, 12, 14])

    def test_plain_white_one_count(self):
        """Белая база без своих строк — один счёт на (слот, база, уровень предмета): найденная белая с иной подписью
        (качество) считается чистой базой того же вида — то же число и та же память ответа."""
        core = self.core()
        key, _worn, bar, white = self.slot(core, 'helmet')
        found = dict(white, plain=list(white.get('plain') or ()) + [{'text': 'Качество: +20%'}])
        self.assertNotEqual(craftcore.sig(found), craftcore.sig(white))
        self.assertEqual(craftcore.sig(craftpath.plain_white(core, found)), craftcore.sig(white))
        r1 = craftpath.chance(core, 'helmet', key, found, bar)
        size = len(craftpath._PATH)
        r2 = craftpath.chance(core, 'helmet', key, white, bar)
        self.assertEqual(len(craftpath._PATH), size)
        self.assertEqual({k: r1[k] for k in ('p', 'n', 'wins')}, {k: r2[k] for k in ('p', 'n', 'wins')})
        # у синего — свой счёт: свои строки решают
        blue = self.blue(core, white, core.parts(white)[1]['normal'][3]['id'])
        self.assertIs(craftpath.plain_white(core, blue), blue)


class JewelPathTest(PathCase):
    """Кусок 3 работы «Самоцветы»: путь разыгрывает и шаг жидкой эмоции (строка встаёт вместо одного из свойств её
    стороны — поровну) и знает очернённые свойства самоцвета (потенциал)."""
    slots = test_craftcore.JewelTest.slots
    stages = test_craftcore.JewelTest.stages
    worn_jewel = test_craftcore.JewelTest.worn_jewel

    def test_emotion_is_played_as_a_replacement(self):
        c = self.cat
        mt = test_craftcore.mod_text
        item = self.worn_jewel(test_craftcore.jewel([mt(c, 'JewelSpellDamage'), mt(c, 'JewelCurseArea'),
                                                     mt(c, 'JewelCastSpeed'), mt(c, 'JewelMinionResistances')]))
        core = self.core()
        core.may_take = lambda: True            # урон героя посчитан: иначе эмоцию не зовут (craftcore.TAKES)
        s = core.answer('jewel', 'jewel/', item)['step']
        self.assertEqual(s['act'], 'emotion')
        self.assertEqual(craftpath.step_kind(core, s), 'sure')
        self.assertEqual(craftpath.step_kind(core, dict(s, sure=False)), 'luck')
        self.assertEqual(craftpath._slim(core, s)['sure'], True)
        s0 = craftpath.State(item, (), 'rare', item)
        gone = Counter()
        for seed in range(40):
            got, lucky = craftpath._play(core, 'jewel', 'jewel/', s0, craftpath._slim(core, s), random.Random(seed))
            self.assertFalse(lucky)
            mods = explicit(got.item)
            self.assertEqual(len(mods), 4)
            crafted = [m for m in mods if m.get('how') == 'crafted']
            self.assertEqual(len(crafted), 1)
            self.assertEqual(crafted[0].get('gen'), 'prefix')
            left = {' / '.join(m['lines']) for m in mods if m.get('gen') == 'prefix' and m.get('how') != 'crafted'}
            gone[tuple(sorted(left))] += 1
        self.assertEqual(len(gone), 2)          # уходит то один префикс, то другой

    def test_potential_knows_jewel_desecrated_lines(self):
        """Потенциал (оценка сверху) самоцвета видит и его очернённые свойства (craftplan.desecration_lines), а не строки
        владык, которых у самоцветов нет."""
        page = craftplan.page_of(self.cat, craftplan.base_named(self.cat, 'Sapphire'))
        lines = craftplan.desecration_lines(page, 76, 'P')
        self.assertEqual(len(lines), 29)
        self.assertTrue(all(m['id'].startswith('AbyssModJewel') for m in lines))


if __name__ == '__main__':
    unittest.main()
