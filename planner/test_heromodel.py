# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Модель стата героя (heromodel.py): база героя, дерево, награды из лога, «увеличения», «more», увеличение и «больше» одной
вещи, прибавка от числа на надетом предмете, порог с прибавками; сравнение вещей итогом героя; числа узлов дерева
(treegeo.stat_reader).
Запуск: python -X utf8 -m unittest planner.test_heromodel"""
import copy
import functools
import json
import math
import os
import re
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import hands  # noqa: E402
import herodamage  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import test_herostats  # noqa: E402
import test_itemstats  # noqa: E402
import treegeo  # noqa: E402


def cat_with_layers():
    """Учебный каталог со слоями модели героя: «увеличение» ЭЩ (es_pct, амулет), «more» здоровья, увеличение защиты
    щита, прибавка к максимуму сопротивления холоду и герой без снаряжения (28 + 12 за уровень + 2 за силу)."""
    cat = copy.deepcopy({k: v for k, v in test_itemstats.CAT.items() if not k.startswith('_')})     # без указателей, посчитанных раньше
    st = cat['stats']
    st['stats']['es'].update(inc=['es_pct', 'defences_pct'], more=['es_more'], **{'from': {'Shield': ['shield_defences_pct']}})
    st['stats']['armour'].update(inc=['armour_pct', 'defences_pct'], **{'from': {'Shield': ['shield_defences_pct']}})
    st['stats']['life'].update(inc=['life_pct'], more=['life_more'])
    st['stats']['res_cold'].update(capUp=['max_cold'])
    st['stats']['spirit'].update(inc=['spirit_pct'])
    st['hero'] = {'life': {'start': 28, 'perLevel': 12, 'per': {'str': 2}}}
    ru = cat['lang']['ru']['stats']
    ru.update({'es_pct': ['#% увеличение максимума энергетического щита'], 'armour_pct': ['#% повышение брони'],
               'max_cold': ['#% к максимуму сопротивления холоду'], 'life_pct': ['#% увеличение максимума здоровья']})
    fam = test_itemstats.fam
    cat['mods']['EsPct|prefix|es_pct'] = fam('EsPct', 'prefix', ['es_pct'], [(1, [[10, 30]], ['amulet'])])
    cat['mods']['Es|prefix|es'] = fam('Es', 'prefix', ['es'], [(1, [[20, 40]], ['amulet'])])
    return cat


def cat_with_numbers():
    """Тот же каталог со строками о числе надетого предмета — всех видов, что есть в игре: «+1 к уклонению за каждые 1
    энергетического щита на надетом шлеме», «+1 к здоровью за каждые 8 брони …» (за сколько — в самой строке), «+1 к ЭЩ за каждые 12
    уклонения на надетом нательном доспехе» (число строки и есть «за каждые»), «… в размере 50% от …» (доля); «в два раза больше
    уклонения от надетого шлема и сапог», «вдвое меньше — от нательного доспеха», «на 50% больше брони от него»; «вы не можете
    получать дух от снаряжения». Уклонение героя без снаряжения — 7, как в игре."""
    cat = cat_with_layers()
    st = cat['stats']
    st['order'].append('evasion')
    st['stats']['evasion'] = {
        'ids': ['ev'], 'local': ['local_ev'], 'prop': 'evasion', 'inc': ['ev_pct', 'defences_pct'],
        'fromMore': {'Helmet': {'ev_doubled': 100}, 'Boots': {'ev_doubled': 100}, 'Body Armour': {'ev_halved': -50}},
        'byItem': {'ev_per_helmet_es': {'of': 'es', 'on': ['Helmet'], 'per': 1}}}
    st['stats']['es']['byItem'] = {'es_per_x_body_ev': {'of': 'evasion', 'on': ['Body Armour'], 'per': 'x'},
                                   'es_from_str': {'of': 'req.str', 'on': ['Helmet', 'Body Armour', 'Boots'], 'per': '%'}}
    st['stats']['life']['byItem'] = {'life_per_8_helmet_armour': {'of': 'armour', 'on': ['Helmet'], 'per': 8},
                                     'life_from_body_es': {'of': 'es', 'on': ['Body Armour'], 'per': '%'}}
    st['stats']['armour']['from']['Body Armour'] = ['body_pct']
    st['stats']['armour']['fromMore'] = {'Body Armour': {'body_more': 1}}
    st['stats']['spirit'].update(byItem={'spirit_per_x_body_es': {'of': 'es', 'on': ['Body Armour'], 'per': 'x'}},
                                 notFromGear=['Cannot gain Spirit from Equipment'])
    st['hero']['evasion'] = {'start': 7}
    ru = cat['lang']['ru']
    ru['stats'].update({'ev': ['# к уклонению'], 'local_ev': ['# к уклонению'],
                        'life_per_8_helmet_armour': ['# к максимуму здоровья за каждые 8 брони на надетом шлеме']})
    ru['props']['Уклонение'] = 'evasion'
    ru['statNames']['evasion'] = ['Уклонение', 'Уклонение']
    return cat


def hat(*lines, es=0, ev=0, ar=0):
    """Шлем с числами защиты, как они написаны на нём."""
    return test_herostats.text('Шлемы', 'Шапка мудреца', *lines,
                               props=[s % n for s, n in (('Броня: %d', ar), ('Уклонение: %d', ev), ('Энергетический щит: %d', es)) if n])


def vest(*lines, es=0, ev=0, ar=0):
    """Нательный доспех с числами защиты, как они написаны на нём."""
    return test_herostats.text('Нательные доспехи', 'Полные латы', *lines,
                               props=[s % n for s, n in (('Броня: %d', ar), ('Уклонение: %d', ev), ('Энергетический щит: %d', es)) if n])


AMULET = 'Солнечный амулет'


def amulet(*lines):
    return test_herostats.text('Амулеты', AMULET, *lines)


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.cat = cat_with_layers()

    def item(self, txt):
        return itemcopy.identify(self.cat, itemcopy.parse(txt))

    def p(self, txt):
        return itemstats.passport(self.cat, self.item(txt))

    def test_hero_base_by_level_and_strength(self):
        """Здоровье героя без снаряжения: 28 на 1 уровне, +12 за уровень, +2 за единицу силы (poe2wiki: Life)."""
        self.assertEqual(heromodel.hero_base(self.cat, 'life', 1, {}), (28, [(28, 'level')]))
        self.assertEqual(heromodel.hero_base(self.cat, 'life', 62, {'str': 82}), (924, [(760, 'level'), (164, 'str')]))
        self.assertEqual(heromodel.hero_base(self.cat, 'life', None, {'str': 82}), (0, []))     # уровня ещё нет
        self.assertEqual(heromodel.hero_base(self.cat, 'es', 62, {}), (0, []))                  # правила нет

    def test_a_percent_on_an_item_is_a_percent_of_the_hero(self):
        """«12% увеличение максимума ЭЩ» на амулете — не число амулета, а процент ко всему ЭЩ героя; у доспеха строка
        «% повышение брони» меняет его собственное число (она уже внутри «Броня: 300»)."""
        p = self.p(amulet('12% увеличение максимума энергетического щита'))
        self.assertEqual((p['stats'], [(x['stat'], x['layer'], x['v']) for x in p['layered']]), ({}, [('es', 'inc', 12)]))
        p = self.p(test_herostats.body('20% повышение брони', armour=300))
        self.assertEqual((p['stats'].get('armour'), p['layered']), (300, []))
        # вставка в гнезде — не вещь: без неё и её процента нет
        p = self.p(amulet('12% увеличение максимума энергетического щита (rune)'))
        self.assertEqual((len(p['layered']), itemstats.bare(p)['layered']), (1, []))
        # страница видит процент своей строкой паспорта
        rows = itemstats.view(self.cat, self.item(amulet('12% увеличение максимума энергетического щита')))['rows']
        self.assertEqual([(r['id'], r['value'], r['unit'], r.get('layer')) for r in rows], [('es', 12, '%', 'inc')])

    def test_totals_add_up_flat_increased_and_more(self):
        """итог = (база + плоское) × (1 + увеличения) × more. ЭЩ: шапка 100 + амулет 30 плоских; дерево +150%, амулет +20%,
        награда «30% увеличение глобальной брони, уклонения и ЭЩ» (лог) → 130 × 3,0 = 390; «more» дерева +10% → 429."""
        values = {'n1': [['es_pct', 150]], 'n2': [['es_more', 10]], 'n3': [['life_pct', 8], ['life_more', 15]]}
        events = [{'type': 'reward', 'text': '30% увеличение глобальной брони, уклонения и энергетического щита',
                   'keys': ['defences_pct']},
                  {'type': 'reward', 'text': '+30 к духу', 'keys': ['spirit', 'spirit_eq']},
                  {'type': 'reward', 'text': 'очки пассивных умений: +2', 'keys': ['passive_points']}]
        ctx = heromodel.context(self.cat, values, ['n1', 'n3'], events, level=10, attrs={'str': 20})
        hat = (self.p(test_herostats.text('Шлемы', 'Шапка мудреца', props=['Энергетический щит: 100'])), 'Helmet')
        amu = (self.p(amulet('+30 к максимуму энергетического щита', '20% увеличение максимума энергетического щита')), 'Amulet')
        t = heromodel.totals(self.cat, ctx, [hat, amu])
        self.assertEqual((t['es']['flat'], t['es']['inc'], t['es']['mult'], t['es']['total']), (130, 200, 3.0, 390))
        # награда «к духу» пишется в лог двумя кодами одного стата — идёт один раз
        self.assertEqual(t['spirit']['total'], 30)
        # здоровье: 28 + 12 × 9 + 2 × 20 = 176; +8% дерева, more 15%: 176 × 1,08 × 1,15 = 218,6 → окно пишет 219
        self.assertEqual((t['life']['flat'], t['life']['total'], t['life']['parts']['base']), (176, 219, [(136, 'level'), (40, 'str')]))
        ctx = heromodel.context(self.cat, values, ['n1', 'n2'], events, level=10)
        self.assertEqual(heromodel.totals(self.cat, ctx, [hat, amu])['es']['total'], 429)
        # отмеченная рукой награда, которой нет в логе (given), — плоским
        ctx = heromodel.context(self.cat, values, [], [], level=10, given={'spirit': 40})
        self.assertEqual(heromodel.totals(self.cat, ctx, [])['spirit']['total'], 40)

    def test_lines_that_take_turns_count_what_is_always_there(self):
        """«Если недавно вы получали удар» и «если не получали» — герой всегда в одном из двух состояний: в счёт идёт меньшая из сумм. Пара
        узлов «+100% / −30%» и «−30% / +100%» — +70%; строка только об одном состоянии — ничего; один узел пары — его минус."""
        self.cat['stats']['stats']['armour']['either'] = [['ar_if_hit'], ['ar_if_not']]
        values = {'flee': [['ar_if_hit', 100], ['ar_if_not', -30]], 'plan': [['ar_if_hit', -30], ['ar_if_not', 100]],
                  'hit': [['armour_pct', 20], ['ar_if_hit', 40]], 'calm': [['ar_if_not', 25]]}
        for nodes, inc in ((('flee', 'plan'), 70), (('hit',), 20), (('calm',), 0), (('hit', 'calm'), 45), (('flee',), -30), (('plan',), -30),
                           (('flee', 'plan', 'calm'), 70), (('flee', 'plan', 'hit', 'calm'), 115), ((), 0)):
            with self.subTest(nodes=nodes):
                got = heromodel.totals(self.cat, heromodel.context(self.cat, values, nodes, [], level=10), [])['armour']
                self.assertEqual((got['inc'], got['mult']), (inc, 1 + inc / 100))

    def test_a_companion_beside_the_hero(self):
        """«20% увеличение брони …, пока рядом компаньон»: итог стата прежний, near — во сколько раз он больше рядом с компаньоном: процент
        складывается с прочими. Компаньона у героя нет или стата нет — нет и near."""
        self.cat['stats']['stats']['armour']['near'] = self.cat['stats']['stats']['es']['near'] = ['def_near']
        values = {'n1': [['armour_pct', 100]], 'n2': [['def_near', 20]], 'n3': [['def_near', 10]]}
        items = [(self.p(test_herostats.body(armour=300)), 'Body Armour')]
        for companion, near in ((True, 2.3 / 2), (False, None)):
            got = heromodel.totals(self.cat, heromodel.context(self.cat, values, ['n1', 'n2', 'n3'], [], level=10, companion=companion), items)
            self.assertEqual((got['armour']['total'], got['armour'].get('near'), got['es'].get('near')), (600, near, None))

    def test_stages_that_a_hit_takes_away(self):
        """«Танцующий с ветром»: 10% «больше» за ступень, их 3, ступень — за 1,18 секунды, а удар снимает все. Окно персонажа пишет число со
        всеми; удар босса застаёт на герое 2,25 ступени, обычного монстра — 1,44: итог и near — с ними."""
        boss, crowd = (sum(math.exp(-n * 1.18 / gap) for n in (1, 2, 3)) for gap in (8.0, 3.0))
        self.assertEqual((round(boss, 2), round(crowd, 2)), (2.25, 1.44))
        self.cat['stats']['stats']['armour']['near'] = ['def_near']
        values, items = {'n1': [['armour_pct', 100]], 'n2': [['def_near', 30]]}, [(self.p(test_herostats.body(armour=300)), 'Body Armour')]
        for beside in (False, True):
            ctx = heromodel.context(self.cat, values, ['n1', 'n2'], [], level=10, companion=beside, stages=[('armour', 10, 3, 1.18)])
            got = heromodel.totals(self.cat, ctx, items)
            k = 2.3 / 2 if beside else 1
            self.assertEqual(got['armour']['total'], math.floor(600 * (1 + boss / 10) + 0.5))
            self.assertAlmostEqual(got['armour']['near'], k * (1 + crowd / 10) / (1 + boss / 10))
            self.assertEqual((heromodel.seen(got['armour']), heromodel.shown(got)), (round(600 * k * 1.3), (('armour', round(600 * k * 1.3)),)))
        # ступеней нет — всё как было, и число окна то же, что в счёте
        plain = heromodel.totals(self.cat, heromodel.context(self.cat, values, ['n1'], [], level=10), items)
        self.assertEqual((plain['armour']['total'], heromodel.seen(plain['armour']), heromodel.shown(plain)), (600, 600, ()))
        self.assertIsNone(heromodel.seen(None))

    def test_increase_of_one_item_and_the_cap(self):
        """«… с надетого щита» — процент к собственному числу щита, он складывается с общими, а не множит их (игроки сверяли с
        окном героя, форум игры, темы 3706571 и 3865720); прибавка к максимуму сопротивления поднимает порог; штраф актов
        ложится на сопротивление; стат, который дерево обнуляет, — без итога."""
        self.cat['stats']['stats']['res_cold']['act_penalty'] = True
        values = {'s': [['shield_defences_pct', 50]], 'm': [['max_cold', 2]], 'c': [['cold', 10]], 'e': [['es_pct', 100]],
                  'x': [['es_more', 10]]}
        ctx = heromodel.context(self.cat, values, ['s', 'm', 'c'], [], level=10, penalty=30, voided={'life'})
        shield = test_herostats.text('Щиты', 'Шапка мудреца', props=['Энергетический щит: 40'])   # класс вещи — из пары ниже
        t = heromodel.totals(self.cat, ctx, [(self.p(shield), 'Shield'), (self.p(amulet('+20 к максимуму энергетического щита')), 'Amulet')])
        self.assertEqual((t['es']['total'], t['es']['from']), (80, {'Shield': 50}))          # 40 × 1,5 + 20
        # общие 100% и 50% щита — это 40 × 2,5 + 20 × 2 = 140, а не 40 × 1,5 × 2 + 40 = 160; «больше» героя — на всё
        ctx = heromodel.context(self.cat, values, ['s', 'e'], [], level=10)
        two = [(self.p(shield), 'Shield'), (self.p(amulet('+20 к максимуму энергетического щита')), 'Amulet')]
        es = heromodel.totals(self.cat, ctx, two)['es']
        self.assertEqual((es['total'], es['mult'], heromodel.own_mult(es, 'Shield'), heromodel.own_mult(es, 'Amulet')), (140, 2.0, 2.5, 2.0))
        ctx = heromodel.context(self.cat, values, ['s', 'e', 'x'], [], level=10)
        es = heromodel.totals(self.cat, ctx, two)['es']
        self.assertEqual((es['total'], heromodel.own_mult(es, 'Shield')), (154, 2.75))
        ctx = heromodel.context(self.cat, values, ['s', 'm', 'c'], [], level=10, penalty=30, voided={'life'})
        self.assertEqual((t['res_cold']['total'], t['res_cold']['cap']), (-20, 77))           # 10 − 30; порог 75 + 2
        self.assertIsNone(t['life']['total'])

    def test_a_node_line_with_one_number_sets_the_stat(self):
        """Задание 21, В: взятый узел, чья строка обнуляет стат и несёт одно число («Maximum Life is 1» — «Иммунитет к
        хаосу»), ставит итог стата этим числом из строки узла (данные игры), что бы ни давали уровень и вещи; строка без
        одного числа или только имя стата (как прежде) — итога нет."""
        hat = (self.p(amulet('+20 к максимуму здоровья')), 'Amulet')

        def life(voided):
            ctx = heromodel.context(self.cat, {}, [], [], level=10, voided=voided)
            return heromodel.totals(self.cat, ctx, [hat])['life']['total']
        self.assertGreater(life(None), 100)
        self.assertEqual(life({'life': {'node': 'Иммунитет к хаосу', 'line': 'Maximum Life is 1'}}), 1)
        self.assertEqual(life({'life': {'node': 'Проба', 'line': 'Maximum Life is 7'}}), 7)
        self.assertIsNone(life({'life': {'node': 'Проба', 'line': 'Life cannot be Recovered'}}))
        self.assertIsNone(life({'life'}))

    def test_life_converted_to_energy_shield_before_the_increases(self):
        """Их герой 2026-11-27 (62 уровень, окно героя): узел «5% максимума здоровья превращается в ЭЩ». Здоровье теряет
        5% своей плоской суммы (1103 → 55, дробь отбрасывается), ЭЩ получает 55 плоским — и на них действуют его
        проценты: здоровье 1048 × 1,05 = 1100, ЭЩ (244 + 55) × 3,58 = 1070 — ровно как в окне героя."""
        self.cat['stats']['stats']['life']['convert'] = {'es': ['life_to_es']}
        self.cat['stats']['hero']['life'] = {'start': 1083, 'perLevel': 0}      # плоское здоровье героя без вещей
        values = {'c': [['life_to_es', 5], ['es_pct', 228]], 'r': [['life_pct', 5], ['defences_pct', 30]], 'f': [['es', 244]]}
        t = heromodel.totals(self.cat, heromodel.context(self.cat, values, ['c', 'r', 'f'], [], level=62, given={'life': 20}), [])
        self.assertEqual((t['life']['flat'], t['life']['total'], t['es']['flat'], t['es']['total']), (1048, 1100, 299, 1070))
        self.assertEqual((t['life']['parts']['convert'], t['es']['parts']['convert']), ([(-55, 'es')], [(55, 'life')]))

    def test_the_total_is_rounded_like_the_hero_window(self):
        """Броня 825 × 1,3 = 1072,5 — окно героя пишет 1073: итог округляется, а не обрезается."""
        ctx = heromodel.context(self.cat, {'r': [['armour_pct', 30]]}, ['r'], [], level=10)
        belt = test_herostats.text('Пояса', 'Сыромятный пояс', '+825 к броне')
        self.assertEqual(heromodel.totals(self.cat, ctx, [(self.p(belt), 'Belt')])['armour']['total'], 1073)

    def test_which_stats_the_model_counts_otherwise(self):
        self.assertEqual([s for s in ('es', 'life', 'spirit', 'res_cold', 'minion_level') if heromodel.modelled(self.cat, s)],
                         ['es', 'life', 'spirit'])


class ItemNumberTest(unittest.TestCase):
    """Строки о числе надетого предмета: прибавка к стату от него (слой byItem), «больше» одного предмета (fromMore) и «надетое
    этого стата не даёт» (notFromGear)."""
    item, p = ModelTest.item, ModelTest.p

    def setUp(self):
        self.cat = cat_with_numbers()

    def totals(self, values, items, **kw):
        ctx = heromodel.context(self.cat, values, list(values), [], level=10, **kw)
        return heromodel.totals(self.cat, ctx, [(self.p(txt), cls) for txt, cls in items])

    def test_the_gain_follows_the_number_printed_on_the_item(self):
        """«Маска уловки»: +1 к уклонению за каждые 1 энергетического щита на надетом шлеме. Число шлема — как написано на нём
        (проценты и качество самого шлема внутри); увеличения щита у героя его не меняют (подсказка игры «Энергетический щит
        предмета»), увеличения уклонения на прибавку действуют. Сменился шлем — сменилась и прибавка."""
        mask, tree = {'mask': [['ev_per_helmet_es', 1]]}, {'n': [['ev_pct', 100], ['es_pct', 200]]}

        def two(values, es):
            t = self.totals(values, [(hat(es=es), 'Helmet')])
            return t['evasion']['total'], t['evasion']['byItem'], t['es']['total']
        self.assertEqual(two(tree, 81), (14, 0, 243))                       # 7 без снаряжения × 2; щит 81 × 3
        self.assertEqual(two(dict(tree, **mask), 81), (176, 81, 243))       # (7 + 81) × 2
        self.assertEqual(two(dict(tree, **mask), 171), (356, 171, 513))     # (7 + 171) × 2
        # итог говорит, откуда прибавка: сколько и какой строкой игры
        self.assertEqual(self.totals(mask, [(hat(es=81), 'Helmet')])['evasion']['parts']['byItem'], [(81, 'ev_per_helmet_es')])

    def test_only_the_number_of_the_named_item(self):
        """Щит нательного доспеха и «+30 к максимуму ЭЩ» на амулете — не щит шлема; снят шлем — нет и прибавки."""
        mask = {'mask': [['ev_per_helmet_es', 1]]}
        worn = [(vest(es=94), 'Body Armour'), (amulet('+30 к максимуму энергетического щита'), 'Amulet')]
        self.assertEqual(self.totals(mask, worn)['evasion']['byItem'], 0)
        self.assertEqual(self.totals(mask, worn + [(hat('+20 к максимуму здоровья', es=81), 'Helmet')])['evasion']['byItem'], 81)

    def test_every_line_gives_a_whole_number(self):
        """Прибавка — целым вниз по каждой строке. «Призрачный барьер»: +1 к максимуму ЭЩ за каждые 12 уклонения на нательном
        доспехе — 270 / 12 = 22,5 → 22 (у 13 героев poe.ninja с этим узлом — ровно так); «за каждые 8 брони» — 103 / 8 → 12;
        «в размере 50% от …» — доля суммы всех названных предметов. Дальше на прибавку действуют все проценты героя."""
        t = self.totals({'b': [['es_per_x_body_ev', 12]], 'n': [['es_pct', 100]]}, [(vest(ev=270, es=94), 'Body Armour')])
        self.assertEqual((t['es']['byItem'], t['es']['total']), (22, 232))                  # (94 + 22) × 2
        self.assertEqual(self.totals({'a': [['life_per_8_helmet_armour', 1]]}, [(hat(ar=103), 'Helmet')])['life']['byItem'], 12)
        # «+2 за каждые 8»: по два за каждую полную восьмёрку; «100% от щита нательного доспеха» — весь щит
        self.assertEqual(self.totals({'a': [['life_per_8_helmet_armour', 2]]}, [(hat(ar=103), 'Helmet')])['life']['byItem'], 24)
        self.assertEqual(self.totals({'a': [['life_from_body_es', 100]]}, [(vest(es=94), 'Body Armour')])['life']['byItem'], 94)
        # две строки: у «за каждые» — каждая своим целым (22 + 22, а не 45)
        t = self.totals({'b': [['es_per_x_body_ev', 12]], 'c': [['es_per_x_body_ev', 12]]}, [(vest(ev=270), 'Body Armour')])
        self.assertEqual((t['es']['byItem'], t['es']['parts']['byItem']), (44, [(22, 'es_per_x_body_ev'), (22, 'es_per_x_body_ev')]))

    def test_the_rule_reads_the_passport(self):
        """Правило строки по паспортам: число — только собственное свойство предмета (не его строка и не вставка сверх него), у
        требования силы — сумма названных предметов; нет предмета, числа или нуля в «за каждые» — прибавки нет."""
        rule = self.cat['stats']['stats']['es']['byItem']['es_from_str']
        items = [({'req': {'level': 60, 'str': 91}}, 'Helmet'), ({'req': {'str': 54}}, 'Body Armour'), ({'req': {'str': 500}}, 'Sceptre')]
        self.assertEqual((heromodel.by_item(rule, 50, items), heromodel.by_item(rule, 50, [])), (72, 0))        # (91 + 54) / 2
        p = {'parts': {'es': [{'v': 81, 'src': 'property'}, {'v': 30, 'src': 'affix'}, {'v': 10, 'src': 'rune'}]}}
        self.assertEqual([heromodel.item_number(p, of) for of in ('es', 'armour', 'req.str')], [81, 0, 0])
        self.assertEqual(heromodel.item_number(None, 'es'), 0)
        by_x = self.cat['stats']['stats']['es']['byItem']['es_per_x_body_ev']
        self.assertEqual(heromodel.by_item(by_x, 0, [({'parts': {'evasion': [{'v': 270, 'src': 'property'}]}}, 'Body Armour')]), 0)
        # ставка — сколько стата даёт единица числа, без округления: по ней сравнение берёт меру лучшего аффикса
        self.assertEqual([heromodel.rate({'per': per}, v) for per, v in ((1, 1), (8, 1), (8, 2), ('x', 8), ('x', 0), ('%', 50))],
                         [1, 0.125, 0.25, 0.125, 0, 0.5])

    def test_a_converted_number_takes_the_percents_of_the_new_stat(self):
        """«Преобразует всю броню в уклонение»: броня вещи становится уклонением такой, какой на ней написана, и растёт от процентов к
        уклонению — и общих, и «от нательного доспеха», «вдвое больше от шлема», — а от процентов к броне уже нет (справка игры, «Stat
        Conversion»). Прибавка «20% брони — ещё и уклонением» — так же, только броня остаётся."""
        st = self.cat['stats']['stats']
        st['armour']['convertAll'], st['evasion']['gain'], st['evasion']['from'] = {'evasion': ['ar_to_ev']}, {'armour': ['ar_as_ev']}, {'Body Armour': ['body_ev_pct']}
        worn = [(vest(ar=600, ev=500), 'Body Armour'), (hat(ar=100), 'Helmet')]
        tree = {'n': [['ev_pct', 50], ['body_ev_pct', 100], ['armour_pct', 80], ['body_more', 50]]}
        for more, armour, flat, total, turns in (
                ({}, 1800, 507, 1261, None),                                                       # броня (600 × 1,5 + 100) × 1,8; уклонение 507 × 1,5 + 500
                ({'t': [['ar_to_ev', 1]]}, 0, 1207, 2911, {'Body Armour': 600, 'Helmet': 100}),       # 1207 × 1,5 + (500 + 600)
                ({'t': [['ar_to_ev', 1]], 'd': [['ev_doubled', 1]]}, 0, 1307, 3061, {'Body Armour': 600, 'Helmet': 100}),
                ({'g': [['ar_as_ev', 20]]}, 1800, 647, 1591, {'Body Armour': 120, 'Helmet': 20})):  # 647 × 1,5 + (500 + 120)
            with self.subTest(more=list(more)):
                t = self.totals(dict(tree, **more), worn)
                self.assertEqual((t['armour']['total'], t['evasion']['flat'], t['evasion']['total'], t['evasion'].get('turns')), (armour, flat, total, turns))
                ctx = heromodel.context(self.cat, dict(tree, **more), ['n', *more], [], level=10)
                one = heromodel.totals(self.cat, ctx, [(self.p(txt), cls) for txt, cls in worn], False, only={'evasion'})['evasion']
                self.assertEqual((one['total'], one['whole'], one.get('turns')), (total, t['evasion']['whole'], turns))

    def test_a_line_on_the_item_itself(self):
        """Строка такого рода бывает и на самом предмете (руна «+1 к максимуму здоровья за каждые 8 брони на надетом шлеме»): она не
        число шлема и не неузнанная строка, а прибавка героя; без вставок (так меряет окно сравнения) её нет."""
        p = self.p(hat('+1 к максимуму здоровья за каждые 8 брони на надетом шлеме (rune)', ar=400))
        self.assertEqual((p['stats'], [(x['stat'], x['layer'], x['cls'], x['v'], x['src']) for x in p['layered']], p['otherLines']),
                         ({'armour': 400}, [('life', 'byItem', 'life_per_8_helmet_armour', 1, 'rune')], []))
        ctx = heromodel.context(self.cat, {}, [], [], level=10)
        self.assertEqual([heromodel.totals(self.cat, ctx, [(x, 'Helmet')])['life']['byItem'] for x in (p, itemstats.bare(p))], [50, 0])

    def test_more_of_one_item(self):
        """«В два раза больше уклонения от надетого шлема и сапог», «вдвое меньше — от нательного доспеха» (строки без числа — флаг 1)
        и «на 50% больше брони от надетого нательного доспеха» множат только число своего предмета; база героя и прибавки от чисел —
        без них. «Увеличение» того же предмета складывается с общими."""
        boots = test_herostats.boots(props=['Уклонение: 40'])
        t = self.totals({'d': [['ev_doubled', 1], ['ev_halved', 1]], 'n': [['ev_pct', 50]], 'mask': [['ev_per_helmet_es', 1]]},
                        [(hat(ev=100, es=10), 'Helmet'), (boots, 'Boots'), (vest(ev=300), 'Body Armour')])
        ev = t['evasion']
        self.assertEqual((ev['total'], ev['fromMore']), (671, {'Helmet': 2.0, 'Boots': 2.0, 'Body Armour': 0.5}))   # (200 + 80 + 150 + 7 + 10) × 1,5
        self.assertEqual([heromodel.own_mult(ev, c) for c in ('Helmet', 'Body Armour', 'Ring')], [3.0, 0.75, 1.5])
        # «Каменная кожа»: 300 × 1,5 × (1 + 30% + 80%) = 945; монета с той же строкой игры складывается с узлом: 50% + 20%
        ar = self.totals({'k': [['body_more', 50]], 'b': [['body_pct', 80]], 'n': [['armour_pct', 30]]}, [(vest(ar=300), 'Body Armour')])['armour']
        self.assertEqual((ar['total'], heromodel.own_mult(ar, 'Body Armour'), heromodel.own_mult(ar, 'Boots')), (945, 3.15, 1.3))
        ar = self.totals({'k': [['body_more', 50]], 'c': [['body_more', 20]]}, [(vest(ar=300), 'Body Armour')])['armour']
        self.assertEqual((ar['total'], ar['fromMore']), (510, {'Body Armour': 1.7}))

    def test_a_stat_the_gear_does_not_give(self):
        """Узел монаха: дух — от щита нательного доспеха, а строки «к духу» на предметах не действуют. Награда заданий (+30) — не
        снаряжение, она остаётся; без такого узла амулет считается."""
        items = [(amulet('+33 к духу'), 'Amulet'), (vest(es=94), 'Body Armour')]
        node = {'m': [['spirit_per_x_body_es', 8]]}
        rules = herostats.no_gear_rules(self.cat)
        self.assertEqual(rules, {'spirit': {'Cannot gain Spirit from Equipment'}})
        said = {'m': ['+1 to Spirit for every 8 Item Energy Shield on Equipped Body Armour', 'Cannot gain Spirit from Equipment']}
        found = herostats.version_voids(rules, {'nodes': [{'id': 'm'}]}, said)
        self.assertEqual(list(found), ['spirit'])
        self.assertEqual(self.totals(node, items, given={'spirit': 30}, not_from_gear=found)['spirit']['total'], 41)     # 30 + 94 / 8
        self.assertEqual(self.totals(node, items, given={'spirit': 30})['spirit']['total'], 74)

    def test_a_part_of_the_stats_is_the_same_count(self):
        """Счёт только нужных статов (only) с указателем по паспортам (index) — «Крафт» так меряет сотни предметов — даёт те же числа,
        что полный, и у статов от чисел предметов: сами числа берутся с надетого, даже когда их стата в only нет."""
        values = {'mask': [['ev_per_helmet_es', 1]], 'b': [['es_per_x_body_ev', 12]], 'l': [['life_from_body_es', 50]],
                  'd': [['ev_doubled', 1]], 'k': [['body_more', 50]], 'n': [['ev_pct', 40], ['es_pct', 60], ['life_pct', 10]]}
        ctx = heromodel.context(self.cat, values, list(values), [], level=10, not_from_gear={'spirit'})
        items = [(self.p(hat('+1 к максимуму здоровья за каждые 8 брони на надетом шлеме (rune)', es=81, ev=253, ar=90)), 'Helmet'),
                 (self.p(vest(es=94, ev=270, ar=300)), 'Body Armour'), (self.p(amulet('+33 к духу', '+20 к максимуму здоровья')), 'Amulet'),
                 # монета «на 50% больше брони от надетого нательного доспеха»: слой несёт сам предмет
                 ({'stats': {}, 'parts': {}, 'layered': [{'stat': 'armour', 'layer': 'fromMore', 'v': 50, 'src': 'affix', 'cls': 'Body Armour',
                                                          'gid': 'body_more'}]}, 'Coin')]
        full = heromodel.totals(self.cat, ctx, items)
        self.assertEqual(full['armour']['fromMore'], {'Body Armour': 2.0})      # узел 50 и монета 50 — одно свойство: складываются
        self.assertTrue(all(full[s]['byItem'] for s in ('evasion', 'es', 'life')))

        def index(p):
            by = {}
            for x in p['layered']:
                by.setdefault(x['stat'], []).append(x)
            return by, p['parts'], heromodel.tied(self.cat, p)
        for only in [{sid} for sid in full] + [{'evasion', 'life'}, set(full)]:
            for kw in ({}, {'index': index}):
                with self.subTest(only=sorted(only), index=bool(kw)):
                    got = heromodel.totals(self.cat, ctx, items, only=only, **kw)
                    self.assertEqual(got, {sid: full[sid] for sid in only})

    def test_which_stats_an_item_number_feeds(self):
        """feeds: какие статы у этого героя зависят от числа какого предмета — по узлам, наградам и строкам самих предметов."""
        ctx = heromodel.context(self.cat, {'mask': [['ev_per_helmet_es', 1]], 'n': [['es_pct', 60]]}, ['mask', 'n'], [], level=10)
        self.assertEqual({sid: [(of, on, v) for of, on, _r, v in rows] for sid, rows in heromodel.feeds(self.cat, ctx).items()},
                         {'evasion': [('es', ['Helmet'], 1)]})
        ring = (self.p(hat('+1 к максимуму здоровья за каждые 8 брони на надетом шлеме (rune)', ar=90)), 'Helmet')
        self.assertEqual(sorted(heromodel.feeds(self.cat, ctx, [ring])), ['evasion', 'life'])
        self.assertEqual((heromodel.feeds(self.cat, None), heromodel.feeds(self.cat, {}, [(None, None)])), ({}, {}))
        # два шлема с разным щитом: у героя с узлом меняется и уклонение, хотя на самих шлемах его нет
        a, b = self.p(hat(es=81)), self.p(hat(es=171))
        fed = heromodel.feeds(self.cat, ctx)
        self.assertEqual((herostats.stat_changes(a, b), herostats.stat_changes(a, b, fed, 'Helmet'), herostats.stat_changes(a, b, fed, 'Boots')),
                         ({'es'}, {'es', 'evasion'}, {'es'}))


class CompareTest(test_herostats.Base):
    """Сравнение вещей итогом героя: процент на вещи — от плоской суммы героя, плоское — с его «увеличениями»."""

    def setUp(self):
        super().setUp()
        self.cat = cat_with_layers()
        self.plan = dict(test_herostats.PLAN, stats=test_herostats.PLAN['stats'] + [{'id': 'es'}])

    def test_flat_beats_a_percent_when_the_tree_already_multiplies(self):
        # шапка 100 ЭЩ, амулет +30; дерево +200%: каждая единица плоского ЭЩ — это 3 у героя
        self.wear('helmet', test_herostats.text('Шлемы', 'Шапка мудреца', props=['Энергетический щит: 100']))
        self.wear('amulet', amulet('+30 к максимуму энергетического щита'))
        hero = heromodel.context(self.cat, {'t': [['es_pct', 200]]}, ['t'], [], level=10)
        new = amulet('20% увеличение максимума энергетического щита')
        st = herostats.compare(self.cat, self.plan, 'amulet', 'amulet/', self.item(new), self.worn, {}, 70, hero=hero)
        es = next(ln for ln in st['lines'] if ln['id'] == 'es')
        # было 130 × 3 = 390, станет 100 × 3,2 = 320; мера — лучший плоский аффикс амулета (40) × 3 = 120
        self.assertEqual((es['now'], es['new'], es.get('pct'), es['pctNew'], es['hero'], es['heroNew'], es['d'], st['verdict']),
                         (30, 0, 0, 20, 390, 320, -0.58, 'worse'))
        # без модели героя — прежний счёт: процента не видно, разница — число вещи
        st = herostats.compare(self.cat, self.plan, 'amulet', 'amulet/', self.item(new), self.worn, {}, 70)
        es = next(ln for ln in st['lines'] if ln['id'] == 'es')
        self.assertEqual((es['d'], 'hero' in es), (-0.75, False))

    def test_a_percent_counts_when_the_flat_pool_is_big(self):
        # дерево без процентов, плоского ЭЩ много: «+30%» к 300 — это 90, лучше «+30» плоских
        self.wear('helmet', test_herostats.text('Шлемы', 'Шапка мудреца', props=['Энергетический щит: 270']))
        self.wear('amulet', amulet('+30 к максимуму энергетического щита'))
        hero = heromodel.context(self.cat, {}, [], [], level=10)
        st = herostats.compare(self.cat, self.plan, 'amulet', 'amulet/',
                               self.item(amulet('30% увеличение максимума энергетического щита')), self.worn, {}, 70, hero=hero)
        es = next(ln for ln in st['lines'] if ln['id'] == 'es')
        self.assertEqual((es['hero'], es['heroNew'], st['verdict']), (300, 351, 'better'))

    def test_resistances_stay_per_element_with_the_tree_and_rewards(self):
        """Сопротивление каждой стихии — своим порогом, как раньше; число героя — с деревом и наградами из лога."""
        self.wear('boots', test_herostats.boots('+35% к сопротивлению холоду'))
        events = [{'type': 'reward', 'text': '+10% к сопротивлению холоду', 'keys': ['cold']}]
        hero = heromodel.context(self.cat, {'t': [['cold', 20]]}, ['t'], events, level=10)
        st = self.cmp('boots', test_herostats.boots('+10% к сопротивлению холоду'))
        cold = st['lines'][0]
        self.assertEqual((cold['hero'], cold['heroNew']), (35, 10))      # прежний счёт: только вещи
        st = herostats.compare(self.cat, self.plan, 'boots', 'boots/', self.item(test_herostats.boots('+10% к сопротивлению холоду')),
                               self.worn, {}, 70, hero=hero)
        cold = st['lines'][0]
        self.assertEqual((cold['hero'], cold['heroNew'], cold['cap'], cold['cls']), (65, 40, 75, 'need'))

    def test_slot_card_says_the_hero_and_without_the_item(self):
        self.wear('helmet', test_herostats.text('Шлемы', 'Шапка мудреца', props=['Энергетический щит: 100']))
        self.wear('amulet', amulet('+30 к максимуму энергетического щита', '10% увеличение максимума энергетического щита'))
        hero = heromodel.context(self.cat, {'t': [['es_pct', 100]]}, ['t'], [], level=10)
        it = herostats.slot_item(self.cat, self.plan, 'amulet', 'amulet/', self.worn, {}, 70, hero=hero)
        es = next(ln for ln in it['lines'] if ln['id'] == 'es')
        # 130 × 2,1 = 273; без амулета — 100 × 2 = 200
        self.assertEqual((es['value'], es['pct'], es['hero'], es['without']), (30, 10, 273, 200))


class CompareByNumberTest(test_herostats.Base):
    """Сравнение шлемов у героя с узлом «+1 к уклонению за каждые 1 энергетического щита на надетом шлеме» («Маска уловки»):
    прибавка — от щита той вещи, что надета в каждом из двух случаев."""

    def setUp(self):
        super().setUp()
        self.cat = cat_with_numbers()
        # лучший аффикс щита на самом шлеме (и на доспехе): +80
        self.cat['mods']['LocalEs|prefix|local_es'] = test_itemstats.fam('LocalEs', 'prefix', ['local_es'],
                                                                         [(1, [[60, 80]], ['int_armour', 'body_armour'])])
        self.cat['stats']['stats']['life']['convert'] = {'evasion': ['life_to_ev']}
        self.plan = dict(test_herostats.PLAN, stats=test_herostats.PLAN['stats'] + [{'id': 'es'}, {'id': 'evasion'}])
        self.wear('body', vest(ev=270, es=94))

    def hero(self, *nodes):
        values = {'mask': [['ev_per_helmet_es', 1]], 'n': [['ev_pct', 100], ['es_pct', 100]], 'turn': [['life_to_ev', 10]],
                  'wine': [['life_from_body_es', 50]]}
        return heromodel.context(self.cat, values, ('n',) + nodes, [], level=10)

    def cmp_hat(self, new, *nodes, **kw):
        return herostats.compare(self.cat, self.plan, 'helmet', 'helmet/', self.item(new), self.worn, {}, 70, hero=self.hero(*nodes), **kw)

    def row(self, st, sid):
        return next((ln for ln in st['lines'] if ln['id'] == sid), None)

    def test_the_gain_moves_with_the_helmet(self):
        """Шлем 253 уклонения / 81 щита меняем на 0 / 171. Без узла уклонение героя падает на всё уклонение шлема, с узлом —
        меньше: 90 лишнего щита возвращают 90 уклонения до процентов героя."""
        self.wear('helmet', hat(ev=253, es=81))
        new = hat(es=171)
        ev = self.row(self.cmp_hat(new), 'evasion')
        self.assertEqual((ev['now'], ev['new'], ev['hero'], ev['heroNew'], 'byHero' in ev), (253, 0, 1060, 554, False))  # (7 + 270 + 253) × 2
        ev = self.row(self.cmp_hat(new, 'mask'), 'evasion')
        self.assertEqual((ev['now'], ev['new'], ev['hero'], ev['heroNew'], ev['byHero']), (253, 0, 1222, 896, True))    # + 81 × 2 и + 171 × 2
        # сам щит у обоих героев один: 94 + 81 и 94 + 171, × 2
        self.assertEqual([(ln['hero'], ln['heroNew']) for ln in (self.row(self.cmp_hat(new, *n), 'es') for n in ((), ('mask',)))],
                         [(350, 530)] * 2)

    def test_a_row_for_a_stat_that_is_on_neither_helmet(self):
        """Два шлема только на щит: уклонения нет ни на одном, а у героя с узлом оно разное — строка есть, её вес — от лучшего
        аффикса щита шлема (+80) ставкой узла и процентами героя; без узла строки нет."""
        self.wear('helmet', hat(es=81))
        new = hat(es=171)
        self.assertIsNone(self.row(self.cmp_hat(new), 'evasion'))
        st = self.cmp_hat(new, 'mask')
        ev = self.row(st, 'evasion')
        self.assertEqual((ev['now'], ev['new'], ev['hero'], ev['heroNew'], ev['byHero'], ev['delta'], ev['d']),
                         (0, 0, 716, 896, True, 1, 1.12))                   # 180 / (80 × 2)
        self.assertEqual(st['verdict'], 'better')
        # тот же щит — нет и строки уклонения
        self.assertIsNone(self.row(self.cmp_hat(hat('+20 к максимуму здоровья', es=81), 'mask'), 'evasion'))

    def test_another_slot_has_no_such_row(self):
        """Меняют сапоги, шлем тот же: прибавка от него не меняется и своей строки не даёт."""
        self.wear('helmet', hat(es=81))
        self.wear('boots', test_herostats.boots('+20 к максимуму здоровья'))
        st = herostats.compare(self.cat, self.plan, 'boots', 'boots/', self.item(test_herostats.boots('+35 к максимуму здоровья')),
                               self.worn, {}, 70, hero=self.hero('mask'))
        self.assertEqual([ln['id'] for ln in st['lines']], ['life'])

    def test_no_runes_is_said_for_what_they_feed(self):
        """Руна «+20 к максимуму ЭЩ» в шлеме — внутри его щита, а с узлом — и в уклонении героя: числа сравнения — без вставок, у
        обеих строк об этом сказано (noRunes); у стата, которого вставка не касается, — нет. Так же руна со строкой «от числа»."""
        self.wear('helmet', hat('+20 к максимуму энергетического щита (rune)', es=101))
        st = self.cmp_hat(hat(es=171, ar=80), 'mask')
        self.assertEqual({k: (self.row(st, k)['hero'], self.row(st, k)['noRunes']) for k in ('es', 'evasion')},
                         {'es': (350, True), 'evasion': (716, True)})
        self.assertFalse(self.row(self.cmp_hat(hat(es=171, ev=50)), 'evasion')['noRunes'])
        rune = '+1 к максимуму здоровья за каждые 8 брони на надетом шлеме (rune)'
        life = self.row(self.cmp_hat(hat('+30 к максимуму здоровья', rune, es=81, ar=80), 'mask'), 'life')
        self.assertEqual((life['heroNew'] - life['hero'], life['noRunes'], 'byHero' in life), (30, True, False))

    def test_the_answer_with_the_runes_in(self):
        """Ответ — без вставок, но с ними он другой: на надетом шлеме руна «+1 к здоровью за каждые 8 брони на надетом шлеме», на новом
        её нет. Сказано то же, что о простой руне «+50 к здоровью»: «как есть — хуже» и что она даёт. Руна процентом — тоже."""
        def runes(line):
            self.wear('helmet', hat(line, ar=400))
            st = self.cmp_hat(hat(ar=400))
            self.assertEqual(st['verdict'], 'same')
            return st['runes']
        by_number = runes('+1 к максимуму здоровья за каждые 8 брони на надетом шлеме (rune)')
        self.assertEqual((by_number['verdict'], [(r['id'], r['value']) for r in by_number['now']], by_number['new']), ('worse', [('life', 50)], []))
        self.assertEqual(runes('+50 к максимуму здоровья (rune)'), by_number)
        percent = runes('30% увеличение максимума здоровья (rune)')
        self.assertEqual((percent['verdict'], percent['now'], percent['new']), ('worse', [], []))
        self.wear('helmet', hat(ar=400))
        self.assertIsNone(self.cmp_hat(hat(ar=400))['runes'])

    def test_a_row_for_a_stat_made_from_another_one(self):
        """Узел «10% максимума здоровья превращается в уклонение»: уклонения на шлемах нет, а здоровья на новом на 100 больше —
        уклонение героя больше на 10 × 2, строка о нём есть, с вставкой на здоровье — тоже без неё (noRunes). Без узла строки нет;
        нет и с разницей здоровья, что доли не меняет."""
        self.wear('helmet', hat('+50 к максимуму здоровья', es=81))
        new = hat('+150 к максимуму здоровья', es=81)
        ev = self.row(self.cmp_hat(new, 'turn'), 'evasion')
        self.assertEqual((ev['now'], ev['new'], ev['heroNew'] - ev['hero'], ev['delta'], ev['byHero'], ev['noRunes']), (0, 0, 20, 1, True, False))
        self.assertIsNone(self.row(self.cmp_hat(new), 'evasion'))
        self.assertIsNone(self.row(self.cmp_hat(hat('+51 к максимуму здоровья', es=81), 'turn'), 'evasion'))
        for rune in ('+40 к максимуму здоровья (rune)', '+1 к максимуму здоровья за каждые 8 брони на надетом шлеме (rune)'):
            self.assertTrue(self.row(self.cmp_hat(hat('+150 к максимуму здоровья', rune, es=81), 'turn'), 'evasion')['noRunes'], rune)

    def test_craft_answers_from_a_parent_with_a_stat_made_from_another_one(self):
        """То же от предмета-«родителя» (prior): здоровье другое — считается и уклонение, что узел из него делает."""
        self.wear('helmet', hat('+50 к максимуму здоровья', es=81))
        parent, it = (self.item(hat('+%d к максимуму здоровья' % n, es=81)) for n in (80, 150))

        def ask(x, **kw):
            return dict(herostats.compare(self.cat, self.plan, 'helmet', 'helmet/', x, self.worn, {}, 70, hero=self.hero('turn'),
                                          prep={'lean': True}, **kw))
        whole, short = ask(it), ask(it, prior=(ask(parent), parent))
        self.assertEqual(dict(short, _raw=None), dict(whole, _raw=None))
        self.assertEqual(self.row(whole, 'evasion')['heroNew'] - self.row(whole, 'evasion')['hero'], 20)

    def test_the_worn_card_says_what_the_shield_gives(self):
        """Карточка надетого шлема со щитом, план ищет одно уклонение: у героя с узлом строка о нём есть — герой с шлемом и без
        него, — а свойство щита работает на билд. Без узла — ни того ни другого; так же — здоровье, что узел делает уклонением.
        На доспехе щит уклонения не даёт: узел читает шлем."""
        self.plan = dict(self.plan, stats=[{'id': 'evasion'}])
        self.wear('helmet', hat('{ Префикс "Проба" (Уровень: 1) — Энергетический щит }',
                                '+60(60-80) к максимуму энергетического щита', es=160))

        def card(*nodes, slot='helmet'):
            it = herostats.slot_item(self.cat, self.plan, slot, slot + '/', self.worn, {}, 70, hero=self.hero(*nodes))
            return ([{k: ln.get(k) for k in ('id', 'value', 'hero', 'without', 'byHero', 'missing', 'top')} for ln in it['lines']],
                    [(c['q'], c['stat']) for c in it['bar'] or () if not c['free']])
        self.assertEqual(card('mask'), ([{'id': 'evasion', 'value': 0, 'hero': 874, 'without': 554, 'byHero': True, 'missing': False, 'top': None}],
                                        [(0.75, 'evasion')]))
        self.assertEqual(card(), ([], [(0, None)]))
        self.assertEqual(card('turn'), ([], [(0, None)]))               # здоровья на шлеме нет
        self.wear('helmet', hat('{ Префикс "Проба" (Уровень: 1) — Здоровье }', '+50(46-99) к максимуму здоровья'))
        rows, bar = card('turn')
        self.assertEqual(([(ln['id'], ln['hero'], ln['without']) for ln in rows], [s for _q, s in bar]), ([('evasion', 590, 580)], ['evasion']))
        # здоровье от руны, что читает броню шлема, — тоже уклонение героя
        self.wear('helmet', hat('+1 к максимуму здоровья за каждые 8 брони на надетом шлеме (rune)', ar=400))
        self.assertEqual([(ln['id'], ln['hero'], ln['without'], ln['byHero']) for ln in card('turn')[0]], [('evasion', 590, 580, True)])
        self.assertEqual(card()[0], [])
        self.wear('body', vest('{ Префикс "Проба" (Уровень: 1) — Энергетический щит }',
                               '+60(60-80) к максимуму энергетического щита', es=160))
        self.assertEqual(card('mask', slot='body'), ([], [(0, None)]))
        self.plan = dict(self.plan, stats=[{'id': 'es'}])
        self.assertEqual(card('mask', slot='body')[1], [(0.75, 'es')])
        # здоровье от щита доспеха: своё здоровье на доспехе бывает, но строка не о нём — лучшего аффикса у неё нет
        self.plan = dict(self.plan, stats=[{'id': 'life'}])
        self.assertEqual([(ln['value'], ln['hero'], ln['without'], ln['top'], ln['byHero']) for ln in card('wine', slot='body')[0]],
                         [(0, 266, 186, None, True)])                   # 136 героя, 50 от руны шлема, 160 / 2 от щита

    def test_craft_answers_from_a_parent_are_the_same(self):
        """«Крафт» считает строки только тех статов, где новый предмет и предмет-«родитель» разные (prior): щит шлема другой —
        считается и уклонение, хотя его строк на шлемах нет. Ответ — тот же, что целиком."""
        self.wear('helmet', hat(ev=20, es=81))
        hero = self.hero('mask')

        def one(txt, prior=None):
            it = self.item(txt)
            return herostats.compare(self.cat, self.plan, 'helmet', 'helmet/', it, self.worn, {}, 70, hero=hero,
                                     prep={'lean': True}, prior=prior), it
        parent = one(hat(es=120))
        for txt in (hat(es=171), hat(ev=40, es=120), hat('+20 к максимуму здоровья', es=120), hat(ev=40, es=60)):
            with self.subTest(txt):
                whole, short = (dict(x[0], _raw=None) for x in (one(txt), one(txt, parent)))
                self.assertEqual(short, whole)
                self.assertTrue(self.row(whole, 'evasion'))


ROOT = Path(HERE).parent


@functools.lru_cache(maxsize=1)
def game_descriptions():
    """Описания свойств игры из источников каталога (английские шаблоны строк); нет источников — []."""
    src = ROOT / 'catalog' / 'sources'
    try:
        return treegeo.read_descriptions(src / (src / 'current.txt').read_text(encoding='utf-8').strip())
    except OSError:
        return []


def static(name):
    """Файл страницы (planner/static) или None."""
    path = Path(HERE) / 'static' / name
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None


# Строки игры о надетом предмете, которые модель героя не считает, — и почему. Всё остальное такого рода, что есть в дереве, на
# предметах и во вставках, — в слоях таблицы статов (catalog/extra/stats.json: from, fromMore, byItem), в её разделе bonuses (доля
# бонусов надетого предмета: hands.shares) или в счёте урона (herodamage.MODS)
NOT_COUNTED = {
    'accuracy_rating_+_per_evasion_rating_on_helmet': 'меткости среди статов нет',
    'add_%_base_armour_on_equipment_to_stun_threshold': 'порога оглушения среди статов нет',
    'base_body_armour_permyriad_to_gain_as_physical_thorns_damage': 'урона шипами среди статов нет',
    'armour_from_equipped_boots_+%_final_while_totem_active': 'только пока стоит тотем: окно героя без тотема этого не пишет',
    'focus_mod_effect_+%': 'доля бонусов фокуса при посохе — правило рук (hands.json)',
    'keystone_arcane_archery': 'доля бонусов жезла при луке — правило рук (hands.json)',
    'keystone_hollow_palm_technique': 'урон безоружных ударов — от уровня умения: счёт урона его не знает',
}


class TreeValuesTest(unittest.TestCase):
    """Числа узлов дерева: английская строка GGG узнаётся по описаниям свойств игры."""

    DESCS = [{'ids': ['local_physical_damage_reduction_rating_+%'], 'lang': {'en': [(['#'], '{0}% increased Armour', [])]}},
             {'ids': ['physical_damage_reduction_rating_+%'], 'lang': {'en': [
                 (['1|#'], '{0}% increased Armour', []), (['#|-1'], '{0}% reduced Armour', [('negate', 1)])]}},
             {'ids': ['base_maximum_life', 'base_maximum_mana'], 'lang': {'en': [(['#', '#'], '+{0} to maximum Life\n+{1} to maximum Mana', [])]}},
             {'ids': ['keystone_ci'], 'lang': {'en': [(['1'], 'Maximum Life is 1', [])]}}]

    def test_a_node_line_gives_game_stats(self):
        read = treegeo.stat_reader(self.DESCS)
        # у дерева свойство всегда героя: глобальное описание раньше описания вещи
        self.assertEqual(read('15% increased Armour'), [('physical_damage_reduction_rating_+%', 15)])
        self.assertEqual(read('10% reduced Armour'), [('physical_damage_reduction_rating_+%', -10)])
        self.assertEqual(read('+20 to maximum Life\n+10 to maximum Mana'), [('base_maximum_life', 20), ('base_maximum_mana', 10)])
        self.assertEqual(read('Maximum Life is 1'), [('keystone_ci', 1)])
        self.assertIsNone(read('Grants Skill: Fire Spell on Hit'))
        vals, odd = treegeo.node_values({'a': ['15% increased Armour', 'Grants Skill: X']}, read)
        self.assertEqual((vals, odd), ({'a': [['physical_damage_reduction_rating_+%', 15]]}, {'a': ['Grants Skill: X']}))

    def test_numbers_are_the_numbers_of_the_line(self):
        """Число узла — число его строки, в тех же единицах, что с надетой вещи: «0.5% в секунду» — 0.5 (у игры 30 в минуту),
        «1.5% урона чар похищается» — 1.5 (150 сотых процента), «на 2 секунды» — 2 (2000 миллисекунд); условие варианта — на
        число игры, слово вместо числа («1 second») — тоже число строки."""
        read = treegeo.stat_reader([
            {'ids': ['life_regeneration_rate_per_minute_%'], 'lang': {'en': [
                (['1|#'], 'Regenerate {0}% of maximum Life per second', [('per_minute_to_per_second_2dp_if_required', 1)])]}},
            {'ids': ['base_life_leech_from_all_spell_damage_permyriad'], 'lang': {'en': [
                (['1|#'], '{0}% of Spell Damage Leeched as Life', [('divide_by_one_hundred', 1)])]}},
            {'ids': ['rage_loss_delay_ms_+'], 'lang': {'en': [
                (['1000'], 'Inherent Rage loss starts {0} second later', [('milliseconds_to_seconds_2dp_if_required', 1)]),
                (['1|#'], 'Inherent Rage loss starts {0} seconds later', [('milliseconds_to_seconds_2dp_if_required', 1)])]}},
            {'ids': ['mana_%_lost_per_minute'], 'lang': {'en': [
                (['#|-1'], 'Lose {0}% of maximum Mana per second', [('per_minute_to_per_second', 1), ('negate', 1)])]}}])
        self.assertEqual(read('Regenerate 0.5% of maximum Life per second'), [('life_regeneration_rate_per_minute_%', 0.5)])
        self.assertEqual(read('1.5% of Spell Damage Leeched as Life'), [('base_life_leech_from_all_spell_damage_permyriad', 1.5)])
        self.assertEqual(read('Inherent Rage loss starts 1 second later'), [('rage_loss_delay_ms_+', 1)])
        self.assertEqual(read('Inherent Rage loss starts 2 seconds later'), [('rage_loss_delay_ms_+', 2)])
        self.assertEqual(read('Lose 5% of maximum Mana per second'), [('mana_%_lost_per_minute', -5)])

    def test_a_number_in_the_text_tells_two_lines_apart(self):
        """«+1 к максимуму ЭЩ за каждые 6 уклонения …» и «… за каждые {0} …» — разные свойства игры, строки которых отличаются
        только числом в самом тексте. Узел «Призрачный барьер» пишет 12: это второе свойство с числом 12, а не первое."""
        text = 'to Maximum Energy Shield per %s Item Evasion on Equipped Body Armour'
        read = treegeo.stat_reader([
            {'ids': ['es_per_6_evasion'], 'lang': {'en': [(['#'], '{0:+d} ' + text % '6', [])]}},
            {'ids': ['es_per_x_evasion'], 'lang': {'en': [(['#'], '+1 ' + text % '{0}', [])]}}])
        self.assertEqual([read('+1 ' + text % '12'), read('+2 ' + text % '6'), read('+2 ' + text % '12')],
                         [[('es_per_x_evasion', 12)], [('es_per_6_evasion', 2)], None])

    def test_a_line_without_a_number_is_a_flag(self):
        """«Evasion Rating from Equipped Helmet, Gloves and Boots is doubled»: числа нет, игра пишет строку «от 1» — признак, 1. Так же
        ключевой узел «Convert 100% of maximum Energy Shield to maximum Mana»: 100 — слова самой строки, а написание у неё одно. У
        описания двух свойств строка без чисел не говорит, какое из них какое, а у двух написаний без условия — какое число: числа нет."""
        read = treegeo.stat_reader([
            {'ids': ['double_evasion'], 'lang': {'en': [(['1|#'], 'Evasion Rating from Equipped Boots is doubled', [])]}},
            {'ids': ['battery'], 'lang': {'en': [(['#'], 'Convert 100% of maximum Energy Shield to maximum Mana', [])]}},
            {'ids': ['half'], 'lang': {'en': [(['0'], 'None of Armour applies', []), (['#'], '50% of Armour applies', [])]}},
            {'ids': ['one', 'two'], 'lang': {'en': [(['1|#', '#'], 'Two things at once', [])]}},
            {'ids': ['some_chance_%'], 'lang': {'en': [(['1|99'], '{0}% chance to Avoid', []), (['100|#'], 'Always Avoid', [])]}}])
        self.assertEqual([read(x) for x in ('Evasion Rating from Equipped Boots is doubled', 'Two things at once', '5% chance to Avoid',
                                            'Always Avoid', 'Convert 100% of maximum Energy Shield to maximum Mana', '50% of Armour applies')],
                         [[('double_evasion', 1)], [], [('some_chance_%', 5)], [('some_chance_%', 100)], [('battery', 1)], []])

    def test_lines_about_an_item_say_one_number_in_every_language(self):
        """Подсказка узла «за каждые 12 уклонения на надетом нательном доспехе» — с числами узла на любом языке (в девяти языках
        стояло 6: перевод брал соседнее свойство). Единицу язык может и не писать («за каждую единицу щита»)."""
        cat = gamedata.load(ROOT / 'catalog' / 'data')
        values, en = static('treevalues.json'), static('treestats.json')
        if not cat or not values or not en:
            self.skipTest('нет каталога или файлов дерева')
        ids = {gid for st in cat['stats']['stats'].values() for gid in st.get('byItem') or ()}
        nodes = [n for n, rows in values.items() if any(gid in ids for gid, _v in rows)]
        self.assertTrue(nodes)

        def nums(lines):
            return sorted(n for n in re.findall(r'\d+', ' '.join(lines)) if n != '1')
        for lang in ('ru', 'de', 'es', 'fr', 'ja', 'ko', 'pt', 'th', 'tr'):
            got = static('treestats.%s.json' % lang)
            with self.subTest(lang=lang):
                self.assertTrue(got and set(nodes) & set(got), 'нет подсказок дерева на этом языке')
                self.assertEqual({n: nums(got[n]) for n in nodes if n in got}, {n: nums(en[n]) for n in nodes if n in got})

    def test_every_line_about_a_worn_item_is_counted_or_named(self):
        """Каждая строка игры о надетом предмете («… за каждые N брони на надетом шлеме», «… от надетого щита»), что есть в дереве, на
        предметах или во вставках, — в слоях таблицы статов, в счёте урона или в списке NOT_COUNTED с причиной. Новая версия игры с
        новой такой строкой не проходит, пока о ней не решено."""
        cat = gamedata.load(ROOT / 'catalog' / 'data')
        values, descs = static('treevalues.json'), game_descriptions()
        if not cat or not values or not descs:
            self.skipTest('нет каталога, файла чисел дерева или описаний свойств игры')
        about = re.compile(r'\b(?:on|from|of|with)\s+(?:your\s+)?(?:left\s+|right\s+)?[Ee]quipped\s+(?!Life|Mana)'
                           r'|Item (?:Armour|Evasion|Energy Shield)')
        lines = {i: t for d in descs for _c, t, _h in d['lang'].get('en') or () if about.search(t) for i in d['ids']}
        there = {gid for rows in values.values() for gid, _v in rows}
        for part in ('mods', 'augments', 'implicits', 'uniques', 'emotions'):
            there.update(re.findall(r'[^\s"\\]+', json.dumps(cat.get(part) or {}, ensure_ascii=False)))
        known = set(hands.bonus_rules(cat)).union(herodamage.MODS, *(itemstats.game_ids(st) for st in cat['stats']['stats'].values()))
        odd = {i: lines[i] for i in sorted(there & set(lines)) if i not in known and i not in NOT_COUNTED}
        self.assertEqual(odd, {}, 'решить по каждой строке: слой таблицы статов (byItem, from, fromMore), раздел bonuses, счёт урона '
                                  '(herodamage.MODS) или NOT_COUNTED с причиной')
        self.assertEqual([i for i in NOT_COUNTED if i in known], [])       # посчитана — из списка вон

    def test_tree_file_and_items_speak_one_unit(self):
        """Стат, чьё число игра пересчитывает, в файле чисел дерева — в тех же единицах, что в каталоге: доли процента и числа
        «в секунду», а не сотни и тысячи."""
        cat, values = gamedata.load(ROOT / 'catalog' / 'data'), static('treevalues.json')
        if not cat or not values:
            self.skipTest('нет каталога или файла чисел дерева')
        units = cat['stats']['units']
        got = {}
        for rows in values.values():
            for sid, v in rows if isinstance(rows, list) else ():
                if sid in units:
                    got.setdefault(sid, set()).add(abs(v))
        self.assertTrue(got)
        self.assertEqual({sid: sorted(v) for sid, v in got.items() if max(v) > 25}, {})

    def test_the_pair_of_evasion_nodes_is_seventy_percent(self):
        """«Стратегия бегства (Escape Strategy)» и «Тщательное планирование (Careful Consideration)» вместе — +70% уклонения, бьют героя
        или нет: дерево и таблица статов игры."""
        cat, values, said = gamedata.load(ROOT / 'catalog' / 'data'), static('treevalues.json'), static('treestats.json')
        if not cat or not values:
            self.skipTest('нет каталога или файла чисел дерева')
        both = sorted(n for n, rows in values.items() if {g for g, _v in rows} == {i for ids in cat['stats']['stats']['evasion']['either'] for i in ids})
        self.assertEqual([len(said[n]) for n in both], [2, 2])
        inc = lambda nodes: heromodel.totals(cat, heromodel.context(cat, values, nodes, [], level=80), [])['evasion']['inc']      # noqa: E731
        self.assertEqual((inc(both), inc(both[:1]), inc(both[1:]), inc(())), (70, -30, -30, 0))

    def test_layers_of_the_stat_table_are_game_stats(self):
        """Каждое свойство слоёв таблицы статов каталога есть в описаниях свойств игры (дерево и общие); у правила «от числа на
        надетом предмете» число (или несколько — они складываются) — стат, который предмет несёт, его требование или сам предмет, у правила «от стата героя» — стат,
        атрибут или счёт героя (server.hero_counts), классы — классы предметов игры. То же — разделы bonuses (доля бонусов надетого
        предмета), passives (числа самих узлов) и taken (удар по герою)."""
        known = {i for d in game_descriptions() for i in d['ids']}
        if not known:
            self.skipTest('описаний свойств игры нет')
        extra = json.loads((ROOT / 'catalog' / 'extra' / 'stats.json').read_text(encoding='utf-8'))
        table, bonuses, taken = extra['stats'], extra['bonuses'], extra['taken']
        layers = itemstats.LAYERS + itemstats.KEYED
        ids = [i for s in table.values() for i in itemstats.game_ids({f: s[f] for f in layers if f in s})]
        ids += [i for s in table.values() for f in ('pure', 'pct') for i in s.get(f) or ()]
        ids += [i for s in table.values() for side in list(s.get('either') or ()) + [s.get('near') or ()] for i in side]
        ids += list(bonuses) + list(taken) + list(extra['passives']) + [r['gives'] for r in extra['passives'].values() if 'gives' in r]
        rules, by_hero = ([(i, r) for s in table.values() for i, r in (s.get(f) or {}).items()] for f in ('byItem', 'byHero'))
        self.assertTrue(rules and by_hero)
        self.assertEqual([i for i in ids if i not in known], [])
        carried = {sid for sid, s in table.items() if s.get('prop')} | {'req.str', 'req.dex', 'req.int', 'worn'}
        whose = set(table) | {'supports.str', 'supports.dex', 'supports.int', 'supports.each', 'augments'}
        number = lambda r: r.get('from', 0) > 0 or r.get('per') in ('x', '%') or r.get('per', 0) > 0      # noqa: E731
        self.assertEqual([(i, r) for i, r in rules if not {'of', 'on', 'per'} <= set(r) <= {'of', 'on', 'per', 'layer'}
                          or not set(heromodel.numbers_of(r)) <= carried or not number(r)], [])
        self.assertEqual([(i, r) for i, r in by_hero if not set(r) <= {'of', 'per', 'from', 'layer'} or r['of'] not in whose
                          or ('per' in r) == ('from' in r) or not number(r)], [])
        self.assertEqual([(i, r) for i, r in rules + by_hero if r.get('layer', 'flat') not in ('flat', 'inc', 'capUp')], [])
        # статы, из которых берут и которым дают, есть в таблице; у доли «только эти строки» (pure) — строки самого стата
        self.assertEqual([(sid, to) for sid, s in table.items() for f in itemstats.LINKS for to in s.get(f) or () if to not in table], [])
        self.assertEqual([(sid, i) for sid, s in table.items() for i in s.get('pure') or ()
                          if i not in s.get('ids', []) + s.get('capUp', []) + list(s.get('byItem') or ())], [])
        self.assertEqual([(i, r) for i, r in taken.items() if r['as'] not in ('bypass', 'reserved', 'mana', 'esCap', 'esGone', 'crit', 'more', 'moreDot',
                                                                             'armour', 'armourCap', 'noRes', 'turn', 'bypassDot', 'armourGone',
                                                                             'soak', 'less', 'rolls', 'avoid', 'evadeCap', 'deflect', 'deflectInc',
                                                                             'deflectMore', 'ci', 'blocked', 'blockLuck')
                          or ('from' in r) != (r['as'] == 'turn') or ('to' in r) != (r['as'] in ('turn', 'noRes', 'soak', 'rolls'))
                          or ('of' in r) != (r['as'] in ('soak', 'deflect'))], [])
        # чем гасят и из чего отклоняют — числа героя, что гасят и бросают — виды урона
        self.assertEqual({r['of'] for r in taken.values() if 'of' in r}, {'armour', 'evasion', 'es', 'ward'})
        kinds = {'physical', 'fire', 'cold', 'lightning', 'chaos'}
        self.assertEqual([i for i, r in taken.items() if r['as'] in ('soak', 'rolls') and not set(r['to']) <= kinds], [])
        cat = gamedata.load(ROOT / 'catalog' / 'data')
        if cat:
            classes = {b['class'] for b in cat['bases'].values()}
            on = {c for r in [r for _i, r in rules] + list(bonuses.values()) + list(taken.values()) for c in r.get('on') or ()}
            on |= {c for s in table.values() for f in ('from', 'fromMore') for c in s.get(f) or ()}
            self.assertEqual(sorted(on - classes), [])


if __name__ == '__main__':
    unittest.main()
