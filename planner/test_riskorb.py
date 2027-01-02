# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Блок «Рискнуть» (riskorb): что станет с героем от «Божественной сферы» и «Сферы ваал» на надетой вещи. Числа сверяются с полным перебором и с той же
вещью, прочитанной из текста копии. Герой — в уклонении, на картах, на текущих данных игры.
Запуск: python -X utf8 -m unittest planner.test_riskorb"""
import itertools
import json
import math
import os
import random
import re
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import riskorb  # noqa: E402
import test_craftworn as tw  # noqa: E402
from test_craftdesk import item_text  # noqa: E402
from test_craftrunes import BOLT, COLD  # noqa: E402


def said(x):
    return str(i18n.render(x, 'ru'))


class Case(tw.Case):
    def setUp(self):
        super().setUp()
        riskorb._MEM.clear()
        self.addCleanup(riskorb._MEM.clear)

    def coat(self, evade=150, life=100, light=12, rarity='Уникальный', quality=20, more=(), spans=((140, 160), (90, 110))):
        """Уникальный плащ с руной железа: уклонение на нём — база 200 с его же процентами, как его напечатала бы игра."""
        printed = 200 * (1 + (evade + 18) / 100.0) * (1 + quality / 100.0)
        return item_text('Нательные доспехи', rarity, 'Проба', self.cat['lang']['ru']['bases']['Smuggler Coat'], ilvl=70,
                         props=['Качество: +%d%%' % quality] * bool(quality) + ['Уклонение: %d' % round(printed)],
                         extra=[['Гнезда: S S'], ['18% повышение брони, уклонения и энергетического щита (rune)']],
                         mods=['{ Уникальное свойство — Уклонение }\n%d(%d-%d)%% увеличение уклонения' % ((evade,) + spans[0]),
                               '{ Уникальное свойство — Здоровье }\n+%d(%d-%d) к максимуму здоровья' % ((life,) + spans[1]),
                               '{ Уникальное свойство }\n%d(10-20)%% увеличение радиуса обзора' % light, *more])

    def read(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def case(self, slot='body', **pieces):
        """(Desk, счёт блока о вещи места slot)."""
        d = self.own(slot, **pieces)
        return d, riskorb.Case(d, slot, d.keys[slot], d.worn[d.keys[slot]]['item'])

    def better(self, d, key, item):
        """На сколько другой герой (логарифмом), когда на месте key — item."""
        return d.alive({key: item}) - d.alive()


class NumberTest(unittest.TestCase):
    def test_rolls_and_middles(self):
        self.assertEqual(riskorb.steps(3, 6), [3, 4, 5, 6])
        self.assertEqual([round(x, 1) for x in riskorb.steps(3.1, 3.4)], [3.1, 3.2, 3.3, 3.4])
        long = riskorb.steps(1, 1200)
        self.assertEqual((long[0], long[-1]), (1, 1200))
        self.assertLess(len(long), 260)
        self.assertEqual((riskorb.near(158 * 0.78, 158), riskorb.near(3.2 * 1.22, 3.2), riskorb.near(2.5, 1)), (123.0, 3.9, 3.0))
        # дробной середины у целого свойства нет: два соседних числа, а у дробного — одно
        self.assertEqual(riskorb.middles({'st': [['a', 20, 25]]}), [[22], [23]])
        self.assertEqual(riskorb.middles({'st': [['a', 30, 40]]}), [[35]])
        self.assertEqual(riskorb.middles({'st': [['a', 1, 2], ['b', 29, 43]]}), [[1, 36], [2, 36]])
        self.assertEqual(riskorb.middles({'st': [['a', 0.08, 0.17]]}), [[0.125]])

    def test_shares_are_whole_and_honest(self):
        """Что бывает, нулём не зовут; что не всегда — сотней."""
        self.assertEqual([riskorb.whole(p) for p in (0, 0.002, 0.364, 0.997, 1)], [0, 1, 36, 99, 100])

    def test_the_sum_of_independent_rolls(self):
        """Два кубика: прибавки складываются, доли перемножаются."""
        got = riskorb.together([[(1 / 6.0, 0.01 * n) for n in range(1, 7)]] * 2)
        self.assertEqual({round(x, 2): round(36 * p) for x, p in got.items()}, {0.01 * n if n % 10 else n / 100.0: 6 - abs(7 - n) for n in range(2, 13)})
        self.assertAlmostEqual(sum(got.values()), 1)

    def test_between_measured_points(self):
        a, b = riskorb.Gain(0.0, 0.0, 0.0, 0), riskorb.Gain(0.2, -0.1, 0.0, 1)
        got = riskorb.between([10, 11, 12, 14, 20], [10, 20], [a, b])
        self.assertEqual([round(g.survival, 3) for g in got], [0, 0.02, 0.04, 0.08, 0.2])
        self.assertEqual([round(g.damage, 3) for g in got], [0, -0.01, -0.02, -0.04, -0.1])
        self.assertEqual([g.lead for g in got], [0, 0, 0, 0, 1])          # что решает само, по прямой не проводят
        self.assertEqual([len(riskorb.subsets([1, 2, 3, 4], k)) for k in (1, 2, 3)], [4, 6, 4])


class DivineTest(Case):
    def test_other_numbers_are_the_same_item_with_them(self):
        """Вещь с другими бросками — та же, что игра напечатала бы с ними: и строки, и само уклонение."""
        d, c = self.case(body=self.coat())
        for evade, life in ((140, 90), (160, 110), (147, 100)):
            got, _moved = c.spun({(1, 0): [evade], (2, 0): [life]})
            like = self.read(self.coat(evade, life))
            a, b = d.passport(got), d.passport(like)
            self.assertEqual((a['stats'], a['props']), (b['stats'], b['props']), (evade, life))
            self.assertAlmostEqual(self.better(d, c.key, got), self.better(d, c.key, like))
            self.assertEqual([m['values'] for m in got['mods']], [m['values'] for m in like['mods']])

    def test_the_shares_are_those_of_every_pair_of_rolls(self):
        """Доли «лучше» и «хуже» — как у полного перебора 21 × 21 бросков; края — худший и лучший из них."""
        d, c = self.case(body=self.coat(152, 97))
        every = [self.better(d, c.key, c.spun({(1, 0): [a], (2, 0): [b]})[0]) for a, b in itertools.product(range(140, 161), range(90, 111))]
        got = c.divine()
        self.assertAlmostEqual(got['better'], 100.0 * sum(x > riskorb.EVEN for x in every) / len(every), delta=1.5)
        self.assertAlmostEqual(got['worse'], 100.0 * sum(x < -riskorb.EVEN for x in every) / len(every), delta=1.5)
        total, = got['totals']
        self.assertEqual((total['id'], said(total['name']), total['relLo'], total['relHi']),
                         ('survival', 'Выживаемость героя', riskorb.percent(min(every)), riskorb.percent(max(every))))
        self.assertEqual((total['now'], total['lo'], total['hi']), tuple(round(math.exp(d.alive() + x)) for x in (0, min(every), max(every))))

    def test_every_line_has_its_own_weight(self):
        """Вес строки — герой, когда худший или лучший бросок только у неё; больший размах — первым, что итога не двигает — последним."""
        d, c = self.case(body=self.coat(152, 97))
        rows = c.divine()['rolls']
        self.assertEqual([said(r['text']) for r in rows][-1], '12 → 10–20% увеличение радиуса обзора')
        self.assertEqual([(r['now'], r['of'], r['relLo'], r['diff']) for r in rows][-1], (None, None, None, None))
        want = {}
        for name, at, ends in (('Уклонение', 1, (140, 160)), ('Здоровье', 2, (90, 110))):
            want[name] = tuple(riskorb.percent(self.better(d, c.key, c.spun({(at, 0): [x]})[0])) for x in ends)
        self.assertEqual({said(r['text']): (r['relLo'], r['relHi']) for r in rows[:-1]}, want)
        self.assertEqual({said(r['text']): (r['now'], r['lo'], r['hi'], r['unit'], r['of']) for r in rows[:-1]},
                         {'Уклонение': (152, 140, 160, '%', 'survival'), 'Здоровье': (97, 90, 110, '', 'survival')})
        spread = [r['relHi'] - r['relLo'] for r in rows[:-1]]
        self.assertEqual(spread, sorted(spread, reverse=True))

    def test_why_a_line_gives_nothing(self):
        """«+40% брони также применяется к получаемому урону хаосом» у героя без брони: строка говорит «броня героя: 0», а не «на итог не влияет». Броня
        есть или строка берёт другое — прежние слова."""
        desk, line = self.case(body=self.coat())[0], '+40(40-50)% брони также применяется к получаемому урону хаосом'
        item = self.read(item_text('Сапоги', 'Редкий', 'Проба', 'Сапоги из кожи дракона', mods=['{ Префикс "Проба" }\n' + line, '{ Суффикс "Проба" }\n21(20-25)% повышение скорости передвижения']))
        for armour, want in ((0, 'броня героя: 0'), (500, None)):
            d = types.SimpleNamespace(cat=desk.cat, table=desk.table, totals=lambda armour=armour: ({'armour': armour}, {}), game=desk.game, stat_name=desk.stat_name)
            got = [riskorb.Case.idle_of(types.SimpleNamespace(item=item, d=d), n, 0) for n in range(2)]
            self.assertEqual([x and str(i18n.render(x, 'ru')) for x in got], [want, None])

    def test_what_does_not_roll(self):
        """Расколотое свойство, руна и строка без пределов броска остаются как есть; нечему меняться — сферы в блоке нет."""
        fixed = ['{ Расколотое Суффикс "Проба" (Уровень: 1) }\n+30(26-35)% к сопротивлению огню', '{ Префикс "Проба" (Уровень: 1) }\n+90 к максимуму здоровья']
        text = item_text('Перчатки', 'Редкий', 'Проба', self.cat['lang']['ru']['bases']['Spiked Bracers'], ilvl=70, props=['Уклонение: 200'], mods=fixed)
        _d, c = self.case('gloves', gloves=text)
        self.assertEqual([m.get('how') for m in c.item['mods']], ['fractured', None])
        self.assertEqual((c.rolls(), c.divine()), ([], None))

    def test_the_line_of_the_base_and_the_same_property(self):
        """Молния базы и молния свойства: бросают обе, герою они — одно число."""
        ring = item_text('Кольца', 'Редкий', 'Проба', self.cat['lang']['ru']['bases']['Topaz Ring'], ilvl=70,
                         extra=[['{ Собственное свойство — Молния }', '+25(20-30)% к сопротивлению молнии (implicit)']],
                         mods=['{ Суффикс "Проба" (Уровень: 1) }\n+32(31-35)% к сопротивлению молнии'])
        _d, c = self.case('ring', ring=ring)
        row, = c.divine()['rolls']
        self.assertEqual(said(row['text']), 'Молния')
        self.assertEqual((row['now'], row['lo'], row['hi'], row['unit']), (57, 51, 65, '%'))

    def test_a_charm_cell_decides_by_itself(self):
        """Пояс с двумя ячейками из «1–2»: половина бросков отнимает ячейку, и такой пояс хуже, какой бы ни вышла молния."""
        belt = item_text('Пояса', 'Уникальный', 'Проба', self.cat['lang']['ru']['bases']['Rawhide Belt'], ilvl=70,
                         extra=[['{ Собственное свойство — Оберег }', 'Имеет 2(1-2) ячейки для оберегов (implicit)']],
                         mods=['{ Уникальное свойство — Молния }\n+20(20-30)% к сопротивлению молнии'])
        d, c = self.case('belt', belt=belt)
        self.assertEqual(c.divine()['worse'], 0)            # план оберегов не носит — ячейки ему ни к чему
        with mock.patch.object(c, 'apart', lambda new: (0.0, -1 if d.charm_slots(new) < 2 else 0)):
            got = c.divine()
        bolt = [self.better(d, c.key, c.spun({(1, 0): [x]})[0]) for x in range(20, 31)]
        self.assertGreater(min(bolt[1:]), 0)
        self.assertEqual((got['worse'], got['better']), (50, riskorb.whole(0.5 * sum(x > riskorb.EVEN for x in bolt) / 11)))
        row, = [r for r in got['rolls'] if 'чейки' in said(r['text'])]
        self.assertEqual((row['now'], row['lo'], row['hi'], row['of'], row['diff']), (2, 1, 2, None, [-1, 0]))


class VaalTest(Case):
    def test_the_numbers_of_a_unique(self):
        """Все числа уникальной вещи — в одно и то же число раз; вставка и её число прежние."""
        d, c = self.case(body=self.coat(150, 100))
        outs, row = c.times()
        self.assertEqual((len(outs), round(sum(p for p, _x, _l in outs), 6)), (45, 1.0))
        ends = [self.better(d, c.key, self.read(self.coat(a, b, e, spans=((1, 999), (1, 999))))) for a, b, e in ((117, 78, 9), (183, 122, 15))]
        self.assertAlmostEqual(row['ends']['survival'][0], ends[0], 4)
        self.assertAlmostEqual(row['ends']['survival'][1], ends[1], 4)
        self.assertEqual(row['ends']['damage'], (0.0, 0.0))

    def test_an_enchantment_grows_the_item_itself(self):
        """«20% увеличение уклонения» порчи складывается с процентами самой вещи и меняет напечатанное уклонение."""
        d, c = self.case(body=self.coat(150))
        rec, = [r for r in c.spoilt if r['id'] == 'CorruptionLocalIncreasedEvasionRatingPercent1']
        got, _moved = c.spoiled(rec, [20])
        self.assertEqual(d.passport(got)['props']['evasion'], round(200 * (1 + (150 + 18 + 20) / 100.0) * 1.2))
        self.assertEqual((got['mods'][0]['kind'], got['mods'][0]['lines']), ('enchant', ['20% увеличение уклонения']))
        self.assertTrue(all(not r.get('up') for r in c.spoilt))

    def test_the_four_outcomes(self):
        """Доспеху — четыре исхода поровну; «лучше» и «хуже» — их доли вместе, по каждому исходу отдельно."""
        d, c = self.case(body=self.coat())
        got = c.vaal()
        self.assertEqual([said(r['text']) for r in got['rows']], ['Ничего не изменится', 'Все числа вещи ×0,78–1,22', 'Особое свойство', 'Третье гнездо'])
        seen = math.log(1 + riskorb.SEEN)
        parts = [outs for outs, _row in (c.times(), c.enchants(), c.socket())]
        self.assertEqual(got['better'], riskorb.whole(sum(p for outs in parts for p, x, lead in outs if lead > 0 or not lead and x >= seen) / 4))
        self.assertEqual(got['worse'], riskorb.whole(sum(p for outs in parts for p, x, lead in outs if lead < 0 or not lead and x <= math.log(1 - riskorb.SEEN)) / 4))
        self.assertEqual((got['rows'][0]['relLo'], got['rows'][0]['relHi']), (0, 0))
        total, = got['totals']
        self.assertEqual((total['relLo'], total['relHi']), (min(r['relLo'] for r in got['rows']), max(r['relHi'] for r in got['rows'])))
        self.assertIn('руны — можно', said(got['note']))

    def test_the_best_rune_goes_into_the_new_socket(self):
        """Гнездо сверх предела — с лучшей из рун, что падают герою: других таких нет."""
        d, c = self.case(body=self.coat())
        (_p, x, _lead), = c.socket()[0]
        third = craftdesk.sockets.with_socket(self.cat, c.item)
        every = [self.better(d, c.key, d.with_rune(third, a['name'])) for a in self.cat['augments'].values() if a.get('name') and d.insert_falls(a['name'])
                 and (a.get('level') or 0) <= d.level and d._rune_body(a['name'], c.item)]
        self.assertGreater(len(every), 5)
        self.assertAlmostEqual(x, max(every))

    def test_jewellery_has_no_sockets(self):
        """Кольцу гнездо не добавить: этот исход у него — ещё одно «ничего»."""
        _d, c = self.case(ring=self.ring((BOLT, 6, 32), ('life', 8, 130)), slot='ring')
        got = c.vaal()
        self.assertEqual([said(r['text']) for r in got['rows']], ['Ничего не изменится', 'До двух свойств сменятся случайными', 'Особое свойство'])
        self.assertEqual(said(got['note']), 'потом вещь не изменить')
        parts = [c.others()[0], c.enchants()[0]]
        seen = math.log(1 + riskorb.SEEN)
        self.assertEqual(got['better'], riskorb.whole(sum(p for outs in parts for p, x, lead in outs if lead > 0 or not lead and x >= seen) / 4))

    def test_a_soul_core_takes_nothing_away(self):
        """С ядром «порча всегда меняет предмет» исхода «ничего» нет, и остальные — чаще."""
        _d, c = self.case(body=self.coat())
        was = c.vaal()
        with mock.patch.object(c, 'quiet', lambda: 0):
            got = c.vaal()
        self.assertNotIn('Ничего не изменится', [said(r['text']) for r in got['rows']])
        self.assertAlmostEqual(got['better'], was['better'] * 4 / 3.0, delta=1)
        names = [a for a in self.cat['augments'].values() for body in (a.get('on') or {}).values() if riskorb.SURE in (body.get('stats') or ())]
        self.assertEqual(len(names), 4)
        line = self.cat['lang']['ru']['stats'][riskorb.SURE]
        line = line[0] if isinstance(line, list) else line
        text = self.coat().replace('18% повышение брони, уклонения и энергетического щита (rune)', line + ' (rune)')
        self.assertEqual(riskorb.Case(_d, 'body', c.key, self.read(text)).quiet(), 0)

    def test_replaced_properties_are_those_of_direct_draws(self):
        """Свойства жёлтой вещи: доли — как у прямого розыгрыша (уходят одно, два, три — и на их сторону ложится случайное), худший край — без трёх самых
        ценных."""
        gloves = self.piece('gloves', (BOLT, 7, 37), (COLD, 7, 37), ('life', 9, 150), evasion=280)
        d, c = self.case('gloves', gloves=gloves)
        outs, row = c.others()
        self.assertAlmostEqual(sum(p for p, _x, _l in outs), 1)
        rnd, item, seen = random.Random(3), c.item, []
        page, ilvl = d.core.parts(item)[1], d.core.ilvl_of(d.core.parts(item)[0])
        for _ in range(500):
            new, gone = item, rnd.sample(range(3), rnd.randint(1, 3))
            for n in sorted(gone, reverse=True):
                new = craftdesk.without(self.cat, new, n)
            for side in ['S' if item['mods'][n]['gen'] == 'suffix' else 'P' for n in gone]:
                pool = craftplan.pool(page, ilvl, side, d.core.parts(new)[2]['taken'])
                new = craftdesk.with_rec(self.cat, new, rnd.choices(pool, [r['w'] for r in pool])[0]) or new
            seen.append(self.better(d, c.key, new))
        at = math.log(1 + riskorb.SEEN)
        self.assertAlmostEqual(sum(p for p, x, _l in outs if x >= at), sum(x >= at for x in seen) / 500.0, delta=0.07)
        self.assertAlmostEqual(sum(p for p, x, _l in outs if x <= -at), sum(x <= -at for x in seen) / 500.0, delta=0.07)
        bare = item
        for n in (2, 1, 0):
            bare = craftdesk.without(self.cat, bare, n)
        self.assertAlmostEqual(row['ends']['survival'][0], self.better(d, c.key, bare))
        self.assertEqual(said(row['tips']['survival']).count(' · '), 2)

    def test_what_stops_working_is_worse(self):
        """С другой вещью камню не хватит характеристики: стало хуже, что бы ни вышло по расчёту. Не хватало и раньше — вещь ни при чём."""
        d, c = self.case(ring=self.ring((BOLT, 6, 32)), slot='ring')
        strong = c.spun({(0, 0): [40]})[0]
        self.assertEqual(c.gain(strong).lead, 0)
        with mock.patch.object(craftdesk.Desk, 'costs', lambda _d, _s, _k, new: new is strong):
            self.assertEqual(c.gain(strong).lead, -1)
            self.assertEqual(c.gain(strong, [(strong, strong['mods'][0])]).lead, 0)         # строка характеристик не касается — не спрашивают
            c.halts = True
            self.assertEqual(c.gain(strong).lead, 0)


class Hits:
    """Счёт урона для проверок: 1000 и ещё по проценту за каждую единицу строк об уроне от молнии."""
    dmg = mock.Mock(whole=True)

    def rest(self, *_a, **_k):
        return {}, {}

    def dps(self, _key, item, rest=None, quick=False):
        return 1000.0 * (1 + sum(v for m in item['mods'] for text, vals in zip(m['lines'], m['values']) if 'урона от молнии' in text for v in vals) / 100.0)

    def hears(self, _item, m):
        return any('урона от молнии' in text for text in m['lines'])

    def on(self, _key, _classes=()):
        return True

    def sure(self, now, new):
        return now, new, {}

    def times(self, now, new):
        return new / now

    def __str__(self):
        return 'проба'


class DamageTest(Case):
    def test_the_damage_is_a_total_of_its_own(self):
        """Вещь двигает и выживаемость, и урон: итогов два, и каждая строка стоит под своим."""
        gloves = self.coat(152, 97, more=['{ Уникальное свойство — Урон }\n20(10-30)% увеличение урона от молнии'])
        d = self.own('body', body=gloves)
        d.hero = dict(d.hero, meter=Hits())
        c = riskorb.Case(d, 'body', d.keys['body'], d.worn[d.keys['body']]['item'])
        self.assertTrue(c.known)
        got = c.divine()
        self.assertEqual([(t['id'], t['now']) for t in got['totals']], [('survival', round(math.exp(d.alive()))), ('damage', 1200)])
        self.assertEqual((got['totals'][1]['lo'], got['totals'][1]['hi'], got['totals'][1]['relLo'], got['totals'][1]['relHi']), (1100, 1300, -8.3, 8.3))
        rows = [(r['of'], said(r['text'])) for r in got['rolls']]
        self.assertEqual([of for of, _t in rows], ['survival', 'survival', 'damage', None])
        self.assertIn('урона от молнии', rows[2][1])
        vaal = c.vaal()
        self.assertEqual([t['id'] for t in vaal['totals']], ['survival', 'damage'])
        self.assertEqual([said(r['text']) for r in vaal['rows'] if r['of'] == 'damage'], ['Все числа вещи ×0,78–1,22'])
        self.assertEqual(sum(said(r['text']) == 'Ничего не изменится' for r in vaal['rows']), 1)

    def test_a_weapon_without_the_count_is_not_judged(self):
        """Урона героя программа не знает: оружию блока нет, а доспеху — по одной выживаемости."""
        d, c = self.case(body=self.coat())
        self.assertTrue(c.known)
        c.item = dict(c.item, cls_id='Spear')
        self.assertFalse(c.known)
        with mock.patch.object(Hits, 'on', lambda *_a: False):
            d.hero = dict(d.hero, meter=Hits())
            self.assertFalse(riskorb.Case(d, 'body', d.keys['body'], d.worn[d.keys['body']]['item']).known)


class BlockTest(Case):
    def rows(self, slot='body', **more):
        key = self.d.keys[slot]
        return riskorb.rows(self.d, key, dict(self.d.worn[key]['item'], **more))

    def test_only_for_the_finished_item_on_maps(self):
        """Блок — о вещи, чей крафт кончен, и только на картах; осквернённой его нет. Вставки, что ещё не стоят, ему не помеха."""
        d = self.own('body', body=self.coat())
        key = d.keys['body']
        item = d.worn[key]['item']
        self.assertEqual((d.answer('body', key, item, 'worn') or {}).get('kind'), 'next')         # окно зовёт руну
        self.assertEqual(sorted(self.rows()), ['divine', 'vaal'])
        self.assertIsNone(self.rows(corrupted=True))
        with mock.patch.object(d, 'ilvl', craftplan.MAPS_FROM - 1):
            self.assertIsNone(self.rows())
        with mock.patch.object(craftdesk.Desk, 'weighs', lambda _d: False):
            self.assertIsNone(self.rows())
        with mock.patch.object(craftdesk.Desk, 'worn_order', lambda *_a: ({'act': 'anoint'}, None)):
            self.assertIsNone(self.rows())                  # зачарование амулета — тоже крафт
        self.own('body', body=self.coat(quality=0))
        self.assertIsNotNone(self.d.quality_step('body', key, self.d.worn[key]['item']))
        self.assertIsNone(self.rows())                      # качества ещё нет: сначала оно

    def test_a_rare_item_waits_for_its_craft(self):
        """Жёлтая вещь с делом впереди блока не видит; с тем же ответом «готово» — видит."""
        self.own('ring', ring=self.ring((BOLT, 6, 32), ('life', 8, 130)))
        key = self.d.keys['ring']
        item = self.d.worn[key]['item']
        self.assertEqual(self.answer()['kind'], 'next')
        self.assertIsNone(self.rows('ring'))
        core = self.d.worn_core(key)
        for kind, block in (('done', True), ('wait', False), ('change', False), ('no', False)):
            with mock.patch.object(type(core), 'answer', lambda *_a, kind=kind: {'kind': kind}), mock.patch.object(craftdesk.Desk, 'worn_order', lambda *_a: (None, None)):
                self.assertEqual(riskorb.done(self.d, 'ring', key, item, {'kind': 'done' if block else kind}), block, kind)
                self.assertFalse(riskorb.done(self.d, 'ring', key, item, {'kind': 'done', 'replace': True}))
        essence, rune = ({'act': x} for x in ('essence', 'rune'))
        with mock.patch.object(type(core), 'answer', lambda *_a: {'kind': 'done'}):
            for first, block in ((essence, False), (rune, True)):
                with mock.patch.object(craftdesk.Desk, 'worn_order', lambda *_a, first=first: (first, None)):
                    self.assertEqual(riskorb.done(self.d, 'ring', key, item, {'kind': 'next'}), block)

    def test_the_answer_is_counted_once(self):
        """Счёт — раз на вещь и героя; готовый ответ виден без счёта и новому Desk того же состояния."""
        d = self.own('body', body=self.coat())
        key = d.keys['body']
        item = d.worn[key]['item']
        self.assertIs(riskorb.known(d, key, item), riskorb.WAIT)
        got = riskorb.rows(d, key, item)
        with mock.patch.object(riskorb, 'Case', side_effect=AssertionError):
            self.assertIs(riskorb.rows(d, key, item), got)
            again = self.served()
            self.assertIs(riskorb.known(again, key, again.worn[key]['item']), got)
            self.assertIs(riskorb.count(again, key, again.worn[key]['item']), got)          # второе такое же задание — без счёта

    def test_a_failed_count_is_not_asked_again(self):
        """Счёт сорвался — о сбое узнаёт тот, кто считал, а блока у вещи просто нет: каждый показ страницы его заново не начинает. Уступка окну — не сбой:
        такой счёт повторят."""
        d = self.own('body', body=self.coat())
        key = d.keys['body']
        item = d.worn[key]['item']

        class Yield(Exception):
            pass

        def tick():
            raise Yield
        with craftdesk.ticking(tick), self.assertRaises(Yield):
            riskorb.count(d, key, item)
        self.assertIs(riskorb.known(d, key, item), riskorb.WAIT)
        with mock.patch.object(riskorb.Case, 'divine', side_effect=KeyError('проба')), self.assertRaises(KeyError):
            riskorb.count(d, key, item)
        self.assertIsNone(riskorb.known(d, key, item))

    def test_every_language(self):
        """Слова блока — на языке страницы, и ответ целиком уходит странице."""
        self.own('body', body=self.coat())
        key = self.d.keys['body']
        for lang in ('en', 'de', 'es', 'fr', 'ja', 'ko', 'pt', 'th', 'tr'):
            d = self.served(lang)
            riskorb._MEM.clear()
            got = i18n.render(riskorb.rows(d, key, d.worn[key]['item']), lang, self.app.names(lang), plain=True)
            text = json.dumps(got, ensure_ascii=False)
            self.assertIsNone(re.search('[А-Яа-яЁё]', text), (lang, text))


if __name__ == '__main__':
    unittest.main()
