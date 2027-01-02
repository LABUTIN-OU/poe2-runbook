# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Вещь прошлого, более высокого героя в руках нового: её уровень даёт ступени, до которых новый герой не дорос
(craftcore.Core.early), — свойство уровня L требует героя уровня 0,8 × L. Такая ступень выпасть может, а надеть предмет с
ней нельзя: ни шансом удачи, ни шагом дальше она не бывает. Уровень героя — не довод продавать: поможет предмет позже —
«Оставить», с уровнем героя (Desk.ripe).

Страница колец — своя (LINES): веса и ступени заданы здесь, числа проверок сосчитаны вручную; от весов игры, которые
меняются с каждой её версией, проверки не зависят. Герой 31-го уровня в зоне 33-го, на нём кольцо с одной маной; ценит он
здоровье и сопротивление огню.

Запуск: python -X utf8 -m unittest planner.test_craftlevel"""
import json
import os
import random
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import craftplan  # noqa: E402
import i18n  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_invest  # noqa: E402

# свойство игры -> вес. Герою 31-го уровня по уровню здоровье 3 (уровень 16), огонь 3 (24), мана 1 и ловкость 1; рано — здоровье 8
# (54: герой 43-го) и огонь 7 (71: герой 56-го). Мана и ловкость ему ни к чему
# (сила дала бы здоровье)
LINES = {'IncreasedLife3': 100, 'IncreasedLife8': 300, 'IncreasedMana1': 200,
         'FireResist3': 100, 'FireResist7': 100, 'Dexterity1': 200}
EARLY = {'IncreasedLife8', 'FireResist7'}
USEFUL = {'IncreasedLife3', 'IncreasedLife8', 'FireResist3', 'FireResist7'}
LATER = 'крафтить с 43 уровня героя (сейчас 31)'
GREATER = ('Orb of Transmutation', 'Orb of Augmentation', 'Greater Orb of Transmutation', 'Greater Orb of Augmentation')


def said(x):
    """Слова ответа — как их видит игрок."""
    return i18n.render(x, 'ru', {}, plain=True)


class LevelCase(tc.NewDeskCase):
    """Герой 31-го уровня (зона 33-го), на нём белое железное кольцо; страница колец — своя (LINES), без сущностей."""
    slots = [{'id': 'ring', 'name': 'Кольцо', 'classes': ['Ring'], 'gear': 'Ring'}]
    stages = [{'id': 'maps', 'name': 'Карты', 'kind': 'dex_int_armour', 'stats': ['life', 'res_fire']}]
    goals, log_text = [], test_invest.LOG
    RING = 'Железное кольцо'

    def setUp(self):
        self.bare = True        # вещи учебного героя «Крафта» (скипетр, тиара, доспех) здесь не надевают
        super().setUp()
        self.bare = False
        self.page = self.app.catalog['craft']['pages']['Rings']
        self.enterContext(mock.patch.dict(self.page, {'essence': [], 'desecrated': []}))
        self.addCleanup(craftplan._POOL.clear)
        self.every = list(self.page['normal'])
        self.weigh(LINES)
        self.assertEqual({m['id'] for m in self.page['normal']}, set(LINES))
        self.wear(self.ring(ilvl=33))

    def wear(self, text, slot=None):
        if not self.bare:
            super().wear(text, slot)

    def weigh(self, lines):
        """Страница колец: эти свойства с этими весами. Память счёта — заново."""
        self.page['normal'] = [dict(m, w=lines[m['id']]) for m in self.every if lines.get(m['id'])]
        craftplan._POOL.clear()
        tc.forget()

    def falling(self, *names):
        """Герою падают только эти сферы и кости."""
        return mock.patch.object(craftdesk.Desk, 'falls', lambda _d, name: name in names)

    def ring(self, *mods, ilvl=75, rarity=None):
        rarity = rarity or ('Волшебный' if mods else 'Обычный')
        rare = rarity == 'Редкий'
        return tc.item_text('Кольца', rarity, 'Проба' if rare else self.RING, self.RING if rare else None, ilvl=ilvl,
                            mods=[tc.mod_text(self.cat, m) for m in mods])

    def item(self, *mods, **kw):
        self.assertTrue(self.app.take_copy(self.ring(*mods, **kw), ts=300.0))
        return dict(self.app.copied)

    def word(self, d, *mods, light=False, **kw):
        return d.plain_word('ring', 'ring/', self.item(*mods, **kw), **({'light': True} if light else {}))

    def count(self, first, taken=(), early=EARLY, ilvl=75):
        """Шанс удачи синими сферами перебором всех исходов игры: первая сфера берёт строку по весам свободных сторон;
        легла не та и надеть предмет можно — вторая сфера берёт строку другой стороны. first — свободные стороны."""
        pool = [m for m in self.page['normal'] if m['lvl'] <= ilvl]
        total, whole = 0.0, float(sum(m['w'] for m in pool if m['side'] in first))
        for a in pool:
            if a['side'] not in first or a['id'] in early:
                continue
            p = a['w'] / whole
            if a['id'] in USEFUL:
                total += p
            elif len(first) == 2:
                other = [b for b in pool if b['side'] != a['side']]
                total += p * sum(b['w'] for b in other if b['id'] in USEFUL - set(early)) / float(sum(b['w'] for b in other))
        return total


class EarlyTest(LevelCase):
    """Какая ступень рано и чего она отнимает."""

    def test_what_is_early(self):
        """Рано — свойство, что требует героя выше нынешнего И выше уровня, которого предмет уже требует сам: на вещи не по
        уровню герою (база) ступени, что её требований не поднимают, — в счёт. Уровень героя не известен — не рано."""
        d = self.desk()
        self.assertEqual((d.level, d.ilvl), (31, 33))
        item, by = self.item(), {m['id']: m for m in self.page['normal']}
        self.assertEqual({k for k, m in by.items() if d.core.early(item, m)}, EARLY)
        self.assertEqual({k for k, m in by.items() if d.core.early(item, m, 43)}, {'FireResist7'})
        self.assertEqual({k for k, m in by.items() if d.core.early(item, m, 42)}, EARLY)
        self.assertEqual(d.core.ripens(item), [43, 56])
        self.assertAlmostEqual(d.core.early_share(item), 0.4)
        self.assertAlmostEqual(d.core.early_share(item, 'P'), 0.5)
        for asks, want in ((42, EARLY), (43, {'FireResist7'}), (56, set())):
            with mock.patch.object(d.core, 'asks', lambda _item, n=asks: n):
                self.assertEqual({k for k, m in by.items() if d.core.early(item, m)}, want, asks)
        d.level = None
        self.assertEqual((d.core.early_share(item), d.core.ripens(item)), (0.0, []))

    def test_what_the_item_asks_for_itself(self):
        """Требование предмета — наибольшее из строки «Требуется» его копии и уровня базы."""
        d = self.desk()
        level = next(b['level'] for b in self.cat['bases'].values() if b['name'] == 'Iron Ring')
        self.assertEqual(d.core.asks(self.item()), max(1, level))
        self.assertTrue(self.app.take_copy(self.ring().replace('Требуется: Уровень 1', 'Требуется: Уровень 52'), ts=301.0))
        item = dict(self.app.copied)
        self.assertEqual(d.core.asks(item), 52)
        self.assertEqual({m['id'] for m in self.page['normal'] if d.core.early(item, m)}, {'FireResist7'})

    def test_a_line_not_worn_gives_nothing(self):
        """Строка не по уровню — ни целью шага, ни пользой: ноль, без сравнения."""
        d = self.desk()
        item, by = self.item(), {m['id']: m for m in self.page['normal']}
        self.assertEqual(d.core.line('ring', 'ring/', item, by['IncreasedLife8'])['cls'], 0)
        self.assertGreater(d.core.line('ring', 'ring/', item, by['IncreasedLife3'])['cls'], 0)
        bar = d.worn['ring/']['item']
        for work in (True, False):          # предмет в работе — и находка, чью цель меряют против планки
            aim = {rec['id'] for side in 'PS' for rec, _g in d.core.aim('ring', 'ring/', item, side, bar, work, 0)}
            self.assertEqual(aim, USEFUL - EARLY, work)


class ChanceTest(LevelCase):
    """«ПОПРОБОВАТЬ N%» — шанс того, что герой наденет сейчас."""

    def test_by_hand(self):
        """Белое кольцо 75-го уровня: здоровье 3 и огонь 3 — по 10%, мана 20% и дальше огонь 3 (100 из 400), ловкость 20% и
        дальше здоровье 3 (100 из 600) — 28,3%. Синее с маной — 25%. Прежний счёт брал и здоровье 8, и огонь 7: 83% и 50%."""
        d = self.desk()
        white, mana = self.word(d), self.word(d, 'IncreasedMana1')
        self.assertEqual((white['kind'], mana['kind']), ('try', 'try'))
        self.assertAlmostEqual(white['p'], 0.1 + 0.1 + 0.2 / 4 + 0.2 / 6, places=9)
        self.assertAlmostEqual(mana['p'], 0.25, places=9)
        with mock.patch.object(craftcore.Core, 'early', lambda *a, **k: False):
            tc.forget()
            d = self.desk()
            self.assertAlmostEqual(self.word(d)['p'], 0.6 + 0.2 / 2 + 0.2 * 2 / 3, places=9)
            self.assertAlmostEqual(self.word(d, 'IncreasedMana1')['p'], 0.5, places=9)

    def test_every_outcome_counted(self):
        """Тот же шанс перебором всех исходов — и для героя, что дорос до части ступеней, и у вещи пониже."""
        d = self.desk()
        for level, early in ((None, EARLY), (43, {'FireResist7'}), (56, set())):
            for ilvl in (60, 75):
                for mods, first in (((), 'PS'), (('IncreasedMana1',), 'S'), (('Dexterity1',), 'P')):
                    h = self.word(d.for_level(level) if level else d, *mods, ilvl=ilvl)
                    want = self.count(first, early=early, ilvl=ilvl)
                    if want >= craftdesk.DEAR_FLOOR:
                        self.assertEqual(h['kind'], 'try', (level, ilvl, mods))
                        self.assertAlmostEqual(h['p'], want, places=9, msg=str((level, ilvl, mods)))
                    else:
                        self.assertEqual(h['kind'], 'sell', (level, ilvl, mods))

    def test_an_item_of_his_own_zone_as_before(self):
        """Вещь, что падает герою там, где он играет: ступеней не по уровню у неё нет — слово и шанс прежние."""
        now = [self.word(self.desk(), *mods, ilvl=ilvl) for mods in ((), ('IncreasedMana1',), ('Dexterity1',)) for ilvl in (30, 33)]
        with mock.patch.object(craftcore.Core, 'early', lambda *a, **k: False):
            tc.forget()
            was = [self.word(self.desk(), *mods, ilvl=ilvl) for mods in ((), ('IncreasedMana1',), ('Dexterity1',)) for ilvl in (30, 33)]
        self.assertEqual([(h['kind'], h.get('p'), said(h['why'])) for h in now], [(h['kind'], h.get('p'), said(h['why'])) for h in was])
        self.assertAlmostEqual(now[0]['p'], self.count('PS', ilvl=30), places=9)

    def test_the_first_orb_may_stop_the_second(self):
        """Ловля на белой базе (craftplan.catch_both): строка не по уровню легла первой — вторую сферу на предмет не тратят."""
        good = lambda m: m['id'] in USEFUL - EARLY          # noqa: E731
        early = lambda m: m['id'] in EARLY                  # noqa: E731
        p_t, p, miss = craftplan.catch_both(self.page, 75, good, 0, 0, early)
        self.assertAlmostEqual(p_t, 0.2)
        self.assertAlmostEqual(p, self.count('PS'))
        self.assertAlmostEqual(miss, 0.4)                   # мана и ловкость — после них нужна Сфера усиления
        p_t, p, miss = craftplan.catch_both(self.page, 75, good, 0, 0)
        self.assertAlmostEqual(p, 0.2 + (0.2 + 0.3) / 4 + (0.2 + 0.1) / 6)
        self.assertAlmostEqual(miss, 0.8)

    def test_the_lines_of_the_step_add_up(self):
        """Строки «если выпадет» — те же исходы. У синего одна сторона, и строка — весь его шанс. У белого здоровье — 100 из
        600, но не когда первым лёг ранний огонь 7 (100 из 1000 — вторую сферу не тратят): 15%; огонь — 100 из 400, но не
        после раннего здоровья 8 (300 из 1000): 17,5%."""
        d = self.desk()
        lines = lambda *mods: [(x['text'], x['odds']) for x in said(d.hold_step(self.item(*mods), self.word(d, *mods)))['lines']]   # noqa: E731
        self.assertEqual([odds for _text, odds in lines('IncreasedMana1')], ['25%'])
        self.assertIn('огню', lines('IncreasedMana1')[0][0])
        self.assertEqual(sorted(odds for _text, odds in lines()), ['15%', craftdesk.luck_words(0.175)])

    def test_a_dear_step_after_the_regal_orb(self):
        """Сфера царей добавляет случайное свойство: ступень не по уровню отнимает у предмета и удачу Сферы возвышения. Синее
        с маной и ловкостью, свободны по два места, в наборе 600; число шага — здоровье, первое по важности. Герой 43-го:
        здоровье — 400, рано один огонь 7 (100) — 5/6 × 4/6. Нынешнему — 1/3 × 1/6: шага нет."""
        d = self.desk()
        for level, want in ((43, 5 / 6.0 * 4 / 6.0), (None, None)):
            e = d.for_level(level) if level else d
            item = self.item('IncreasedMana1', 'Dexterity1')
            with self.falling('Regal Orb', 'Exalted Orb'), mock.patch.object(e.core, 'sells', lambda *a: False):
                dear = e._dear('ring', 'ring/', item)
            if want is None:
                self.assertIsNone(dear)
                continue
            self.assertTrue(dear['regal'])
            self.assertAlmostEqual(dear['p'], want, places=9)


    def test_a_base_kept_for_its_free_places(self):
        """На герое синее с одной маной: белому после Сферы превращения свободных мест больше — «оставить», но сфера может
        положить строку не по уровню: 400 из 1000 — «ПОПРОБОВАТЬ 60%». Рано почти всё (здоровье 8 — 3000 из 3700) — 16%,
        меньше порога: сейчас сферу не тратят, база ждёт 43-го уровня."""
        self.wear(self.ring('IncreasedMana1', ilvl=33))
        h = self.word(self.desk())
        self.assertEqual((h['kind'], round(h['p'], 9)), ('try', 0.6))
        self.weigh(dict(LINES, IncreasedLife8=3000))
        d = self.desk()
        h = self.word(d)
        self.assertEqual((h['kind'], said(h['why'])), ('sell', 'шанс синими сферами 16%'))
        h = d.hold_word('ring', 'ring/', self.item())
        self.assertEqual((h['kind'], h.get('ripe'), said(h['why']).split(' · ')[0]), ('keep', 43, LATER))

    def test_a_senior_orb_that_lays_early_lines(self):
        """Старшая ступень сферы кладёт старшие строки, а они герою рано: белому кольцу 60-го уровня обычные сферы — 33%
        (по 100 из 900 сразу, мана и ловкость — вторая сфера), Большие — 21%. Шаг и слово — обычными."""
        with self.falling(*GREATER):
            d = self.desk()
            item, bar = self.item(ilvl=60), d.worn['ring/']['item']
            step = next(s for s in d.core.steps('ring', 'ring/', item, bar, True) if s['act'] == 'catch')
            h = self.word(d, ilvl=60)
        want = (100 + 100 + 200 * 100 / 300.0 + 200 * 100 / 600.0) / 900
        self.assertEqual(step['tool'], ['Orb of Transmutation', 'Orb of Augmentation'])
        self.assertAlmostEqual(step['p'], want, places=9)
        self.assertAlmostEqual(h['p'], want, places=9)

    def test_the_grey_later_line(self):
        """Серая строка «позже»: Большая Сфера усиления падает с 46-го уровня — герой уже дорос до здоровья 8, до огня 7 ещё
        нет. Здоровье (число шага): 300 из 900 сразу, ловкость и холод 5 (герою 40-го — к тому уровню он дорос) — 300 из 900
        и дальше 300 из 500."""
        self.weigh(dict(LINES, ColdResist5=100))
        d = self.desk()
        item = self.item()
        step = next(s for s in d.core.steps('ring', 'ring/', item, d.worn['ring/']['item'], True) if s['act'] == 'catch')
        later = d.core.detail(dict(step), 'ring', 'ring/', item)['later']
        self.assertEqual(later['drop'], 46)
        self.assertAlmostEqual(later['p'], 300 / 900.0 + 300 / 900.0 * 300 / 500.0, places=9)

    def test_the_quick_count_picks_the_same_orb(self):
        """Быстрый счёт (light) отбрасывает старшую ступень сферы по границе шанса — выбор и шанс те же, что у полного: разные
        веса, вещи и уровни героя."""
        rng = random.Random(7)
        with self.falling(*GREATER):
            for _n in range(12):
                self.weigh({k: rng.choice((20, 100, 300, 900)) for k in LINES})
                d = self.desk()
                for level in (None, 43):
                    e = d.for_level(level) if level else d
                    for mods in ((), ('IncreasedMana1',), ('Dexterity1',)):
                        full, quick = self.word(e, *mods), self.word(e, *mods, light=True)
                        self.assertEqual((full['kind'], full.get('p'), said(full['why'])), (quick['kind'], quick.get('p'), said(quick['why'])),
                                         ({m['id']: m['w'] for m in self.page['normal']}, level, mods))


class LaterTest(LevelCase):
    """Уровень героя — не довод продавать (правило автора: «когда-то же я дойду»)."""

    def test_keep_until_the_level(self):
        """Синее с ловкостью: здоровье 3 — 100 из 600, 17% — сейчас сферу не тратят. С 43-го уровня героя здоровье 8 ему по
        уровню — 400 из 600: «ПОЗЖЕ», с какого уровня — сказано. Прежний счёт звал пробовать сейчас: 67%."""
        d = self.desk()
        item = self.item('Dexterity1')
        self.assertEqual(self.word(d, 'Dexterity1')['kind'], 'sell')
        h = d.hold_word('ring', 'ring/', item)
        self.assertEqual((h['kind'], h['ripe'], h['by']), ('keep', 43, None))
        self.assertEqual(said(h['why']), LATER + ' · синими сферами и сущностью может стать лучше')
        self.assertEqual([self.word(d.for_level(n), 'Dexterity1')['kind'] for n in (31, 42, 43, 56)], ['sell', 'sell', 'try', 'try'])

    def test_the_least_level_that_helps(self):
        """Уровень в ответе — наименьший, с которого слово перестаёт быть «Продать», сколько бы ступеней ни ждало; не помогает
        ни один — «Продать». Разные веса — сверено с перебором всех уровней."""
        rng, seen = random.Random(3), set()
        for _n in range(16):
            self.weigh(dict({k: rng.choice((20, 100, 900, 3000)) for k in LINES}, FireResist3=rng.choice((0, 20)),
                            FireResist5=rng.choice((0, 100, 900))))
            d = self.desk()
            for mods in ((), ('IncreasedMana1',), ('Dexterity1',)):
                item = self.item(*mods)
                if self.word(d, *mods)['kind'] != 'sell':
                    continue
                h = d.hold_word('ring', 'ring/', item)
                want = next((n for n in d.core.ripens(item) if self.word(d.for_level(n), *mods)['kind'] != 'sell'), None)
                self.assertEqual((h['kind'], h.get('ripe')), ('keep' if want else 'sell', want), (mods, _n))
                seen.add(want)
        self.assertGreater(len(seen), 2, seen)

    def test_the_level_that_is_worth_waiting_for(self):
        """Падают две ступени синих сфер — «попробовать» и с малым шансом. Уровень в ответе — с которого шанс от 20%: с 38-го
        герою по уровню огонь 5 — 4%, с 43-го и здоровье 8 — больше половины. Не будет такого ни на каком — уровень
        первого шанса. Надетое — того же уровня, что вещь: мест под полезное у них поровну."""
        self.wear(self.ring(ilvl=60))
        for life, fire6, want in ((3000, 0, 43), (0, 50, 38)):
            self.weigh({'IncreasedMana1': 900, 'Dexterity1': 900, 'IncreasedLife8': life, 'FireResist5': 100, 'FireResist6': fire6})
            with self.falling(*GREATER):
                d = self.desk()
                item = self.item(ilvl=60)
                self.assertEqual(self.word(d, ilvl=60)['kind'], 'sell')
                then = {n: self.word(d.for_level(n), ilvl=60)['p'] or 0.0 for n in (38, 43)}
                self.assertTrue(0 < then[38] < craftdesk.DEAR_FLOOR, then)
                self.assertEqual(then[43] >= craftdesk.DEAR_FLOOR, bool(life), then)
                self.assertEqual(d.hold_word('ring', 'ring/', item)['ripe'], want, then)

    def test_a_small_chance_now_stays_a_number(self):
        """Шанс синими сферами мал, но есть, — «попробовать» с честным числом, как и прежде: число видно, решает игрок.
        «С уровня» встаёт только на место «продать» — и тогда полный крафт сейчас не считают."""
        self.weigh(dict(LINES, IncreasedLife8=3000))
        with self.falling(*GREATER), mock.patch.object(craftdesk.Desk, 'path_rung', lambda *a: None):
            d = self.desk()
            h = d.hold_word('ring', 'ring/', self.item(ilvl=60))
            self.assertEqual((h['kind'], h.get('ripe')), ('try', None))
            self.assertTrue(0 < h['p'] < craftdesk.DEAR_FLOOR, h['p'])
        tc.forget()
        d = self.desk()
        with mock.patch.object(craftdesk.Desk, 'path_rung', side_effect=AssertionError('путь не нужен')):
            self.assertEqual(d.hold_word('ring', 'ring/', self.item('Dexterity1'))['ripe'], 43)

    def test_nothing_to_do_until_then(self):
        """Блок о крафте у такой вещи — одна причина, строк шага нет, хотя верный шаг (сущность) у вещи бывает."""
        d = self.desk()
        step = [{'label': 'даёт', 'text': 'сущность'}]
        with mock.patch.object(craftdesk.Desk, 'keep_rows', lambda *a: list(step)):
            a = said(d.answer('ring', 'ring/', self.item('Dexterity1'), 'worse'))
        self.assertEqual((a['answer'], [r['text'] for r in a['rows']]), ('Позже', [a['why']]))
        self.assertTrue(a['why'].startswith(LATER), a['why'])

    def test_what_no_level_helps_is_sold(self):
        """Префикс занят маной, суффикс — ловкостью: сферам места нет ни на каком уровне — «Продать», как прежде."""
        d = self.desk()
        h = d.hold_word('ring', 'ring/', self.item('IncreasedMana1', 'Dexterity1'))
        self.assertEqual((h['kind'], h.get('ripe'), h.get('by')), ('sell', None, None))

    def test_the_top_level_is_the_count_without_the_rule(self):
        """Герой, доросший до всех ступеней вещи, — тот же счёт, что без правила об уровне: слово, шанс, причина."""
        d = self.desk()
        shapes = [((), 60), ((), 75), (('IncreasedMana1',), 75), (('Dexterity1',), 75), (('IncreasedMana1', 'Dexterity1'), 75)]
        top = [self.word(d.for_level(56), *mods, ilvl=n) for mods, n in shapes]
        with mock.patch.object(craftcore.Core, 'early', lambda *a, **k: False):
            tc.forget()
            free = [self.word(self.desk(), *mods, ilvl=n) for mods, n in shapes]
        key = lambda h: (h['kind'], round(h.get('p') or 0.0, 9), said(h['why']))          # noqa: E731
        self.assertEqual([key(h) for h in top], [key(h) for h in free])

    def test_the_shared_memory_does_not_mix_levels(self):
        """Счёт для старшего героя берёт готовые сравнения этого (они от уровня не зависят), ответы — свои: в любом порядке и
        рядом с нынешним — то же, что у нового счёта с пустой памятью."""
        shapes = [((), 75), (('IncreasedMana1',), 75), (('Dexterity1',), 75), ((), 60)]
        key = lambda h: (h['kind'], round(h.get('p') or 0.0, 9), said(h['why']))          # noqa: E731
        clean = {}
        for level in (None, 43, 56):
            for mods, n in shapes:
                tc.forget()
                d = self.desk()
                clean[level, mods, n] = key(self.word(d.for_level(level) if level else d, *mods, ilvl=n))
        self.assertGreater(len(set(clean.values())), 5, clean)          # ответы уровней и вещей — разные
        for order in ((None, 43, 56), (56, 43, None), (43, None, 56, 43, None)):
            tc.forget()
            d = self.desk()
            for level in order:
                for mods, n in shapes:
                    got = key(self.word(d.for_level(level) if level else d, *mods, ilvl=n))
                    self.assertEqual(got, clean[level, mods, n], (order, level, mods, n))
        self.assertIs(d.for_level(43), d.for_level(43))
        # вещь, что уводит с собой другую (двуручное — вторую руку), меряется против пары и на уровне старшего героя: у такого
        # счёта — свои старшие, хотя уровень тот же
        pair = d.for_gone(['ring2/'])
        self.assertEqual((d.for_level(43).core.gone, pair.for_level(43).core.gone), ((), ('ring2/',)))
        self.assertEqual((d.for_level(43).gone, pair.for_level(43).gone), ((), ('ring2/',)))
        self.assertEqual((d.level, d.for_level(43).level, d.grade_at, d.for_level(43).grade_at), (31, 31, None, 43))


class PathTest(LevelCase):
    """Полный крафт (craftpath): легла строка не по уровню — конец пути, удачи в нём нет."""

    def walks(self, *mods, n=200, level=None, **kw):
        d = self.desk()
        d = d.for_level(level) if level else d
        item = dict(self.item(*mods, **kw), advanced=True)
        craftpath._PATH.clear()
        craftpath._STEP.clear()
        return craftpath.trace(d.core, 'ring', 'ring/', item, d.worn['ring/']['item'], n)

    def early_in(self, item, early=EARLY):
        """Есть ли на предмете строка не по уровню: число её ступени — выше любой ступени по уровню."""
        tiers = {m['st'][0][0]: m['st'][0] for m in self.page['normal'] if m['id'] in early}
        return any(tiers.get(st) and v[0] >= tiers[st][1] for m in item.get('mods') or () if m.get('kind') == 'explicit'
                   for st, v in zip(m.get('stats') or (), m.get('values') or ()))

    def test_an_early_line_ends_the_path(self):
        """Белое кольцо 75-го уровня, 200 путей: удачных — около 28 из 100 (сочтено вручную в ChanceTest), строка не по
        уровню — всегда последний ход и всегда неудача."""
        runs = self.walks()
        ended = [r for r in runs if r['moves'] and r['moves'][-1].get('why') == 'level']
        self.assertGreater(len(ended), 40)
        self.assertFalse(any(r['ok'] for r in ended))
        self.assertFalse(any(mv.get('why') == 'level' for r in runs for mv in r['moves'][:-1]))
        self.assertLess(abs(sum(r['ok'] for r in runs) / 200.0 - self.count('PS')), 4 * (0.2833 * 0.7167 / 200) ** 0.5)

    def test_only_early_lines_end_it_at_once(self):
        """Всё полезное герою рано — считать пути незачем: надеваемым предмет лучше надетого не станет ничем."""
        self.weigh({'IncreasedLife8': 300, 'IncreasedMana1': 200, 'Dexterity1': 200, 'FireResist7': 100})
        d = self.desk()
        item = dict(self.item(), advanced=True)
        for level, why in ((None, 'potential'), (56, None)):
            e = d.for_level(level) if level else d
            got = craftpath.chance(e.core, 'ring', 'ring/', item, d.worn['ring/']['item'])
            self.assertEqual((got['why'], got['p'] > 0), (why, why is None), level)

    def test_a_grown_hero_and_his_own_zone(self):
        """Герою, что дорос, и на вещи его зоны таких концов нет: пути — те же, что без правила об уровне."""
        for kw in ({'level': 56}, {'ilvl': 30}):
            now = self.walks(**kw)
            self.assertFalse(any(mv.get('why') == 'level' for r in now for mv in r['moves']), kw)
            with mock.patch.object(craftcore.Core, 'early', lambda *a, **k: False):
                tc.forget()
                was = self.walks(**dict(kw, level=None))
            tc.forget()
            self.assertEqual([(r['ok'], r['luck']) for r in now], [(r['ok'], r['luck']) for r in was], kw)


    def test_a_bone_offers_a_choice(self):
        """Кость кладёт на выбор строки разных свойств (вещь 60-го уровня: обглоданной кости выше 64-го нельзя). На префиксе
        это здоровье 8 и мана: здоровье герою рано — берут ману, с ней предмет ещё можно надеть. На суффиксе — огонь 3: удача."""
        self.weigh({'IncreasedLife8': 300, 'IncreasedMana1': 200, 'Dexterity1': 200, 'FireResist3': 200})
        with self.falling('Gnawed Collarbone'), mock.patch.object(craftpath, 'STOPS', False):
            runs = self.walks('Dexterity1', rarity='Редкий', ilvl=60, n=60)
        self.assertTrue(all(r['moves'][0]['step']['act'] == 'bone' for r in runs))
        self.assertFalse(any(mv.get('why') == 'level' for r in runs for mv in r['moves']))
        self.assertTrue(0 < sum(r['ok'] for r in runs) < 60)


class WindowTest(LevelCase):
    """Окно F2: слово, причина и уровень — игроку."""

    def window(self, *mods, **kw):
        self.item(*mods, **kw)
        end = time.monotonic() + 30         # полный путь считается в фоне
        while True:
            with self.app.cond:
                cp = json.loads(self.app.view_json('ru'))['copy']
            if not cp.get('pending') or time.monotonic() > end:
                return cp
            time.sleep(0.02)

    def test_keep_with_the_level(self):
        cp = self.window('Dexterity1')
        self.assertEqual((cp['answer']['kind'], cp['answer']['by']), ('keep', None))
        self.assertEqual(cp['answer']['why'], LATER + ' · синими сферами и сущностью может стать лучше на 5% и больше')
        a = cp['rows'][0]['answer']
        self.assertEqual((a['kind'], a['ripe'], a.get('step')), ('keep', 43, None))         # делать с ней сейчас нечего

    def test_try_with_the_right_chance(self):
        """По итогу героя кольцо делает удачным только здоровье: огонь 3 прибавляет 2%, меньше, чем стоит сфер. Здоровье 3 —
        300 из 1200 первой сферой и 300 из 800 второй, когда первой легла ловкость (200) или огонь 3 (100) — 34%."""
        self.weigh(dict(LINES, IncreasedLife3=300))
        cp = self.window()
        self.assertEqual((cp['answer']['kind'], cp['answer']['oddsText'], cp['answer'].get('by')), ('try', '34%', None))

    def test_the_bench_offers_nothing_to_do_now(self):
        """«Верстак»: то же слово с уровнем, шага и пути «дальше» нет."""
        self.window('Dexterity1')
        with self.app.cond:
            table = json.loads(self.app.craft_json('ru'))['table']
        self.assertEqual((table['found']['kind'], table['found']['why'].split(' · ')[0]), ('keep', LATER))
        self.assertIsNone(table['found'].get('step'))
        self.assertIsNone(table.get('next'))

    def test_what_can_be_done_now_goes_first(self):
        """Из нескольких мест окно говорит о том, где есть что сделать сейчас; «с уровня» — после «попробовать» (кроме
        шанса полного крафта меньше 20%: у одной вещи порядок тот же), перед
        «продать»; из двух таких — меньший уровень."""
        later = lambda n: {'kind': 'keep', 'ripe': n, 'why': 'позже', 'by': 'с %d' % n}        # noqa: E731
        tries, keep = {'kind': 'try', 'odds': 0.3, 'oddsText': '30%', 'why': 'шанс'}, {'kind': 'keep', 'why': 'сейчас'}
        sell = {'kind': 'sell', 'why': 'не лучше'}

        def word(*answers, pick=0):
            rows = [{'row': 'r%d' % n, 'slot': 'ring', 'answer': a} for n, a in enumerate(answers)]
            got = self.app._answer_window({'rows': rows, 'pick': 'r%d' % pick}, None, None, item={})
            return got['kind'], got['row'], got.get('by')
        self.assertEqual(word(later(43), tries), ('try', 'r1', None))
        self.assertEqual(word(later(43), keep), ('keep', 'r1', None))
        self.assertEqual(word(sell, later(43)), ('keep', 'r1', 'с 43'))
        self.assertEqual(word(later(56), later(43)), ('keep', 'r1', 'с 43'))
        self.assertEqual(word(later(43), later(43), pick=1), ('keep', 'r1', 'с 43'))
        self.assertEqual(word(sell, sell)[0], 'sell')
        few, full = dict(tries, odds=0.05), dict(tries, odds=0.05, path=True)
        self.assertEqual(word(later(43), few), ('try', 'r1', None))
        self.assertEqual(word(later(43), full), ('keep', 'r0', 'с 43'))
        self.assertEqual(word(later(43), dict(full, odds=0.2)), ('try', 'r1', None))
        self.assertEqual(word(full, sell), ('try', 'r0', None))


if __name__ == '__main__':
    unittest.main()
