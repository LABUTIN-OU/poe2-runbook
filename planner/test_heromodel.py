# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Модель стата героя (heromodel.py): база героя, дерево, награды из лога, «увеличения», «more», увеличение одной
вещи, порог с прибавками; сравнение вещей итогом героя; числа узлов дерева (treegeo.stat_reader).
Запуск: python -X utf8 -m unittest planner.test_heromodel"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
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
    cat = copy.deepcopy(test_itemstats.CAT)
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

    def test_increase_of_one_item_and_the_cap(self):
        """«… с надетого щита» растит собственное число щита раньше общих процентов; прибавка к максимуму сопротивления
        поднимает порог; штраф актов ложится на сопротивление; стат, который дерево обнуляет, — без итога."""
        self.cat['stats']['stats']['res_cold']['act_penalty'] = True
        values = {'s': [['shield_defences_pct', 50]], 'm': [['max_cold', 2]], 'c': [['cold', 10]]}
        ctx = heromodel.context(self.cat, values, ['s', 'm', 'c'], [], level=10, penalty=30, voided={'life'})
        shield = test_herostats.text('Щиты', 'Шапка мудреца', props=['Энергетический щит: 40'])   # класс вещи — из пары ниже
        t = heromodel.totals(self.cat, ctx, [(self.p(shield), 'Shield'), (self.p(amulet('+20 к максимуму энергетического щита')), 'Amulet')])
        self.assertEqual((t['es']['total'], t['es']['from']), (80, {'Shield': 50}))          # 40 × 1,5 + 20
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

    def test_tree_file_and_items_speak_one_unit(self):
        """Стат, чьё число игра пересчитывает, в файле чисел дерева — в тех же единицах, что в каталоге: доли процента и числа
        «в секунду», а не сотни и тысячи."""
        import gamedata
        root = Path(HERE).parent
        cat = gamedata.load(root / 'catalog' / 'data')
        path = Path(HERE) / 'static' / 'treevalues.json'
        if not cat or not path.is_file():
            self.skipTest('нет каталога или файла чисел дерева')
        units = cat['stats']['units']
        got = {}
        for rows in json.loads(path.read_text(encoding='utf-8')).values():
            for sid, v in rows if isinstance(rows, list) else ():
                if sid in units:
                    got.setdefault(sid, set()).add(abs(v))
        self.assertTrue(got)
        self.assertEqual({sid: sorted(v) for sid, v in got.items() if max(v) > 25}, {})

    def test_layers_of_the_stat_table_are_game_stats(self):
        """Каждое свойство слоёв таблицы статов каталога есть в описаниях свойств игры (дерево и общие)."""
        root = Path(HERE).parent
        src = root / 'catalog' / 'sources'
        try:
            base = src / (src / 'current.txt').read_text(encoding='utf-8').strip()
        except OSError:
            self.skipTest('источников каталога нет')
        known = {i for d in treegeo.read_descriptions(base) for i in d['ids']}
        if not known:
            self.skipTest('описаний свойств игры нет')
        table = json.loads((root / 'catalog' / 'extra' / 'stats.json').read_text(encoding='utf-8'))['stats']
        ids = [i for s in table.values() for f in itemstats.LAYERS for i in s.get(f) or ()]
        ids += [i for s in table.values() for f in ('from', 'convert') for xs in (s.get(f) or {}).values() for i in xs]
        self.assertEqual([i for i in ids if i not in known], [])


if __name__ == '__main__':
    unittest.main()
