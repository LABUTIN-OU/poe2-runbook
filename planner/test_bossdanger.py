# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Опасность боссов для героя (planner/bossdanger.py) на файле ударов каталога (catalog/data/<версия>/bosses.json.gz).

Случаи — те, что в макете 2 (work/bestiary/program-mock/cases.json, правила — шапка его tools/make_mock.py): числа героя
и ожидаемые числа ударов переписаны сюда, чтобы проверка не зависела от папки макета.

Запуск: python -X utf8 -m unittest planner.test_bossdanger"""
import gzip
import itertools
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bossdanger as bd  # noqa: E402
import gamedata  # noqa: E402
import pinned  # noqa: E402
import server  # noqa: E402

# числа случаев — макета и окна игры на данных 0.5.5.10: каталог этой версии по её папке (pinned), нет её — пропуск
CAT = pinned.catalog(HERE.parent)
DATA = bd.load(CAT)
# текущий каталог: правила раздела целиком (испытания, храм, контент карт) и сверка с сайтом — на нём; нет его — пропуск
NOW_CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
NOW = bd.load(NOW_CAT)


def hero(life, es, armour, fire, cold, lightning, chaos):
    return bd.hero_of({'life': life, 'es': es, 'armour': armour, 'res_fire': fire, 'res_cold': cold,
                       'res_lightning': lightning, 'res_chaos': chaos},
                      {'res_fire': 75, 'res_cold': 75, 'res_lightning': 75, 'res_chaos': 75})


def kinds_of(data, h, level, st=None):
    """Сколько боссов тира какого вида — без одного числа (stage_danger)."""
    return {k: v for k, v in bd.stage_danger(data, h, level, st).items() if k != 'risk'}


# герои макета: нынешний на карте «Кораллы» (T1), герой 17 уровня в «Шахте Маудун», герой 82 уровня за секунду до гибели
H61 = hero(956, 551, 533, 25, 0, 52, 0)
H17 = hero(377, 42, 86, 21, 8, -10, 0)
H82 = hero(1313, 3817, 914, 79, 98, 98, 25)
# он же в «Одеянии истока» (числа Desk.totals со сменой, макет)
H61_ROBE = hero(939, 1543, 294, 5, 14, 38, 0)

# (слаг, уровень боя, герой): уровень, сколько ударов какого вида, строки (ключ удара, число по герою, процент, вид,
# почему «может убить», единица) — «убьёт», «может убить», «не убьёт», внутри по убыванию процента. Удары — те же,
# что в макете 2, а броню он считал с числом 12: в игре 10 (bossdanger.ARMOUR), и физические удары здесь чуть слабее его;
# вид — по правилам задания work/bestiary/TASK-boss-kinds-2026-12-03.md
CASES = {
    'maps': ('syvora', 65, H61, 'deadly', {'one': 2, 'may': 2, 'safe': 3}, [
        ('water-spout', 10889.7, 722.6, 'one', '', ''), ('geyser', 3920.2, 260.1, 'one', '', ''),
        ('double-wave-smash', 1923.3, 127.6, 'may', 'crit', ''), ('triple-wave-smash', 1923.3, 127.6, 'may', 'crit', ''),
        ('water-jet', 1489.5, 98.8, 'safe', '', ''), ('melee-at-animation-speed', 887.1, 58.9, 'safe', '', ''),
        ('screech', 835.7, 55.5, 'safe', '', '')]),
    'campaign': ('rudja', 18, H17, 'deadly', {'one': 1, 'may': 2, 'safe': 7}, [
        ('suicide-explode', 1208.3, 288.4, 'one', '', ''), ('grenade-explode', 650.0, 155.1, 'may', 'roll', ''),
        ('flashbang', 426.3, 101.7, 'may', 'crit', ''), ('ignite-oil-ground-rudja', 374.6, 89.4, 'safe', '', ''),
        ('melee-at-animation-speed', 135.5, 32.3, 'safe', '', ''), ('enrage-attack', 135.5, 32.3, 'safe', '', ''),
        # «Ядовитый газ» — хаос во времени: щит 42 уходит вдвое быстрее (правка 8) — 113,3 в секунду вместо 107,6 макета
        ('enraged-attacks', 135.5, 32.3, 'safe', '', ''), ('poison-gas', 113.3, 27.0, 'safe', '', 'u_sec'),
        ('flamethrower', 112.5, 26.8, 'safe', '', ''), ('inner-flamethrower', 112.5, 26.8, 'safe', '', '')]),
    'pinnacle': ('vessel-of-kulemak', 79, H82, 'deadly', {'one': 1, 'may': 7, 'safe': 5}, [
        ('green', 16242.4, 316.6, 'one', '', ''), ('cleave2', 8538.2, 166.4, 'may', 'roll', 'u_hits_2'),
        ('mine', 7047.0, 137.4, 'may', 'roll', ''), ('tele', 5635.5, 109.9, 'may', 'crit', ''),
        ('slam2', 5204.2, 101.4, 'may', 'crit', 'u_hits_2'), ('cleave', 5204.2, 101.4, 'may', 'crit', 'u_hits_2'),
        ('ground', 3910.4, 76.2, 'may', 'sec', 'u_sec'), ('beam', 1029.4, 20.1, 'may', 'hits', 'u_hit'),
        ('cold', 4803.9, 93.6, 'safe', '', ''), ('laser', 3431.4, 66.9, 'safe', '', ''), ('basic', 2602.1, 50.7, 'safe', '', ''),
        ('teleport-escape', 2602.1, 50.7, 'safe', '', ''), ('melee-slam', 2602.1, 50.7, 'safe', '', '')]),
    'easy': ('micata', 75, H82, 'easy', {'one': 0, 'may': 0, 'safe': 4}, [
        ('melee-at-animation-speed', 1262.9, 24.6, 'safe', '', ''), ('cyborg-double-slam', 1262.9, 24.6, 'safe', '', ''),
        ('cyborg-overhead-slam', 1262.9, 24.6, 'safe', '', ''), ('cyborg-stomp', 1262.9, 24.6, 'safe', '', '')]),
}

# случай автора (задание, раздел «Приёмка»): числа героя — work/bestiary/boss-notes-mock/tools/hero.json; «Заросли», T1,
# уровень 65, Тецкатль; камень tools/stone.txt — «7% увеличение урона монстров»
AUTHOR = hero(1003, 1039, 627, 16, 38, 32, 0)
# (название, тип, процент, вид, почему, a, b) без камня и с камнем — таблица задания, броня — 10 (в таблице было 12)
TETZ = [('Удар по земле треугольником', 242, 'one', '', None, None), ('Прямоугольные каскады', 201, 'one', '', None, None),
        ('Концентрированный взрыв', 245, 'may', 'roll', None, None), ('Лучи от стен к шару', 118, 'may', 'crit', None, None),
        ('Серия ударов', 77, 'may', 'hits', 2, 6), ('Лучи шара', 21, 'may', 'hits', 5, 19), ('Шквал змей', 51, 'safe', '', None, None),
        ('Обычный удар', 31, 'safe', '', None, None), ('Тяжёлые шаги', 31, 'safe', '', None, None)]
TETZ_STONE = [259, 215, 262, 126, 82, 22, 55, 33, 33]


def shown(pct):
    """Процент, как его пишет страница: сервер отдаёт десятую, страница — Math.round (половина — вверх)."""
    return int(round(pct, 1) + 0.5)


@unittest.skipIf(DATA is None, 'в каталоге нет файла ударов (catalog/build_bosses.py)')
class RulesTest(unittest.TestCase):
    def test_mock_cases(self):
        """Числа ударов — как в макете 2, с бронёй игры; вид каждого удара, слово уровня и счёт видов — по правилам задания; порядок —
        «убьёт», «может убить», «не убьёт», внутри по убыванию процента."""
        for name, (slug, level, h, lv, c, rows) in CASES.items():
            got = bd.rows_of(DATA, DATA.bosses[slug], level, h)
            self.assertEqual([r['key'] for r in got], [r[0] for r in rows], name)
            for r, (key, value, pct, cls, why, unit) in zip(got, rows):
                self.assertAlmostEqual(r['value'], value, delta=0.051, msg='%s %s' % (name, key))
                self.assertAlmostEqual(r['pct'], pct, delta=0.051, msg='%s %s' % (name, key))
                self.assertEqual((r['cls'], r['why'], r['unit']), (cls, why, unit), '%s %s' % (name, key))
            self.assertEqual((bd.level_of(got), bd.tally(got)), (lv, c), name)

    def test_author_case(self):
        """Приёмка задания — случай автора число в число: «Заросли», Тецкатль, T1. Без камня — СМЕРТЕЛЬНО, убьют 2 из 9,
        могут убить ещё 4; строки — таблица задания (слабейшее у первых двух — 122% и 102%, «от 63%», 2–6 и 5–19
        попаданий); защита босса — огонь 45, холод 45, молния −15. С камнем «7% урона монстров» — 259 … 33, «от 67%», 2–5 и
        5–18; счёт тот же."""
        ru = DATA.lang('ru')
        b = bd.block(DATA, ['tetzcatl'], 65, AUTHOR, ru)
        self.assertEqual((b['lv'], b['c'], b['m']), ('deadly', {'one': 2, 'may': 4, 'safe': 3}, 9))
        self.assertEqual([(r['name'], shown(r['pct']), r['cls'], r['why'], r['a'], r['b']) for r in b['rows']], TETZ)
        self.assertEqual([shown(r['lo']) for r in b['rows'][:3]], [122, 102, 63])
        self.assertEqual([r['types'] for r in b['rows'][:4]], [['physical', 'lightning'], ['physical', 'lightning'],
                                                               ['lightning'], ['lightning']])
        self.assertEqual([r['unit'] for r in b['rows'][3:6]], ['u_hit', 'u_hit', 'u_hit'])
        self.assertEqual(b['resist'], [{'name': 'Тецкатль, Пылающий страж', 'res': {'cold': 45, 'fire': 45, 'lightning': -15}}])
        st = {'dmg': 7}
        rows = bd.rows_of(DATA, DATA.bosses['tetzcatl'], 65, AUTHOR, st)
        self.assertEqual([shown(r['pct']) for r in rows], TETZ_STONE)
        self.assertEqual([(r['cls'], r['why'], r['a'], r['b']) for r in rows], [x[2:] for x in TETZ[:4]] + [
            ('may', 'hits', 2, 5), ('may', 'hits', 5, 18)] + [x[2:] for x in TETZ[6:]])
        self.assertEqual(shown(rows[2]['lo']), 67)

    def test_author_case_after_102(self):
        """Приёмка после сборки 102 (слова автора: «у боя одна задача — показать сложность и риск») — «Погребальная
        трясина», T1, Грудгелаш, злобный шип, у героя автора 1 027 + 1 086 = 2 113 (броня и сопротивления — его же, tools/
        hero.json): СНОСНО, не убьёт ни один из 3 ударов, самый сильный — 99% (99,4; с бронёй 522 — 99,8, и страница пишет 99, не 100); защита
        босса — огонь −15, холод 90. Ни ступени «как защититься», ни числа урона «по вам» бой не отдаёт."""
        ru = DATA.lang('ru')
        for armour, top in ((522, 99.8), (627, 99.4)):
            b = bd.block(DATA, ['grudgelash'], 65, hero(1027, 1086, armour, 16, 38, 32, 0), ru)
            self.assertEqual((b['lv'], b['c'], b['m']), ('fair', {'one': 0, 'may': 0, 'safe': 3}, 3))
            # самый сильный — 99,8% запаса: сервер отдаёт 99,8 (меньше 100 — не 100), страница пишет 99 (bzPct)
            self.assertEqual((round(b['top'], 1), b['rows'][0]['pct']), (top, top))
        self.assertEqual(b['resist'], [{'name': 'Грудгелаш, злобный шип', 'res': {'cold': 90, 'fire': -15}}])
        self.assertNotIn('lever', b)
        self.assertFalse(any('value' in r for r in b['rows']))
        self.assertFalse(hasattr(bd, 'levers') or hasattr(bd, 'POOL_REACH') or hasattr(bd, 'changed'))

    def test_the_set_does_not_hide_the_capped_element(self):
        """Сильнейшие удары, по которым меряют защиту героя (strongest), — одни у героев, чьи три стихии те же, но в другом порядке: иначе у
        героя с огнём 75% огненных ударов в наборе почти не было бы, и потеря огня казалась бы даром."""
        fights = [(slug, 77) for slug in sorted(NOW.maps)]
        sets = [bd.strongest(NOW, fights, hero(1428, 87, 0, *res, 0)) for res in ((75, 50, 37), (37, 75, 50), (50, 37, 75))]
        self.assertGreater(len(sets[0]), 100)
        self.assertTrue(sets[0] == sets[1] == sets[2])

    def test_author_tiers(self):
        """Приёмка задания — тиры: T1 без камня — у 40 боссов есть «убьёт», у 38 только «может убить», 7 — никто: ТЯЖЕЛО;
        уровни боссов 40 / 38 / 5 / 2; с камнем — 43 / 35 / 7: СМЕРТЕЛЬНО. T6 — уровни 55 / 23 / 7 / 0, T11 — 67 / 16 / 2 /
        0."""
        ru = DATA.lang('ru')
        t = bd.tier_block(DATA, AUTHOR, 65, ru)
        self.assertEqual((t['lv'], t['c'], t['m']), ('hard', {'one': 40, 'may': 38, 'safe': 7}, 85))
        self.assertEqual([(g['lv'], g['n']) for g in t['groups']], [('deadly', 40), ('hard', 38), ('fair', 5), ('easy', 2)])
        s = bd.stone_tier(DATA, AUTHOR, 65, ru, {'dmg': 7}, {})
        self.assertEqual((s['lv'], s['c'], s['c0']), ('deadly', {'one': 43, 'may': 35, 'safe': 7}, {'one': 40, 'may': 38, 'safe': 7}))
        for level, groups in ((70, [('deadly', 55), ('hard', 23), ('fair', 7)]), (75, [('deadly', 67), ('hard', 16), ('fair', 2)])):
            self.assertEqual([(g['lv'], g['n']) for g in bd.tier_block(DATA, AUTHOR, level, ru)['groups']], groups, level)
        self.assertEqual(kinds_of(DATA, AUTHOR, 65), t['c'])
        self.assertEqual(kinds_of(DATA, AUTHOR, 65, {'dmg': 7}), s['c'])

    def test_crit_armour_and_resistance_cap(self):
        """Крит — у каждого удара (+30%), у урона во времени — нет; броня режет только физический удар, не больше 90%;
        сопротивление выше предела не считается."""
        types = [('physical', 1000.0)]
        no = hero(1000, 0, 0, 0, 0, 0, 0)
        self.assertAlmostEqual(bd.value(DATA, 'hit', 1, types, no), 1300.0)
        self.assertAlmostEqual(bd.value(DATA, 'dot', 1, types, no), 1000.0)
        big = hero(1000, 0, 10 ** 9, 0, 0, 0, 0)
        self.assertAlmostEqual(bd.value(DATA, 'hit', 1, types, big), 130.0)              # броня — не больше 90%
        self.assertAlmostEqual(bd.value(DATA, 'dot', 1, types, big), 1000.0)             # урон во времени броня не режет
        over = hero(1000, 0, 0, 0, 98, 0, 0)
        self.assertAlmostEqual(bd.value(DATA, 'hit', 1, [('cold', 1000.0)], over), 325.0)    # сопротивление — до 75%
        self.assertAlmostEqual(bd.value(DATA, 'hit', 2, [('cold', 1000.0)], over), 650.0)    # серия — каждое попадание

    def test_armour_soaks_as_the_character_window_says(self):
        """Замеры автора 2026-12-01, окно персонажа, 25-й уровень: 231 брони — 33% против удара монстра (47,8), вчетверо сильнее бьющий
        босс теряет меньше. Правило одно с обычными монстрами: число — из таблицы статов."""
        soaked = lambda hit, armour=231: 1 - bd.parts([('physical', hit)], hero(1000, 0, armour, 0, 0, 0, 0))[0] / hit      # noqa: E731
        self.assertEqual((round(100 * soaked(47.8)), round(100 * soaked(4 * 47.8))), (33, 11))
        rule = json.loads((HERE.parent / 'catalog' / 'extra' / 'stats.json').read_text(encoding='utf-8'))['stats']['armour']['effect']
        self.assertEqual((rule['times'], rule['cap']), (bd.ARMOUR, 90))

    def test_kinds_on_plain_numbers(self):
        """Вид удара на учебных числах (герой 1000 без брони и сопротивлений, крит +30%). Удар: слабейшее ≥ 1000 — «убьёт»;
        сильнейшее ≥ 1000 — «может убить» «от N%»; только с критом — «только критом». Луч: слабейшими за 3 — «убьёт» (за 2–3
        — сколько); одно попадание с критом снимает всё — как удар; сильнейшими за 6 — «убьют a–b попаданий». Урон во
        времени: слабейший за 1 с — «убьёт», сильнейший за 3 с — «убьёт за a–b с». Серия: «убьёт» — одно слабейшее
        попадание, «может убить» — вся серия с критом; комбинация — одно попадание = половина."""
        h = hero(1000, 0, 0, 0, 0, 0, 0)
        k = lambda how, hi, lo, n=1, per=None: bd.kind(DATA, how, n, per, [('cold', hi)], [('cold', lo)], h)  # noqa: E731
        got = lambda x: (x['cls'], x['why'], x['a'], x['b'])  # noqa: E731
        self.assertEqual(got(k('hit', 1500, 1000)), ('one', '', None, None))
        self.assertEqual(got(k('hit', 1500, 999)), ('may', 'roll', None, None))
        self.assertAlmostEqual(k('hit', 1500, 999)['lo'], 999)
        self.assertEqual(got(k('hit', 999, 500)), ('may', 'crit', None, None))         # 999 × 1,3 ≥ 1000
        self.assertEqual(got(k('hit', 769, 500)), ('safe', '', None, None))            # 769 × 1,3 < 1000
        self.assertEqual(got(k('beam', 400, 334)), ('one', '', 3, None))               # слабейшими за 3
        self.assertEqual(got(k('beam', 2000, 1500)), ('one', '', None, None))          # и одним слабейшим
        self.assertEqual(got(k('beam', 1000, 300)), ('may', 'roll', None, None))       # одно попадание снимает всё
        self.assertEqual(got(k('beam', 800, 300)), ('may', 'crit', None, None))        # только с критом (1040)
        self.assertEqual(got(k('beam', 700, 300)), ('may', 'hits', 2, 4))             # 910 за попадание — за 2
        self.assertEqual(got(k('beam', 200, 100)), ('may', 'hits', 4, 11))             # 260 за попадание — за 4; 100 — за 11
        self.assertEqual(got(k('beam', 100, 50)), ('safe', '', None, None))            # сильнейшими — за 8
        self.assertEqual(got(k('dot', 2000, 1000)), ('one', '', None, None))
        x = k('dot', 500, 250)
        self.assertEqual((x['cls'], x['why'], round(x['a'], 2), round(x['b'], 2)), ('may', 'sec', 2.0, 4.0))
        self.assertEqual(got(k('dot', 300, 100)), ('safe', '', None, None))            # сильнейший — за 3,3 с
        self.assertEqual(got(k('hit', 600, 1000, n=2)), ('one', '', None, None))       # одно слабейшее попадание серии
        self.assertEqual(got(k('hit', 500, 400, n=2)), ('may', 'roll', None, None))    # вся серия без крита — 1000
        self.assertEqual(got(k('hit', 1500, 1500, per='combo')), ('may', 'roll', None, None))  # одно — 750: не «убьёт»
        self.assertEqual(got(k('hit', 2000, 2000, per='combo')), ('one', '', None, None))

    def test_hits_that_come_often(self):
        """Частые попадания (луч чаще ONE_HITS раз в секунду, число — за секунду): вид и слова — как у урона во времени, без
        крита; но прибавки камня, пробивание и щит — как у попаданий. Сборщик файла и программа делят лучи одним числом."""
        h = hero(1000, 0, 0, 0, 0, 40, 0)
        for hi, lo in ((2000, 1800), (600, 200), (300, 100)):
            a, b = (bd.kind(DATA, how, 1, None, [('lightning', hi)], [('lightning', lo)], h) for how in ('often', 'dot'))
            self.assertEqual(a, b, hi)
            self.assertAlmostEqual(a['hi'], hi * 0.6)
        self.assertEqual((bd.unit_of('often', 1, None), bd.unit_of('dot', 1, None), bd.unit_of('beam', 1, None)), ('u_sec', 'u_sec', 'u_hit'))
        self.assertAlmostEqual(bd.value(DATA, 'often', 1, [('lightning', 100.0)], h), 60.0)
        # камень: +20% урона огнём и пробивание 10 — у частых попаданий есть, у урона во времени — нет
        st = {'extra': {'fire': 20}, 'pen': 10}
        self.assertAlmostEqual(bd.value(DATA, 'often', 1, [('lightning', 100.0)], h, st), 90.0)
        self.assertAlmostEqual(bd.value(DATA, 'dot', 1, [('lightning', 100.0)], h, st), 60.0)
        # щит: хаос снимает его вдвое — со скоростью урона, как у луча и урона во времени
        shield = hero(500, 500, 0, 0, 0, 0, 0)
        self.assertAlmostEqual(*(bd.value(DATA, how, 1, [('chaos', 100.0)], shield) for how in ('often', 'dot')))
        sys.path.insert(0, str(HERE.parent / 'catalog'))
        import build_bosses
        self.assertEqual(build_bosses.OFTEN, bd.ONE_HITS)

    def test_level_words(self):
        """СМЕРТЕЛЬНО — есть удар «убьёт»; ТЯЖЕЛО — есть «может убить»; СНОСНО — самый сильный от половины запаса; ЛЕГКО —
        меньше. Тир: СМЕРТЕЛЬНО — боссов с «убьёт» половина и больше; ТЯЖЕЛО — есть босс с «убьёт» или «может убить»."""
        row = lambda cls, pct: {'cls': cls, 'pct': pct}      # noqa: E731
        self.assertEqual(bd.level_of([row('safe', 49), row('safe', 10)]), 'easy')
        self.assertEqual(bd.level_of([row('safe', 50), row('safe', 10)]), 'fair')
        self.assertEqual(bd.level_of([row('may', 120), row('safe', 10), row('safe', 10)]), 'hard')
        self.assertEqual(bd.level_of([row('one', 120), row('safe', 10), row('safe', 10)]), 'deadly')
        self.assertIsNone(bd.level_of([]))
        self.assertEqual(bd.stage_level({'one': 5, 'may': 0, 'safe': 5}, False), 'deadly')
        self.assertEqual(bd.stage_level({'one': 4, 'may': 0, 'safe': 5}, False), 'hard')
        self.assertEqual(bd.stage_level({'one': 0, 'may': 1, 'safe': 9}, False), 'hard')
        self.assertEqual(bd.stage_level({'one': 0, 'may': 0, 'safe': 9}, True), 'fair')
        self.assertEqual(bd.stage_level({'one': 0, 'may': 0, 'safe': 9}, False), 'easy')


    def test_types_of_each_hit(self):
        """Чем бьёт удар (слова автора 2026-12-03: «тип удара нужно как на сайте "красить цветом стихии"»): типы урона,
        что что-то снимают герою, больший вклад первым. Сивора — «холод, физический»; при иммунитете к хаосу хаоса нет."""
        ru = DATA.lang('ru')
        self.assertEqual(bd.block(DATA, ['syvora'], 65, H61, ru)['rows'][0]['types'], ['cold', 'physical'])
        lead = hero(956, 854, 630, 26, 28, 45, 0)
        self.assertIn('chaos', bd.block(DATA, ['thariel'], 65, lead, ru)['rows'][0]['types'])
        ci = bd.hero_of({'life': 956, 'es': 854, 'armour': 630, 'res_fire': 26, 'res_cold': 28, 'res_lightning': 45,
                         'res_chaos': 0}, {}, ci=True)
        self.assertFalse(any('chaos' in r['types'] for r in bd.block(DATA, ['thariel'], 65, ci, ru)['rows']))

    def test_percent_never_argues_with_the_kind(self):
        """Доля для страницы — до десятой, но меньше 100 не становится 100 (99,96 → 99,9; правка ведущей после пробы):
        удар «не убьёт» на 99,5–99,9% запаса страница не пишет «100%». На всех боссах карт T1 / T6 у героев тестов:
        число строки меньше 100 — у «не убьёт» и у ударов, что снимают меньше запаса; «от N%» — меньше 100."""
        self.assertEqual((bd.shown(99.96), bd.shown(99.94), bd.shown(100.04), bd.shown(37.26)), (99.9, 99.9, 100.0, 37.3))
        ru = DATA.lang('ru')
        checked = 0
        for h in (H61, H64, AUTHOR):
            for level in (65, 70):
                for st in (None, {'dmg': 24}):
                    for s in DATA.maps:
                        rows = bd.rows_of(DATA, DATA.bosses[s], level, h, st)
                        for r, out in zip(rows, (bd.row_out(DATA, r, h, ru, st) for r in rows)):
                            if r['pct'] < 100:
                                self.assertLess(out['pct'], 100, (s, r['key']))
                            if r['why'] == 'roll':
                                self.assertLess(out['lo'], 100, (s, r['key']))
                            checked += 1
        self.assertGreater(checked, 5000)

    def test_old_catalogue_invents_no_kinds(self):
        """Каталог формата 1 (низа разброса нет): вид удара не выдумывается — бой без счёта (страница: «данных об ударах
        нет»), у тира и камня счёта нет, строки сравнения нет."""
        body = json.loads(gzip.decompress((Path(CAT['dir']) / 'bosses.json.gz').read_bytes()).decode('utf-8'))
        body['version'] = 1
        for b in body['bosses'].values():
            for a in b['attacks']:
                a['lv'] = {lv: e[:2] for lv, e in a['lv'].items()}
        old = bd.Data(body)
        ru = old.lang('ru')
        self.assertFalse(old.kinds)
        self.assertIsNone(bd.block(old, ['tetzcatl'], 65, AUTHOR, ru))
        self.assertIsNone(bd.tier_block(old, AUTHOR, 65, ru))
        self.assertIsNone(bd.stone_tier(old, AUTHOR, 65, ru, {'dmg': 7}, {}))
        self.assertIsNone(bd.stage_danger(old, AUTHOR, 65))
        self.assertTrue(DATA.kinds)

    def test_boss_defence(self):
        """Защита босса — его сопротивления из таблиц игры (расчёт сайта): числа как есть; пусто — сопротивлений нет
        (Тьерни); у пары одной карты — каждому своё; у монстров боя разные (ключа в файле нет) — строки нет."""
        ru = DATA.lang('ru')
        self.assertEqual(bd.resist_of(DATA, ['tierney'], ru), [{'name': 'Тьерни Возненавидевший', 'res': {}}])
        pair = bd.resist_of(DATA, ['precursor-displacer', 'precursor-extractor'], ru)
        self.assertEqual(len(pair), 2)
        unknown = [s for s, b in DATA.bosses.items() if 'resist' not in b]
        self.assertTrue(unknown)
        self.assertEqual(bd.resist_of(DATA, unknown[:1], ru), [])

    def test_damage_by_type_adds_up(self):
        """Урон по типам (type_split) в сумме — то же число, что счёт удара (split), у всех боссов на всех уровнях расчёта,
        у всех героев тестов, без камня и с каждым камнем: типы ничего не прибавляют и не теряют."""
        for h in (H61, H17, H82, hero(956, 854, 630, 26, 28, 45, 0)):
            for slug, b in DATA.bosses.items():
                for level in sorted({L for p in b['places'] for L in p['levels']} | set(b['levels'])):
                    for how, n, _per, types, _lows in [p for _a, pieces in bd.threats(DATA, b, level) for p in pieces]:
                        for st in [None] + ALL_STONES:
                            other, chaos = bd.split(DATA, how, n, types, h, st)
                            got = sum(bd.type_split(DATA, how, n, types, h, st).values())
                            self.assertAlmostEqual(got, other + chaos, delta=1e-6 * max(1.0, other + chaos))

    def test_map_bosses_of_a_tier(self):
        """«Боссы карт T1» нынешнего героя макета: у 60 из 85 есть удар «убьёт», у 21 — только «может убить» (вместе — 81,
        прежнее «с одного удара убьют 81»); в одеянии — 33 и 41 (прежние 74). Как защититься от боссов тира, у тира нет
        (совет «чем добрать» — дело «Крафта»)."""
        t = bd.tier_block(DATA, H61, 65, DATA.lang('ru'))
        self.assertEqual((t['lv'], t['c'], t['m']), ('deadly', {'one': 60, 'may': 21, 'safe': 4}, 85))
        self.assertEqual(kinds_of(DATA, H61_ROBE, 65), {'one': 33, 'may': 41, 'safe': 11})
        self.assertFalse({'levers', 'all', 'allShow'} & set(t))
        self.assertEqual([(g['lv'], g['n']) for g in t['groups']], [('deadly', 60), ('hard', 21), ('fair', 4)])
        pair = next(r for r in t['maps'] if ' и ' in r['boss'])
        self.assertEqual(len(pair['keys']), 2)
        self.assertEqual(pair['m'], sum(len(bd.rows_of(DATA, DATA.bosses[s], 65, H61)) for s in pair['keys']))

    def test_search_by_the_name_of_another_phase(self):
        """Босс, который в бою меняет тело и имя, — одна строка поиска, а найти её можно и по имени другой фазы: на полосе здоровья второй
        половины боя стоит «Жеонор, порочный волк». У прочих строк этого поля нет."""
        if 'count-geonor-map' not in NOW.bosses or not NOW.bosses['count-geonor-map'].get('also'):
            self.skipTest('в файле ударов нет фаз')
        rows = bd.map_rows(NOW, bd.stage(NOW, H61, 80)[0], NOW.lang('ru'))
        found = [r for r in rows if 'count-geonor-map' in r['keys']]
        self.assertEqual({tuple(r['also']) for r in found}, {('Жеонор, порочный волк', 'Geonor, the Putrid Wolf')})
        self.assertEqual({(r['boss'], tuple(r['keys'])) for r in found}, {('Граф Жеонор', ('count-geonor-map',))})
        self.assertFalse([r['map'] for r in rows if 'also' in r and r not in found])

    def test_search_rows_are_maps(self):
        """Поиск «Карта или босс» (правка ведущего 5): строка — карта. Варианты одной карты — одна строка, удары каждого
        босса по разу («Медная цитадель» — обычная и квестовая; «Залы матриарха»); пара одной зоны — одна строка, удары
        обоих по разу; разные карты с одним названием — разные строки, у каждой биомы её зон названиями игры по порядку
        сайта («Ручей» — Creek и Spring; «Башня Предтеч» — обычная и первая башня атласа, у той биома нет)."""
        if not DATA.biomes:
            self.skipTest('в файле ударов нет биомов')
        ru = DATA.lang('ru')
        bosses, _n = bd.stage(DATA, H61, 65)
        rows = bd.map_rows(DATA, bosses, ru)
        hits = {s: len(r) for s, _l, _k, _m, r in bosses}
        for r in rows:
            self.assertEqual(r['m'], sum(hits[s] for s in r['keys']), r['map'])        # каждый босс — по разу
        by = {}
        for r in rows:
            by.setdefault(r['map'], []).append(r)
        copper = by['Медная цитадель']
        self.assertEqual([x['keys'] for x in copper], [['jamanra-the-abomination-map']])
        self.assertEqual(copper[0]['m'], hits['jamanra-the-abomination-map'])
        self.assertNotIn('biomes', copper[0])                                            # не одноимённая — без скобок
        self.assertEqual([x['keys'] for x in by['Залы матриарха']], [['phya']])
        creek = {tuple(x['biomes']): x['keys'] for x in by['Ручей']}
        self.assertEqual(creek, {('Лес', 'Остров', 'Крепость Разлома'): ['tierney'],
                                 ('Пустыня', 'Крепость Разлома'): ['manassa']})
        # английские названия карты и босса — поле «Карта или босс» ищет и по ним; на английской странице их нет
        self.assertEqual(sorted(x['mapEn'] for x in by['Ручей']), ['Creek', 'Spring'])
        self.assertEqual((copper[0]['mapEn'], copper[0]['bossEn']), ('The Copper Citadel', 'Jamanra, the Abomination'))
        self.assertTrue(all(x.get('mapEn') and x.get('bossEn') for x in rows))
        self.assertFalse(any('mapEn' in x or 'bossEn' in x for x in bd.map_rows(DATA, bosses, DATA.lang('en'))))
        tower = by['Башня Предтеч']
        self.assertEqual([(x['biomes'], sorted(x['keys'])) for x in tower],
                         [(['Гора', 'Трава', 'Лес', 'Болото', 'Пустыня'], ['precursor-displacer', 'precursor-extractor']),
                          ([], ['karash'])])
        self.assertEqual(tower[0]['m'], hits['precursor-displacer'] + hits['precursor-extractor'])
        # на каждом языке: строк столько же (карта — одна и та же), одноимённые — только со скобками
        for code in DATA.langs:
            got = bd.map_rows(DATA, bosses, DATA.lang(code))
            self.assertEqual(len(got), len(rows), code)
            names = [x['map'] for x in got]
            for x in got:
                self.assertEqual('biomes' in x, names.count(x['map']) > 1, (code, x['map']))

    def test_where_it_is_safer(self):
        """«Где безопаснее» нынешнего героя макета на T1 — как на картинке макета (shots/9): биом · карты, где ни один удар
        босса не «убьёт» и не «может убить», из всех карт биома · их названия · доля таких ударов; первым — где доля таких
        карт выше; вода и океан (один набор карт) — одной строкой; биомы без таких карт — в конце. Смысл прежний: «убьёт» и
        «может убить» вместе — прежнее «убьёт», числа те же."""
        if not DATA.biomes:
            self.skipTest('в файле ударов нет биомов')
        ru = DATA.lang('ru')
        rows = bd.tier_block(DATA, H61, 65, ru)['biomes']
        got = [(len(b['safe']), b['maps'], b['safe'], round(b['share'] * 100)) for b in rows]
        # карты — как в макете; доля убивающих ударов — своя: хаос снимает энергощит вдвое (правка 8), броня — 10, а не 12
        self.assertEqual(got[:5], [(3, 33, ['Оранжерея', 'Паучьи леса', 'Форт'], 43), (2, 23, ['Морг', 'Оранжерея'], 44),
                                   (2, 30, ['Морг', 'Форт'], 52), (2, 39, ['Паучьи леса', 'Форт'], 44),
                                   (2, 50, ['Паучьи леса', 'Форт'], 40)])
        self.assertEqual([b['name'] for b in rows[:3]], ['Лес', 'Болото', 'Трава'])       # названия игры (узел атласа)
        self.assertEqual(sorted(b['maps'] for b in rows[5:]), [6, 7, 8, 14, 22, 32])
        self.assertTrue(all(not b['safe'] for b in rows[5:]))
        water = next(b for b in rows if b['name'].startswith('Вода'))
        self.assertEqual(water['name'].count(' и '), 1)                                    # вода и океан — одной строкой
        # на картах, названных в строке биома, не убивает ни один удар ни одного босса этой карты
        bosses, _n = bd.stage(DATA, H61, 65)
        kills = {p['name'][ru] for s, _l, c, _m, _r in bosses if c['one'] or c['may'] for p in DATA.bosses[s]['places']}
        self.assertFalse({m for b in rows for m in b['safe']} & kills)

    def test_chaos_removes_energy_shield_twice(self):
        """Правка 8 (вики игры, «Energy shield»: хаос снимает энергощит вдвое). Случай ведущей — герой 956 + 854, броня
        630, сопротивления 26 / 28 / 45 / 0, T1: «Рывок» Тариэля — по герою физический 605 и хаос 994; прежде 1 599 = 88%,
        «не убьёт»; по правилу щит 854 гасит лишь 427 хаоса — снимает 2 026 = 112%, «может убить» (только критом). Тир:
        «убьёт» или «может убить» — у 78 из 85; «Эвелин» — 5 из 8, «Грессор-Кул» — 4 из 16, «Тариэль» — 1 из 8;
        «Риверхолд» и «Снегопад» больше не безопасны."""
        lead = hero(956, 854, 630, 26, 28, 45, 0)
        dash = next(r for r in bd.rows_of(DATA, DATA.bosses['thariel'], 65, lead) if r['key'] == 'dash')
        self.assertEqual((round(dash['o']), round(dash['c']), round(dash['value']), round(dash['pct']), dash['cls'], dash['why']),
                         (605, 994, 2026, 112, 'may', 'crit'))
        bosses, c = bd.stage(DATA, lead, 65)
        self.assertEqual((c, len(bosses)), ({'one': 45, 'may': 33, 'safe': 7}, 85))
        ru = DATA.lang('ru')
        count = {DATA.bosses[s]['name'][ru]: (c['one'] + c['may'], m) for s, _l, c, m, _r in bosses}
        self.assertEqual((count['Эвелин, Увядшая роза'], count['Грессор-Кул, Высший'], count['Тариэль, Наваждение теней']),
                         ((5, 8), (4, 16), (1, 8)))
        if DATA.biomes:
            safe = {m for b in bd.tier_block(DATA, lead, 65, ru)['biomes'] for m in b['safe']}
            self.assertFalse({'Риверхолд', 'Снегопад'} & safe)
        # правило: удар — O + C + min(C, щит / 2); урон во времени и луч — щит уходит со скоростью O + 2C, здоровье — O + C
        h = hero(100, 100, 0, 0, 0, 0, 0)
        self.assertAlmostEqual(bd.through('hit', 50, 40, h), 50 + 40 + 40)
        self.assertAlmostEqual(bd.through('hit', 50, 120, h), 50 + 120 + 50)
        self.assertAlmostEqual(bd.through('dot', 0, 100, h), 200 / (100 / 200 + 100 / 100))     # 1,5 с — может убить
        self.assertAlmostEqual(bd.through('hit', 50, 40, hero(100, 0, 0, 0, 0, 0, 0)), 90)      # без щита — как было
        # иммунитет к хаосу: здоровье 1 (модель героя узел не знает), урон хаосом 0 — «Рывок» снимает только 605
        ci = bd.hero_of({'life': 956, 'es': 854, 'armour': 630, 'res_fire': 26, 'res_cold': 28, 'res_lightning': 45,
                         'res_chaos': 0}, {}, ci=True)
        self.assertEqual((ci['life'], ci['pool'], ci['ci']), (1, 855, True))
        dash = next(r for r in bd.rows_of(DATA, DATA.bosses['thariel'], 65, ci) if r['key'] == 'dash')
        self.assertEqual((round(dash['value']), dash['c']), (605, 0.0))

    def test_chaos_rule_never_counts_fewer(self):
        """Правило хаоса только добавляет опасности: у всех боссов на всех уровнях расчёта и у всех героев тестов число
        «по вам» не меньше прежнего (O + C)."""
        for h in (H61, H17, H82, H61_ROBE, hero(956, 854, 630, 26, 28, 45, 0)):
            for slug, b in DATA.bosses.items():
                for level in sorted({L for p in b['places'] for L in p['levels']} | set(b['levels'])):
                    for how, n, _per, types, _lows in [p for _a, pieces in bd.threats(DATA, b, level) for p in pieces]:
                        other, chaos = bd.split(DATA, how, n, types, h)
                        v = bd.through(how, other, chaos, h)
                        self.assertGreaterEqual(v + 1e-9, other + chaos, (slug, level))


@unittest.skipIf(DATA is None, 'в каталоге нет файла ударов (catalog/build_bosses.py)')
class FightTest(unittest.TestCase):
    def test_fight_level(self):
        """Уровень боя: зона уже была — её уровень из лога (не посчитан — ближайший выше); пара Дрейвен — Азиния до входа —
        худший; интерлюдия — её прибавка по логу или +4 за каждую другую начатую; карта — уровень зоны карты."""
        asinia, lythara, rudja, syvora = (DATA.bosses[s] for s in ('asinia', 'lythara', 'rudja', 'syvora'))
        self.assertEqual(bd.fight_level(rudja, 'G2_10_2', {}), 18)
        self.assertEqual(bd.fight_level(asinia, 'G1_9', {}), 9)
        self.assertEqual(bd.fight_level(asinia, 'G1_9', {'G1_9': 8}), 8)
        self.assertEqual(bd.fight_level(lythara, 'P3_2', {}, {}), 54)
        self.assertEqual(bd.fight_level(lythara, 'P3_2', {}, {'P1': 0}), 58)
        self.assertEqual(bd.fight_level(lythara, 'P3_2', {}, {'P1': 0, 'P2': 4}), 62)
        self.assertEqual(bd.fight_level(lythara, 'P3_2', {}, {'P3': 4}), 58)
        self.assertEqual(bd.fight_level(lythara, 'P3_2', {'P3_2': 57}), 58)          # не посчитан — ближайший выше
        self.assertEqual(bd.fight_level(syvora, 'MapRugosa', {'MapRugosa': 70}), 70)
        self.assertEqual(bd.interlude_shift({'P1_2': 58, 'G1_1': 1}, {'P1_2': 54, 'G1_1': 1}), {'P1': 4})
        # растущая зона, в которую герой ещё придёт (ahead), — уровень по правилу игры, а не прошлого захода; у боя с одним
        # уровнем и у карты его не спрашивают
        self.assertEqual(bd.fight_level(asinia, 'G1_9', {}, None, {'G1_9': 8}.get), 8)
        self.assertEqual(bd.fight_level(asinia, 'G1_9', {'G1_9': 8}, None, {'G1_9': 9}.get), 9)
        self.assertEqual(bd.fight_level(asinia, 'G1_9', {}, None, {}.get), 9)
        self.assertEqual(bd.fight_level(rudja, 'G2_10_2', {}, None, {'G2_10_2': 20}.get), 18)
        self.assertEqual(bd.fight_level(syvora, 'MapRugosa', {'MapRugosa': 70}, None, {'MapRugosa': 80}.get), 70)

    def test_zone_bosses(self):
        """Зона → босс: id монстров зоны (areas.json) → записи расчёта; монстр нескольких записей — та, у которой эта зона
        среди мест, иначе пара, что накрывает больше монстров зоны; запись, накрытая парой, — не отдельно."""
        areas = CAT['areas']
        self.assertEqual(DATA.zone_bosses('MapRugosa', areas['MapRugosa']['bosses']), ['syvora'])
        self.assertEqual(sorted(DATA.zone_bosses('MapAridPlains', areas['MapAridPlains']['bosses'])), ['akthi', 'anundr'])
        self.assertEqual(DATA.zone_bosses('P2_4', areas['P2_4']['bosses']), ['akthi-and-anundr'])
        # босс события зоны (Возделанный леший в «Охотничьих угодьях») в данных зоны не стоит — босс зоны один
        self.assertEqual(DATA.zone_bosses('G1_11', areas['G1_11']['bosses']), ['crowbell'])
        self.assertEqual(DATA.zone_bosses('G1_town', []), [])
        self.assertEqual(DATA.joined_name(['akthi', 'anundr'], DATA.lang('ru')).count(' и '), 1)


@unittest.skipIf(NOW is None or 'sevira' not in NOW.bosses, 'в текущем каталоге нет боссов 1.0.1')
class WholeSectionTest(unittest.TestCase):
    """Боссы, которых до 24.12.2026 в разделе не было: арена Севиры, храм Атзири, испытания, боссы контента карт."""

    def bosses(self, code):
        return NOW.zone_bosses(code, (NOW_CAT['areas'].get(code) or {}).get('bosses'))

    def test_a_boss_the_zone_table_does_not_name(self):
        """Босса зоны называет таблица зон игры, а кого она не называет, ставит расчёт: второй босс зоны, комнаты храма,
        волны Симулякра. Событие зоны — запись справочника — по-прежнему цель плана, а не босс зоны."""
        self.assertEqual(self.bosses('Conquerors_Castle_Vampire_Arena'), ['sevira'])
        self.assertEqual(self.bosses('G2_5_2')[1:], ['iktab'])
        self.assertEqual(self.bosses('G5_16')[1:], ['augustus', 'tiberius'])
        self.assertEqual((len(self.bosses('IncursionTemple')), len(self.bosses('Delirium_Act1Town'))), (14, 2))
        self.assertEqual(self.bosses('G1_11'), ['crowbell'])
        self.assertEqual(self.bosses('G1_town'), [])
        lost = [(s, p['zone']) for s, b in NOW.bosses.items() if '/' in b['key'] and b['section'] != 'content'
                for p in b['places'] if s not in self.bosses(p['zone'])]
        self.assertEqual(lost, [])

    def test_level_chosen_by_a_key_or_the_hero(self):
        """Уровень испытания выбирает ключ, храма — герой: зона уже была — её уровень (не посчитан — ближайший выше), не
        была — наибольший, как у карт."""
        zarokh, cualli = NOW.bosses['zarokh'], NOW.bosses['cualli']
        self.assertEqual((zarokh['kind'], bd.fight_level(zarokh, 'Sanctum_4', {})), ('range', 80))
        self.assertEqual(bd.fight_level(cualli, 'IncursionTemple', {}), 81)
        self.assertEqual(bd.fight_level(cualli, 'IncursionTemple', {'IncursionTemple': 72}), 75)

    def test_first_and_repeated_fight(self):
        """Вершинного босса по заданию бьют на уровне зоны, а потом — на уровне выше (GGG 30.12.2026 о Севире; poe2wiki, «Level(s)»), и
        до 30.12.2026 удары повторного боя программа показывала числами первого — у Арбитра пепла на четверть меньше настоящих.
        Не побеждён — первый бой, побеждён — повторный; лог назвал уровень арены — он и есть (не посчитан — ближайший выше), кроме
        побеждённого: его прошлый заход о следующем не говорит. Неизвестно — повторный: он больнее."""
        self.assertEqual({s: b['levels'] for s, b in NOW.bosses.items() if b['kind'] == 'repeat'}, {
            'arbiter-of-ash': [74, 82], 'arbiter-of-divinity': [79, 82], 'aberration': [79, 82], 'bodach': [79, 82],
            'raven-trickster': [79, 82], 'xesht': [79, 82], 'vessel-of-kulemak': [79, 82], 'sevira': [80, 81]})
        ash, code = NOW.bosses['arbiter-of-ash'], 'MapUberBoss_Monolith'
        ahead, beaten, unknown = {}.get, False, None
        levels = lambda seen: [bd.fight_level(ash, code, seen, None, who) for who in (ahead, beaten, unknown)]      # noqa: E731
        self.assertEqual((levels({}), levels({code: 74}), levels({code: 82})), ([74, 82, 82], [74, 82, 82], [82, 82, 82]))
        self.assertEqual(bd.fight_level(ash, code, {code: 79}, None, ahead), 82)
        for slug, b in NOW.bosses.items():
            if b['kind'] == 'repeat':
                for hit in b['attacks']:
                    first, again = (sum(hit['lv'][str(L)][1].values()) for L in b['levels'])
                    self.assertGreater(again, first, (slug, hit['key']))

    def test_the_way_in_sets_the_level(self):
        """Уровень арене даёт карта со входом (путевой камень, вход в Бездну): в логе он есть — он, не посчитан — ближайший выше,
        неизвестен — наибольший."""
        self.assertEqual({s: (b['levels'][0], b['levels'][-1]) for s, b in NOW.bosses.items() if b['section'] == 'pinnacle' and b['kind'] == 'range'}, {
            'king-in-the-mists-pinnacle': (78, 82), 'kosis': (78, 82), 'omniphobia-fear-manifest': (78, 82), 'tasgul': (79, 83),
            'vandroth': (79, 83), 'styrn': (75, 82)})
        king, code = NOW.bosses['king-in-the-mists-pinnacle'], 'RitualLeagueBoss'
        self.assertEqual([bd.fight_level(king, code, seen) for seen in ({}, {code: 79}, {code: 70})], [82, 79, 78])

    def test_every_level_of_a_growing_zone(self):
        """Зона кампании, которую по ходу сюжета поднимают флаги заданий (areas.json, raise), — удары босса на каждом её
        уровне. У двадцати боссов актов 2, 4 и 6 был один младший: в «Гроте Титанов» 27 уровня удар бывает на 27–29%
        сильнее, чем показывала страница."""
        areas, seen = NOW_CAT['areas'], {}
        for slug, b in NOW.bosses.items():
            for p in b['places']:
                a = areas.get(p['zone']) or {}
                if not a.get('raise'):
                    continue
                seen[slug] = p['levels']
                self.assertEqual(p['levels'][0], a['level'], slug)
                self.assertGreaterEqual(p['levels'][-1], a['level'] + len(a['raise']), slug)
                for hit in b['attacks']:
                    top = [sum(hit['lv'][str(L)][1].values()) for L in p['levels']]
                    self.assertEqual(top, sorted(top), (slug, hit['key']))
                    if top[0] > 5:                         # числа файла — до десятых: у удара слабее рост за уровень меньше них
                        self.assertGreater(top[-1], top[0], (slug, hit['key']))
        self.assertGreaterEqual(len(seen), 25)
        self.assertEqual((seen['draven'], seen['kabala'], seen['zalmarath'], seen['omniphobia'], seen['asala']),
                         ([8, 9], [21, 22, 23, 24, 25], [22, 23, 24, 25, 26, 27], [47, 48, 49, 50, 51, 52], [61, 62, 63]))
        # зона мест завоевателей растёт за задание сразу на два уровня
        self.assertEqual((seen['gilgakire'], seen['tek-bor-gug']), ([47, 49, 51, 53],) * 2)

    def test_content_bosses_in_the_search(self):
        """Босс контента карт (Разлом, маяки ваал…) в поиске «Карта или босс» есть — строкой на каждого, а в счёт боссов тира
        не идёт: на карте он сверх её босса. Одноимённые строки отличает имя босса; то же в окне путевого камня, и свойства
        камня действуют на него, как на босса карты."""
        ru = NOW.lang('ru')
        got = bd.tier_block(NOW, H82, 72, ru)
        rows = [m for m in got['maps'] if m.get('content')]
        self.assertEqual(sorted(k for m in rows for k in m['keys']), sorted(NOW.content))
        self.assertEqual(len(rows), 16)
        self.assertEqual((got['m'], sum(got['c'].values())), (len(bd.stage(NOW, H82, 72)[0]), got['m']))
        self.assertFalse(set(NOW.content) & {x[0] for x in bd.stage(NOW, H82, 72)[0]})
        beacons = [m for m in rows if m['map'] == 'Маяки ваал']
        self.assertEqual((len(beacons), {m.get('twin') for m in beacons}, len({m['boss'] for m in beacons})), (6, {True}, 6))
        self.assertEqual([m.get('twin') for m in rows if m['map'] == 'Бездна'], [None])
        shown = [(m['map'], tuple(m.get('biomes') or ()), m['boss'] if m.get('twin') else '') for m in got['maps']]
        self.assertEqual(len(shown), len(set(shown)))                     # строку, выбранную в поле, страница узнаёт по этому
        stone = bd.stone_tier(NOW, H82, 72, ru, STONE, SINGLES)
        plain = {m['keys'][0]: m['c'] for m in rows}
        self.assertEqual({m['keys'][0]: m['c0'] for m in stone['maps'] if m.get('content')}, plain)
        self.assertEqual((stone['c0'], stone['m']), (got['c'], got['m']))
        tops = {m['keys'][0]: m['top'] for m in rows}
        self.assertTrue(all(m['top'] >= tops[m['keys'][0]] for m in stone['maps'] if m.get('content')))
        self.assertTrue(set(NOW.content) <= set(stone['hits']))

    def test_the_note_of_a_boss_on_a_stone(self):
        """Записка сайта о бое — и в карточке путевого камня: у Эльдры она говорит, что числа посчитаны до правки игры 30.12.2026, а до
        30.12.2026 карточка камня записок не показывала. У прочих карт её нет: ключа нет — и строки нет."""
        ru = NOW.lang('ru')
        maps = bd.stone_tier(NOW, H82, 72, ru, STONE, SINGLES)['maps']
        said = {k: m['lead'] for m in maps for k in m['keys'] if 'lead' in m}
        self.assertEqual(said, {s: b['lead'][ru] for s, b in NOW.bosses.items() if b['section'] in ('maps', 'content') and b['lead']})
        self.assertEqual(list(said), ['eldra'])
        self.assertIn('30.12.2026', said['eldra'])
        self.assertEqual(NOW.bosses['oriana']['lead'], NOW.bosses['eldra']['lead'])       # у Орианы — та же, у боя «Игры»

    def test_no_biome_twice(self):
        """Биом замка игрок видит под именем обычного («Трава»): в списках биомов каждое название — один раз."""
        for li in range(len(NOW.langs)):
            names = [b['name'] for b in bd.tier_block(NOW, H82, 65, li)['biomes']]
            self.assertEqual(len(names), len(set(names)))
            for m in bd.tier_block(NOW, H82, 65, li)['maps']:
                self.assertEqual(len(m.get('biomes') or ()), len(set(m.get('biomes') or ())))


@unittest.skipIf(NOW is None or not any(len(e) > 3 for b in NOW.bosses.values() for a in b['attacks'] for e in a['lv'].values()),
                 'в текущем каталоге у ударов один кусок')
class PiecesTest(unittest.TestCase):
    """Удар из нескольких кусков: число сайта — кусок с наибольшим уроном, а герою больнее бывает другой. До 25.12.2026
    программа считала по числу сайта: «Зеркальный луч» Ворона-Плута стоял «может убить», а убивал."""

    # герой, на котором это нашли: 2000 здоровья, 700 энергощита, броня 500, сопротивления 75%, хаос 0
    CAPPED = hero(2000, 700, 500, 75, 75, 75, 0)
    BARE = hero(2000, 700, 500, 0, 0, 0, 0)

    @staticmethod
    def raw(slug, key, level):
        """Куски удара прямо из файла: [(how, верх, низ)], первый — число сайта."""
        a = next(a for a in NOW.bosses[slug]['attacks'] if a['key'] == key)
        e = a['lv'][str(level)]
        return a, [e[:3]] + (e[3] if len(e) > 3 else [])

    def kind_of(self, a, piece, i, h, st=None):
        """Вид и процент одного куска; серия и комбинация — только у первого."""
        how, hi, lo = piece
        k = bd.kind(NOW, how, 1 if i else a.get('hits') or 1, None if i else a.get('per'), sorted(hi.items()), sorted(lo.items()), h, st)
        return k['cls'], k['hi'] / h['pool'] * 100

    def row(self, slug, key, level, h, st=None):
        return next(r for r in bd.rows_of(NOW, NOW.bosses[slug], level, h, st) if r['key'] == key)

    def test_the_hits_it_began_with(self):
        """«Зеркальный луч» Ворона-Плута — «убьёт», а не «может убить»; «Метание копья» Божественного арбитра — «может убить», а не
        «не убьёт»; чем бьёт и единица — того же куска: у Рейнора вместо горящей земли — само попадание."""
        h = self.CAPPED
        for slug, key, level, was, now, unit, types in (
                ('raven-trickster', 'mirror-beam-damage', 79, 'may', 'one', 'u_hit', ['chaos']),
                ('arbiter-of-divinity', 'ao-d-p-spear-toss', 79, 'safe', 'may', '', ['physical'])):
            a, pieces = self.raw(slug, key, level)
            self.assertEqual(self.kind_of(a, pieces[0], 0, h)[0], was, key)
            r = self.row(slug, key, level, h)
            self.assertEqual((r['cls'], r['unit'], bd.types_of(NOW, r, h)), (now, unit, types), key)
            out = next(x for x in bd.block(NOW, [slug], level, h, NOW.lang('ru'))['rows'] if x['key'] == key)
            self.assertEqual((out['cls'], out['pct'], out['types']), (now, bd.shown(r['pct']), types), key)
        # щит и сопротивления огню — земля почти не страшна, а броня слабая: больнее попадание, и число — за удар
        r = self.row('raynor', 'harbor-charge', 80, h)
        self.assertEqual((r['how'], r['unit'], bd.types_of(NOW, r, h)), ('hit', '', ['physical']))

    def test_the_hero_decides(self):
        """Герою без сопротивлений больнее большой кусок — число сайта, герою с 75% — другой: строка одна и та же."""
        bare, capped = (self.row('arbiter-of-divinity', 'ao-d-p-spear-toss', 79, h) for h in (self.BARE, self.CAPPED))
        self.assertEqual([set(dict(r['types'])) for r in (bare, capped)], [{'lightning'}, {'physical'}])
        # поровну — число сайта: куски «Зеркального луча» холодом и огнём равны, строка не прыгает
        a, pieces = self.raw('raven-trickster', 'mirror-beam-damage', 79)
        same = [('beam', 1, None, sorted(hi.items()), sorted(lo.items())) for _how, hi, lo in pieces if set(hi) <= {'cold', 'fire'}]
        self.assertEqual(len(same), 2)
        for two in (same, same[::-1]):
            self.assertIs(bd.worst_piece(NOW, two, self.CAPPED)[0], two[0])

    def test_a_series_is_about_the_first_piece(self):
        """Серия из трёх ударов и «за серию» сказаны о числе сайта: остальные куски бьют по разу."""
        boss = {'attacks': [{'key': 'x', 'n': 0, 'hits': 3, 'per': 'combo',
                             'lv': {'80': ['hit', {'cold': 100}, {'cold': 90}, [['dot', {'physical': 50}, {'physical': 40}]]]}}]}
        ((_a, pieces),) = bd.threats(NOW, boss, 80)
        self.assertEqual(pieces, [('hit', 3, 'combo', [('cold', 100)], [('cold', 90)]), ('dot', 1, None, [('physical', 50)], [('physical', 40)])])

    def test_one_row_and_the_worst_piece(self):
        """Удар — одна строка, сколько бы кусков у него ни было: вид и процент — худшего куска, сначала по виду, потом по
        проценту; счёт видов — по ударам. У удара с одним куском строка — та же, что без остальных."""
        seen = changed = 0
        for h in (self.CAPPED, self.BARE, H61, H82):
            for slug, b in NOW.bosses.items():
                for level in {b['levels'][0], b['levels'][-1]}:
                    rows = bd.rows_of(NOW, b, level, h)
                    here = [a for a in b['attacks'] if str(level) in a['lv']]
                    self.assertEqual(sorted(r['key'] for r in rows), sorted(a['key'] for a in here), slug)
                    self.assertEqual(sum(bd.tally(rows).values()), len(here), slug)
                    by = {r['key']: r for r in rows}
                    for a in here:
                        _a, pieces = self.raw(slug, a['key'], level)
                        kinds = [self.kind_of(a, p, i, h) for i, p in enumerate(pieces)]
                        want = min(kinds, key=lambda x: (bd.KINDS.index(x[0]), -x[1]))
                        r = by[a['key']]
                        self.assertEqual((r['cls'], round(r['pct'], 6)), (want[0], round(want[1], 6)), (slug, a['key'], level))
                        seen += len(pieces) > 1
                        changed += want != kinds[0]
        self.assertGreater(seen, 500)
        self.assertGreater(changed, 100)

    def test_a_tier_counts_a_hit_once(self):
        """Боссы карт тира: босс — один, его удары — по разу, вид боя — по худшему куску. Пересчитано по файлу заново."""
        ru, softer = NOW.lang('ru'), 0
        for h in (self.CAPPED, H82, self.BARE):
            for level in (65, 80):
                t = bd.tier_block(NOW, h, level, ru)
                worst = dict.fromkeys(bd.KINDS, 0)
                first = dict(worst)
                hits = {}
                for s in NOW.maps:
                    got = [[self.kind_of(a, p, i, h)[0] for i, p in enumerate(self.raw(s, a['key'], level)[1])]
                           for a in NOW.bosses[s]['attacks'] if str(level) in a['lv']]
                    if got:
                        hits[s] = len(got)
                        worst[min((k for ks in got for k in ks), key=bd.KINDS.index)] += 1
                        first[min((ks[0] for ks in got), key=bd.KINDS.index)] += 1
                self.assertEqual((t['c'], t['m']), (worst, len(hits)), level)
                self.assertEqual(kinds_of(NOW, h, level), worst)
                softer += worst != first                                         # по числам сайта было бы мягче
                for m in t['maps']:
                    if not m.get('content'):
                        self.assertEqual(m['m'], sum(hits[s] for s in m['keys']), m['map'])
        self.assertTrue(softer)

    def test_the_stone_and_the_same_piece(self):
        """Окно путевого камня: «без камня» — число того же куска, что стоит в строке, поэтому с камнем не меньше; прибавка камня —
        по ударам, а не по кускам, и мерой того, чем удар хуже этому герою."""
        ru, h = NOW.lang('ru'), self.CAPPED
        for st in ({'extra': {'chaos': 24}}, {'maxres': 10, 'pen': 16}, {'abreak': True}):
            got = bd.stone_tier(NOW, h, 80, ru, st, {'one': st})
            for s, rows in got['hits'].items():
                lines = {r['key']: r for r in bd.rows_of(NOW, NOW.bosses[s], 80, h, st)}
                for r in rows:
                    self.assertGreaterEqual(r['pct'], r['pct0'], (s, r['key'], st))
                    x = lines[r['key']]
                    alone = bd.value(NOW, x['how'], x['hits'], x['types'], h) / h['pool'] * 100
                    self.assertEqual(r['pct0'], bd.shown(alone), (s, r['key'], st))
        blows = bd._measured(NOW, h, 80)
        self.assertEqual(len(blows), sum(str(80) in a['lv'] for s in NOW.maps for a in NOW.bosses[s]['attacks']))
        self.assertTrue(all(len({p[0] for p in pieces}) == 1 for pieces in blows))
        # «Кровопад» Варлока: удар и кровь в секунду — в счёт прибавки идёт то, что герою хуже
        where = [(s, a['key']) for s in NOW.maps for a in NOW.bosses[s]['attacks'] if '80' in a['lv']]
        for (s, key), pieces in zip(where, blows):
            self.assertEqual(pieces[0][0], self.row(s, key, 80, h)['how'], (s, key))


# Окно путевого камня (задание work/bestiary/TASK-waystone-2026-12-03.md): герой и камень макета
# work/bestiary/waystone-mock/tools (hero.json, stone.txt) — числа переписаны сюда
H64 = hero(956, 854, 627, 26, 28, 45, 0)
STONE = {'extra': {'chaos': 8}, 'critm': 13, 'pen': 7, 'maxres': 4}
SINGLES = {'chaos': {'extra': {'chaos': 8}}, 'crit': {'critm': 13}, 'pen': {'pen': 7}, 'maxres': {'maxres': 4}}
# свойства камня, меняющие удар, — наибольшие числа полосы T16 (данные игры): с ними счёт не меньше, чем без камня
ALL_STONES = [{'dmg': 24}, {'extra': {'fire': 24}}, {'extra': {'cold': 24}}, {'extra': {'lightning': 24}},
              {'extra': {'chaos': 24}}, {'critm': 30}, {'pen': 16}, {'maxres': 10}, {'abreak': True},
              {'dmg': 24, 'extra': {'fire': 24, 'chaos': 24}, 'critm': 30, 'pen': 16, 'maxres': 10, 'abreak': True}]


@unittest.skipIf(DATA is None, 'в каталоге нет файла ударов (catalog/build_bosses.py)')
class StoneTest(unittest.TestCase):
    def test_mock_case(self):
        """Камень макета (доп. хаос 8%, бонус крита +13%, пробивание 7%, −4% максимума) на герое макета, T2 (зона 66):
        боссов с ударом «убьёт» — 57 из 85, только «может убить» — 25 (вместе 82, как прежнее «убьют 82»); без камня — 48
        и 30, как у блока боссов «Игры»; прибавка урона по герою: хаос +17% (у макета 18%: по правилу игры прибавку «в виде
        доп. урона» получают только попадания), крит +10%, пробивание +3%, максимум сопротивлений — 0; «Ручей» Тьерни:
        «Удар по земле» 91% → 117%, «может убить» только критом."""
        li = DATA.lang('ru')
        got = bd.stone_tier(DATA, H64, 66, li, STONE, SINGLES)
        self.assertEqual((got['c'], got['m'], got['c0'], got['lv']),
                         ({'one': 57, 'may': 25, 'safe': 3}, 85, {'one': 48, 'may': 30, 'safe': 7}, 'deadly'))
        self.assertEqual(got['c0'], bd.tier_block(DATA, H64, 66, li)['c'])
        self.assertEqual({k: round(v) for k, v in got['more'].items()}, {'chaos': 17, 'crit': 10, 'pen': 3, 'maxres': 0})
        self.assertEqual(got['more']['maxres'], 0.0)
        creek = next(m for m in got['maps'] if m['map'] == 'Ручей' and 'Лес' in m['biomes'])
        self.assertEqual((creek['c'], creek['m'], creek['c0']), ({'one': 0, 'may': 1, 'safe': 7}, 8, {'one': 0, 'may': 0, 'safe': 8}))
        top = got['hits'][creek['keys'][0]][0]
        self.assertEqual((top['name'], round(top['pct']), round(top['pct0']), top['cls'], top['why']),
                         ('Удар по земле', 117, 91, 'may', 'crit'))
        self.assertEqual(top['types'], ['physical', 'chaos'])          # «Удар по земле» с доп. хаосом камня
        self.assertNotIn('lever', creek)                                     # ступени «как защититься» нет
        self.assertFalse({'biomes', 'groups'} & set(got))                     # «Где безопаснее» — не в карточке камня

    def test_without_stone_is_the_block(self):
        """Без свойств, меняющих удар, — числа блока боссов, число в число: пустой камень, камень с нулями; «без камня» у
        каждой карты и каждого удара — счёт блока."""
        li = DATA.lang('ru')
        for h in (H61, H17, H82, H64):
            for level in (65, 70, 80):
                base, n = bd.stage(DATA, h, level)
                for st in (None, {}, {'dmg': 0, 'pen': 0, 'maxres': 0, 'critm': 0, 'extra': {}}):
                    got, m = bd.stage(DATA, h, level, st)
                    self.assertEqual(m, n)
                    self.assertEqual([[(r['value'], r['cls'], r['why']) for r in x[4]] for x in got],
                                     [[(r['value'], r['cls'], r['why']) for r in x[4]] for x in base])
                tier = bd.stone_tier(DATA, h, level, li, STONE, {})
                self.assertEqual(tier['c0'], n)
                rows = {s: rows for s, _lv, _c, _m, rows in base}
                for mp in tier['maps']:
                    self.assertEqual(mp['c0'], bd.tally([r for s in mp['keys'] for r in rows[s]]))
                for s, hits in tier['hits'].items():
                    self.assertEqual(sorted(round(r['pct0'], 1) for r in hits), sorted(round(r['pct'], 1) for r in rows[s]))

    def test_rules_of_the_game(self):
        """Правила игры: доп. урон и пробивание — только у попаданий (вики, «Damage conversion», «Penetration»), пробивание
        — не ниже 0%; минус к максимуму — и хаосу («maximum Player Resistances»); пробой брони — брони нет; бонус крита — к
        множителю крита попаданий."""
        h = hero(1000, 0, 2000, 5, -10, 80, 75)
        hit = [('cold', 100.0), ('fire', 100.0), ('physical', 300.0)]
        o0, c0 = bd.parts(hit, h, 1.0, 'dot')
        self.assertEqual(bd.stone_parts(hit, h, 1.0, 'dot', {'extra': {'chaos': 20}, 'pen': 10}), (o0, c0))
        # попадание: огонь 5% − 10 → 0% (не ниже нуля), холод −10% пробиванием не трогается
        o1, _c = bd.stone_parts([('fire', 100.0)], h, 1.0, 'hit', {'pen': 10})
        self.assertAlmostEqual(o1, 100.0)
        o1, _c = bd.stone_parts([('cold', 100.0)], h, 1.0, 'hit', {'pen': 10})
        self.assertAlmostEqual(o1, 110.0)
        # доп. урон: 20% ВСЕГО урона удара сверху хаосом (500 × 0,2 = 100 хаоса при 75% → 25)
        _o, c1 = bd.stone_parts(hit, h, 1.0, 'hit', {'extra': {'chaos': 20}})
        self.assertAlmostEqual(c1, 25.0)
        # максимум ниже на 10: молния 80 → 65, хаос 75 → 65
        o1, c1 = bd.stone_parts([('lightning', 100.0), ('chaos', 100.0)], h, 1.0, 'hit', {'maxres': 10})
        self.assertAlmostEqual((o1, c1), (35.0, 35.0))
        # пробой брони: физический удар как у героя без брони
        self.assertEqual(bd.stone_parts([('physical', 300.0)], h, 1.0, 'hit', {'abreak': True}),
                         bd.parts([('physical', 300.0)], dict(h, armour=0), 1.0, 'hit'))
        # бонус крита — к множителю крита попадания, не урона во времени
        a = next(x for x in DATA.bosses['syvora']['attacks'] if x['lv'].get('65') and x['lv']['65'][0] == 'hit')
        how, types = a['lv']['65'][0], sorted(a['lv']['65'][1].items())
        n = a.get('hits') or 1
        base = bd.split(DATA, how, n, types, dict(h, armour=0))
        more = bd.split(DATA, how, n, types, dict(h, armour=0), {'critm': 30})
        self.assertAlmostEqual(sum(more) / sum(base), (DATA.crit + 0.3) / DATA.crit)

    def test_stone_never_counts_fewer(self):
        """Каждое свойство, меняющее удар, и все вместе, наибольшими числами T16, — на каждом ударе каждого босса карт
        на уровнях 65, 72, 80 и на каждом герое: с камнем удар не меньше; боссов с «убьёт» не меньше, с «убьёт» или «может
        убить» — тоже; прибавка не отрицательна. На текущем каталоге — тоже: там удары бывают из нескольких кусков."""
        errors = []
        games = [DATA] + [NOW] * (NOW is not None and NOW.game != DATA.game)
        heroes = (H61, H17, H82, H64, hero(1, 3000, 0, 75, 75, 75, 75), hero(5000, 0, 20000, -30, -30, -30, -60))
        for data, h, level in itertools.product(games, heroes, (65, 72, 80)):
            blows = bd._measured(data, h, level)
            before, a = bd._values(data, h, blows, None), bd.stage_danger(data, h, level)
            for st in ALL_STONES:
                after, b = bd._values(data, h, blows, st), bd.stage_danger(data, h, level, st)
                errors += [(level, st) for x, y in zip(before, after) if y < x - 1e-9]
                if b['one'] < a['one'] or b['one'] + b['may'] < a['one'] + a['may'] or b['risk'] < a['risk']:
                    errors.append(('count', level, st))
                if bd.more(before, after) < 0:
                    errors.append(('more', level, st))
        self.assertEqual(errors[:5], [])


@unittest.skipIf(DATA is None, 'в каталоге нет файла ударов (catalog/build_bosses.py)')
class SiteTest(unittest.TestCase):
    def test_numbers_equal_the_site(self):
        """Сверка с сайтом на данных 0.5.5.10 и на текущем каталоге."""
        self.site(DATA, 14000)
        if NOW is not None and NOW.game != DATA.game:
            self.site(NOW, 14000)

    def site(self, DATA, least):
        """Сверка с сайтом по ВСЕМ ударам всех боссов на всех уровнях: число программы при сопротивлениях страницы (карты,
        их контент и верховные — 75%, испытания и храм — 75% с уровня T1, остальное — 0%), без брони и без крита равно
        числу таблицы сайта (work/site/tools/bosses/pages.py: Section.res и Section.danger — top), серия — всей серией.
        У удара из нескольких кусков — то же и у каждого из остальных."""
        root = HERE.parent
        pages_dir = root / 'work' / 'site' / 'tools' / 'bosses'
        calc = root / 'work' / 'site' / 'src' / 'bosses' / ('calc-%s.json' % DATA.game)
        if not calc.is_file() or not (pages_dir / 'pages.py').is_file():
            self.skipTest('нет расчёта сайта рядом (work/site)')
        sys.path.insert(0, str(pages_dir))
        import pages
        site = json.loads(calc.read_text(encoding='utf-8'))['bosses']
        sec = pages.Section.__new__(pages.Section)
        sec.crit = 1 + json.loads(calc.read_text(encoding='utf-8'))['head'].get('critBonus', 30) / 100.0
        crit, DATA.crit = DATA.crit, 1.0
        checked = 0
        try:
            for slug, b in site.items():
                mine = DATA.bosses[slug]
                # удары в файле — в том же порядке, что в расчёте (под сомнением в файл не идут)
                shown = [a for a in b['attacks'] if not any(e.get('rules') or e.get('doubt') for e in a['levels'].values())]
                self.assertEqual([a['key'] for a in shown], [x['key'] for x in mine['attacks']], slug)
                for a, m in zip(shown, mine['attacks']):
                    self.assertEqual(set(m['lv']), set(a['levels']), '%s %s' % (slug, a['key']))
                    for level, e in a['levels'].items():
                        res = sec.res(b, int(level))
                        h = hero(10 ** 9, 0, 0, res, res, res, res)
                        want = sec.danger(a, e, res, 'ru')['top']
                        how, n = m['lv'][level][0], m.get('hits') or 1
                        if how == 'often':          # сайт — «за попадание, раз в 0,1 с», программа — за секунду
                            want /= a['rate']
                        got = bd.value(DATA, how, n, sorted(m['lv'][level][1].items()), h)
                        self.assertAlmostEqual(got, want, delta=max(0.01, abs(want) * 1e-9), msg='%s %s %s' % (slug, a['key'], level))
                        checked += 1
                        rest = m['lv'][level][3] if len(m['lv'][level]) > 3 else []
                        self.assertEqual(len(rest), len(e.get('more', ())), (slug, a['key'], level))
                        for p, (how, hi, _lo) in zip(e.get('more', ()), rest):
                            self.assertAlmostEqual(bd.value(DATA, how, 1, sorted(hi.items()), h), sec.danger({}, p, res, 'ru')['top'],
                                                   delta=0.01, msg='%s %s %s' % (slug, a['key'], level))
        finally:
            DATA.crit = crit
        self.assertGreater(checked, least)


class OneNumberTest(unittest.TestCase):
    """Боссы карт одним числом (stage_danger, risk): средний по боссам шанс, что сильнейший удар убьёт, если попал. Слова автора
    2026-12-30: «6 перетекают из одной категории в другую … это так сказать расшифровка некого единого параметра»."""

    @staticmethod
    def one(how, hi, lo, h, hits=1, per=None):
        """Шанс одного удара: hi и lo — {тип: верх и низ разброса}."""
        types = sorted(hi.items())
        return bd.deadly(NOW, how, hits, types, bd.kind(NOW, how, hits, per, types, sorted(lo.items()), h), h)

    def test_a_hit(self):
        """Доля бросков, что убивают, и крит монстра 5%: он бьёт сильнее в NOW.crit раз."""
        self.assertEqual(NOW.crit, 1.3)
        h = hero(1000, 0, 0, 0, 0, 0, 0)
        cold = lambda lo, hi, **more: round(self.one('hit', {'cold': hi}, {'cold': lo}, h, **more), 4)      # noqa: E731
        self.assertEqual([cold(1000, 1200), cold(600, 1400), cold(900, 1000), cold(700, 760)],
                         [1.0, round(0.95 * 0.5 + 0.05 * (1.3 * 1400 - 1000) / (1.3 * 800), 4), round(0.05 * 1.0, 4), 0.0])
        self.assertEqual(cold(300, 700, hits=2), cold(600, 1400))       # серия — вся сразу
        self.assertEqual(cold(1000, 1000), 1.0)                         # разброса нет
        self.assertEqual(cold(800, 800), 0.05)                          # убивает только крит

    def test_a_burn_and_a_beam(self):
        """Урон во времени и луч — без скачка между «убьёт» и «не убьёт»: по секундам от 1 до 3, по попаданиям от 3 до 6."""
        h = hero(1000, 0, 0, 0, 0, 0, 0)
        burn = lambda n: self.one('dot', {'fire': n}, {'fire': n}, h)       # noqa: E731
        self.assertEqual([round(burn(n), 4) for n in (1000, 1000 / 1.5, 500, 1000 / 3, 300)], [1.0, 0.75, 0.5, 0.0, 0.0])
        beam = lambda n: self.one('beam', {'fire': n}, {'fire': n}, h)      # noqa: E731
        self.assertEqual([round(beam(n), 4) for n in (1000 / 3, 1000 / 4.5, 100)], [1.0, 0.5, 0.0])

    def test_the_kinds_and_their_mean(self):
        """«Убьёт» — 1, «не убьёт» — 0, между ними — «может»; число — среднее по боссам, у босса — его худший удар."""
        boss = lambda *hits: {'section': 'maps', 'attacks': [      # noqa: E731
            {'key': str(i), 'n': 0, 'lv': {'80': ['hit', {'cold': hi}, {'cold': lo}]}} for i, (lo, hi) in enumerate(hits)]}
        h = hero(1000, 0, 0, 0, 0, 0, 0)

        def told(*bosses):
            names = dict(enumerate(bosses))
            data = types.SimpleNamespace(kinds=True, crit=1.3, memo={}, bosses=names, maps=list(names))
            return bd.stage_danger(data, h, 80)
        dead, safe, coin = boss((1100, 1200)), boss((100, 200)), boss((600, 1400), (100, 200))
        self.assertEqual(told(dead, safe), {'one': 1, 'may': 0, 'safe': 1, 'risk': 50})
        self.assertEqual(told(dead, safe, coin, coin), {'one': 1, 'may': 2, 'safe': 1, 'risk': 51})
        self.assertEqual([told(*x)['risk'] for x in ([dead], [safe], [])], [100, 0, 0])
        # не все убьют — не 100, хоть один может — не 0
        self.assertEqual((told(*[dead] * 400, safe)['risk'], told(*[safe] * 400, coin)['risk']), (99, 1))

    def test_the_guard_only_lowers_it(self):
        """Защита растёт — число только падает. Сумма «наверняка» и «могут» при этом местами стоит, а «могут» растут: по ним одним
        защиту не прочесть."""
        for level in (65, 77, 80):
            seen, grew, stood = [], 0, 0
            for k in range(61):
                m = 1.05 ** k
                seen.append(bd.stage_danger(NOW, bd.hero_of({'life': 1000 * m, 'es': 500 * m, 'armour': 500 * m, 'res_fire': 60, 'res_cold': 60,
                                                             'res_lightning': 60, 'res_chaos': 0}, {}), level))
            for a, b in zip(seen, seen[1:]):
                self.assertLessEqual(b['risk'], a['risk'], level)
                grew += b['may'] > a['may']
                stood += b['one'] + b['may'] == a['one'] + a['may'] and b['one'] != a['one']
            self.assertLess(seen[-1]['risk'], seen[0]['risk'] - 30)
            self.assertTrue(grew and stood, (level, grew, stood))


class WindowRowTest(unittest.TestCase):
    """Строка окна сравнения о боссах тира (server.App._boss_counts) — о тех же двух героях, что само сравнение: с лучшими рунами."""

    def test_the_heroes_are_those_of_the_comparison(self):
        app, level = types.SimpleNamespace(_bz_mem={}), 78
        tot = {'life': 1003, 'es': 1039, 'armour': 627, 'res_fire': 16, 'res_cold': 38, 'res_lightning': 32, 'res_chaos': 0}
        count = lambda st, side, t=tot: server.App._boss_counts(app, NOW, (t, {}), st, side, level, False)      # noqa: E731
        real = lambda **more: bd.stage_danger(NOW, bd.hero_of(dict(tot, **more), {}), level)                    # noqa: E731
        self.assertEqual(count({}, 0), real())
        st = {'fitted': {'res_fire': (16, 75), 'res_cold': (38, 75), 'res_lightning': (32, 75)}}
        self.assertEqual((count(st, 0), count(st, 1)), (real(), real(res_fire=75, res_cold=75, res_lightning=75)))
        self.assertLess((count(st, 1)['one'], count(st, 1)['risk']), (count(st, 0)['one'], count(st, 0)['risk']))
        # те же числа героя — тот же счёт, второй раз не считают
        with mock.patch.object(bd, 'stage_danger', side_effect=AssertionError):
            self.assertLess(count(st, 1)['one'], count(st, 0)['one'])
        self.assertIsNone(count({}, 0, {}))         # чисел героя нет


if __name__ == '__main__':
    unittest.main()
