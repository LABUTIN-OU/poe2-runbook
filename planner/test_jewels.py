# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Самоцветы — слот билда (работа «Самоцветы», кусок 2): номера гнёзд, места героя, что в счёте, вид самоцвета, окно на
копию самоцвета и «Вставить». Запуск: python -m unittest planner.test_jewels"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildplan  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import jewels  # noqa: E402
import server  # noqa: E402
import treeplan  # noqa: E402
import pinned  # noqa: E402

# копии самоцветов автора (work/jewels/samples, русский клиент): 03 — энергощит 19%, 04 — ничего из списка «энергощит»
SAPPHIRE_ES = '''Класс предмета: Самоцветы
Редкость: Редкий
Проклятый хрусталь
Сапфир
--------
Уровень предмета: 76
--------
{ Префикс "Мерцающий" (Уровень: 1) — Энергетический щит }
19(10-20)% увеличение максимума энергетического щита
{ Префикс "Вздрагивающий" (Уровень: 1) — Стихийный, Молния, Состояние }
15(10-15)% увеличение силы накладываемого вами шока
{ Суффикс "барьеров" (Уровень: 1) }
Дарует дополнительный порог оглушения в размере 11(5-15)% от максимума энергетического щита
{ Суффикс "закалки" (Уровень: 1) — Состояние }
Дарует дополнительный порог состояний в размере 14(5-15)% от максимума энергетического щита
--------
Поместите в доступное гнездо для самоцветов на дереве пассивных умений. Чтобы вынуть из гнезда, щёлкните по нему правой кнопкой мыши.
'''
SAPPHIRE_JUNK = '''Класс предмета: Самоцветы
Редкость: Редкий
Племенной узор
Сапфир
--------
Уровень предмета: 22
--------
{ Префикс "Хаотический" (Уровень: 1) — Урон, Хаос }
7(7-13)% увеличение урона хаосом
{ Префикс "Жертвенный" (Уровень: 1) — Здоровье, Приспешник }
22(15-25)% увеличение максимума здоровья подношений
{ Суффикс "ледников" (Уровень: 1) — Стихийный, Холод, Состояние }
17(10-20)% повышение скорости накопления шкалы заморозки боевыми посохами
{ Суффикс "паралича" (Уровень: 1) — Стихийный, Молния, Состояние }
25(15-25)% увеличение длительности шока
--------
Поместите в доступное гнездо для самоцветов на дереве пассивных умений. Чтобы вынуть из гнезда, щёлкните по нему правой кнопкой мыши.
'''
# пример автора (замечание № 1, пункт 5): энергощит от фокуса в руках — слой from модели героя — и два лишних суффикса
# (имя префикса в копии — для пробы: семейство узнаётся по строке)
SAPPHIRE_FOCUS = '''Класс предмета: Самоцветы
Редкость: Редкий
Проба фокуса
Сапфир
--------
Уровень предмета: 79
--------
{ Префикс "Фокусирующий" (Уровень: 1) — Энергетический щит }
40(30-50)% увеличение энергетического щита от фокуса в руках
{ Суффикс "ледников" (Уровень: 1) — Стихийный, Холод, Состояние }
17(10-20)% повышение скорости накопления шкалы заморозки боевыми посохами
{ Суффикс "паралича" (Уровень: 1) — Стихийный, Молния, Состояние }
25(15-25)% увеличение длительности шока
--------
Поместите в доступное гнездо для самоцветов на дереве пассивных умений. Чтобы вынуть из гнезда, щёлкните по нему правой кнопкой мыши.
'''


def sock(nid):
    return {'id': nid, 'name': 'Гнездо для самоцвета', 'kind': 'socket'}


# План автора в главном: «После восхождения» — гнёзда 1969, 1972; «Карты» — 1972, 1969, 1979 (другой порядок в версии)
PLAN = {
    'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}, {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
              {'id': 'grelwood', 'zone': 'G1_4', 'name': 'Грельвуд'}],
    'stages': [{'id': 'start', 'name': 'Старт', 'tree': 'none'},
               {'id': 'djinn', 'name': 'После восхождения', 'from': 'clearfell', 'tree': 'djinn'},
               {'id': 'maps', 'name': 'Карты', 'from': 'grelwood', 'tree': 'maps'}],
    'tree': {'phases': [{'id': 'none', 'name': 'Без гнёзд', 'nodes': [{'id': 'energy_shield15', 'name': 'Энергетический щит'}]},
                        {'id': 'djinn', 'name': 'После восхождения', 'nodes': [sock('jewel_slot1969'), sock('jewel_slot1972')]},
                        {'id': 'maps', 'name': 'Карты', 'nodes': [sock('jewel_slot1972'), sock('jewel_slot1969'), sock('jewel_slot1979')]}]},
}


class NumbersTest(unittest.TestCase):
    def test_one_number_per_socket_for_the_whole_plan(self):
        """Номер гнезда — один на весь план: по первому появлению, если идти по этапам подряд и внутри версии — по её
        порядку. У автора версия «Карты» перечисляет гнёзда в другом порядке, чем «После восхождения», — номера не
        переставляются. Гнездо, взятое героем мимо плана, — следом, по порядку взятия."""
        self.assertEqual(jewels.plan_sockets(PLAN), ['jewel_slot1969', 'jewel_slot1972', 'jewel_slot1979'])
        self.assertEqual(jewels.numbers(PLAN), {'jewel_slot1969': 1, 'jewel_slot1972': 2, 'jewel_slot1979': 3})
        taken = ['energy_shield15', 'jewel_slot1960', 'jewel_slot1972', 'jewel_slot1956']
        self.assertEqual(jewels.numbers(PLAN, taken)['jewel_slot1960'], 4)
        self.assertEqual(jewels.numbers(PLAN, taken)['jewel_slot1956'], 5)
        self.assertEqual(jewels.stage_sockets(PLAN), {'start': [], 'djinn': ['jewel_slot1969', 'jewel_slot1972'],
                                                      'maps': ['jewel_slot1972', 'jewel_slot1969', 'jewel_slot1979']})
        self.assertTrue(jewels.has(PLAN))
        self.assertFalse(jewels.has(dict(PLAN, stages=PLAN['stages'][:1])))

    def test_places_are_the_taken_sockets(self):
        """Места слота — взятые героем гнёзда (по логу), по номеру; узлы не-гнёзда — не места."""
        got = jewels.spots(PLAN, ['jewel_slot1972', 'energy_shield15', 'jewel_slot1969'])
        self.assertEqual([(s['node'], s['n'], s['key']) for s in got],
                         [('jewel_slot1969', 1, 'jewels/jewel_slot1969'), ('jewel_slot1972', 2, 'jewels/jewel_slot1972')])
        self.assertEqual(jewels.node_of('jewels/jewel_slot1969'), 'jewel_slot1969')
        self.assertIsNone(jewels.node_of('ring1/'))

    def test_places_for_a_unique_jewel(self):
        """Место уникального самоцвета — обычное гнездо: в «зловещее» (взятое героем и то, что даёт «Дар Зарока») игра его не пустит. Номера
        гнёзд от этого не меняются, первое гнездо по плану — тоже обычное."""
        taken = ['voices_jewel_slot2', 'jewel_slot1972', 'jewel_slot1960']
        places = lambda *item: [(s['node'], s['n']) for s in jewels.spots(PLAN, taken, *item)]      # noqa: E731
        self.assertEqual(places(), [('jewel_slot1972', 2), ('voices_jewel_slot2', 4), ('jewel_slot1960', 5)])
        self.assertEqual(places({'rarity': 'rare'}), places())
        self.assertEqual(places({'rarity': 'unique'}), [('jewel_slot1972', 2), ('jewel_slot1960', 5)])
        early = dict(PLAN, tree={'phases': [dict(PLAN['tree']['phases'][0], items=[{'id': jewels.ZAROKH}]), *PLAN['tree']['phases'][1:]]})
        self.assertEqual([jewels.first(early, *x)[1]['id'] for x in ((), ({'rarity': 'rare'},), ({'rarity': 'unique'},))], ['start', 'start', 'djinn'])

    def test_stage_that_judges_jewels(self):
        """Гнёзд у героя ещё нет (этап без гнёзд) — самоцвет судят по списку этапа, где гнёзда появятся; этап с гнёздами
        судит сам. С какого шага у плана первое гнездо — начало этого этапа."""
        self.assertEqual(jewels.stage_at(PLAN, 0), 1)
        self.assertEqual(jewels.stage_at(PLAN, 1), 1)
        self.assertEqual(jewels.stage_at(PLAN, 2), 2)
        self.assertEqual(jewels.first(PLAN)[0], 'clearfell')

    def test_counted_only_in_a_taken_socket_after_the_last_drop(self):
        """В счёт идёт только самоцвет во взятом гнезде, вставленный позже, чем гнездо последний раз сняли: снятое
        гнездо — запись забыта (и строка в журнале)."""
        worn = {'jewels/jewel_slot1969': {'at': 100.0, 'item': {'name': 'А'}},
                'jewels/jewel_slot1972': {'at': 100.0, 'item': {'name': 'Б'}}, 'ring1/': {'at': 1.0, 'item': {'name': 'К'}}}
        spots = jewels.spots(PLAN, ['jewel_slot1969', 'jewel_slot1972'])
        self.assertEqual(sorted(jewels.live(worn, [], spots)), ['jewels/jewel_slot1969', 'jewels/jewel_slot1972'])
        drop = [{'type': 'passive', 'op': 'drop', 'id': 'jewel_slot1972', 'ts': 150.0}]
        self.assertEqual(sorted(jewels.live(worn, drop, spots)), ['jewels/jewel_slot1969'])
        self.assertEqual([(g['n'], g['name']) for g in jewels.gone(worn, drop, jewels.numbers(PLAN))], [(2, 'Б')])
        # сняли до вставки — вставленный позже в счёте
        early = [{'type': 'passive', 'op': 'drop', 'id': 'jewel_slot1972', 'ts': 50.0}]
        self.assertEqual(sorted(jewels.live(worn, early, spots)), ['jewels/jewel_slot1969', 'jewels/jewel_slot1972'])
        self.assertEqual(jewels.gone(worn, early, {}), [])


class KindsTest(unittest.TestCase):
    """Вид самоцвета — по меткам базы (gamedata.JEWEL_KINDS), как род у доспеха: набор на каждый вид."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(server.ROOT / 'catalog' / 'data')
        if not cls.cat or not any(b.get('class') == jewels.CLASS for b in cls.cat['bases'].values()):
            raise unittest.SkipTest('в каталоге нет самоцветов (кусок 1)')

    def test_a_tag_set_per_kind(self):
        """«Jewel» — по набору на вид (Рубин, Изумруд, Сапфир, Алмаз, утерянные порознь); «Jewel intjewel» — только
        Сапфир, а не Алмаз с метками всех трёх видов. Род доспеха читается как прежде."""
        sets = gamedata.tag_sets(self.cat, 'Jewel')
        kinds = sorted(tuple(sorted(set(ts) & gamedata.JEWEL_KINDS)) for ts in sets)
        self.assertIn(('intjewel',), kinds)
        self.assertIn(('dexjewel', 'intjewel', 'strjewel'), kinds)
        sap = gamedata.tag_sets(self.cat, 'Jewel intjewel')
        self.assertEqual([sorted(set(ts) & gamedata.JEWEL_KINDS) for ts in sap], [['intjewel']])
        self.assertEqual(gamedata.spec_parts('Jewel intjewel'), ('Jewel', 'intjewel'))
        self.assertEqual(gamedata.spec_parts('Helmet int_armour'), ('Helmet', 'int_armour'))
        self.assertEqual(len(gamedata.tag_sets(self.cat, 'Helmet int_armour')), 1)

    def test_memory_follows_the_stat_table(self):
        """Что самоцветы несут, считается раз на данные игры (jewels.memo), но по таблице статов: каталог, где у стата
        другие свойства (свой стат автора после правки — gamedata.with_stats собирает каталог заново), получает свой
        ответ, а не прежний из памяти; исходный каталог отвечает по-прежнему. ЭЩ у самоцветов — только «увеличением» и
        строками «от предмета в руках» (inc, from): без них энергощит самоцвет не несёт. Каталог-копия — без посчитанного
        по таблице статов (как у gamedata.with_stats)."""
        t = self.cat['stats']['stats']
        es = dict(t['es'], inc=[], more=[], **{'from': {}})
        mine = dict({k: v for k, v in self.cat.items() if not k.startswith('_')},
                    stats=dict(self.cat['stats'], stats=dict(t, es=es)))
        self.assertIn('es', jewels.carry(self.cat))
        self.assertNotIn('es', jewels.carry(mine))
        self.assertIn('es', jewels.carry(self.cat))
        self.assertNotIn('es', jewels.lines(mine, 'ru'))
        self.assertTrue(jewels.lines(self.cat, 'ru')['es'])

    def test_affix_room_is_the_class_rule_of_the_catalogue(self):
        """Мест у самоцвета — по правилу класса каталога (jewels.rules.slots): жёлтый 2 + 2, синий 1 + 1; правила нет —
        None (полоски нет), а у вещей слотов места прежние (herostats.AFFIXES)."""
        self.assertEqual((jewels.affix_room(self.cat, 'rare'), jewels.affix_room(self.cat, 'magic')), (4, 2))
        self.assertIsNone(jewels.affix_room(self.cat, 'unique'))
        self.assertIsNone(jewels.affix_room({}, 'rare'))
        self.assertEqual(herostats.AFFIXES, {'rare': 6, 'magic': 2})

    def test_what_jewels_carry_and_on_which_kind(self):
        """Что самоцветы несут — строки простых видов, которыми стат их считает (itemstats.stat_feeds — замечание автора
        № 1, пункт 5): аффиксом, «увеличением» или другим слоем модели героя. Энергощит — на Сапфире («увеличение
        максимума», «от фокуса в руках») и на Рубине («…от щита в руках»), скорость передвижения — на Изумруде, броня — на
        Рубине; сопротивление огню — только максимумом сопротивления (слой capUp) на Рубине; здоровья у простых самоцветов
        нет. Слова вида — названия баз игры на языке страницы."""
        carry = jewels.carry(self.cat)
        self.assertEqual(carry.get('es'), ['strjewel', 'intjewel'])
        self.assertEqual(carry.get('speed'), ['dexjewel'])
        self.assertEqual(carry.get('armour'), ['strjewel'])
        self.assertEqual(carry.get('res_fire'), ['strjewel'])
        self.assertEqual(jewels.lines(self.cat, 'ru')['res_fire'], ['#% к максимальному сопротивлению огню'])
        self.assertNotIn('life', carry)
        self.assertEqual(jewels.kind_words(self.cat, 'ru')['intjewel'], 'Сапфир')
        self.assertEqual(jewels.kind_words(self.cat, 'en')['intjewel'], 'Sapphire')
        self.assertIn('#% увеличение максимума энергетического щита', jewels.lines(self.cat, 'ru')['es'])

    @pinned.world
    def test_one_knowledge_of_a_line(self):
        """Замечание автора № 1, пункт 5: ОДНО знание «стат считает строку» (itemstats.stat_feeds) — числом или любым слоем
        модели героя; им же паспорт раскладывает строки. «40% увеличение энергетического щита от фокуса в руках»: паспорт —
        энергощит слоем from (Focus), самоцвет несёт энергощит (carried); строка вида у редактора и отметка «уже в стате»
        поля добавления (stat_parts.layers) её знают, а строки числа у стата прежние; у слота самоцветов энергощит —
        источник (запись layer), на классе самоцветов, не наверняка; в полоске аффиксов самоцвета префикс работает на
        энергощит. Мир 0.5.5.10 (каталог по папке, pinned): копия — из клиента 0.5.5."""
        cat = pinned.catalog()
        feeds = itemstats.stat_feeds(cat)['es']
        self.assertTrue({'base_maximum_energy_shield', 'maximum_energy_shield_+%', 'energy_shield_from_focus_+%'} <= feeds)
        self.assertFalse(set(cat['stats']['stats']['es']['local']) & feeds)
        item = itemcopy.identify(cat, itemcopy.parse(SAPPHIRE_FOCUS))
        p = itemstats.passport(cat, item)
        self.assertEqual(([(x['stat'], x['layer'], x['cls'], x['v']) for x in p['layered']], p['stats']), ([('es', 'from', 'Focus', 40)], {}))
        self.assertEqual(itemstats.carried(cat, item), {'es'})
        self.assertIn('#% увеличение энергетического щита от фокуса в руках', jewels.lines(cat, 'ru')['es'])
        parts = buildplan.stat_parts(cat, 'es', 'ru')
        self.assertEqual(parts['lines'], ['# к максимуму энергетического щита'])
        self.assertIn('#% увеличение энергетического щита от фокуса в руках', parts['layers'])
        self.assertIn('#% увеличение максимума энергетического щита', parts['layers'])
        plan = {'slots': [jewels.slot(cat)]}
        where = herostats.carriers(cat, plan)
        f = where['es'][jewels.ID]
        self.assertTrue(f['layer'] and jewels.carries(f))
        self.assertEqual((f['every'], f['on']), (False, [jewels.CLASS]))
        self.assertIn(jewels.ID, herostats.source_slots(where, 'es'))
        self.assertNotIn(jewels.ID, herostats.sure_slots(where, 'es'))
        item['advanced'] = True
        bar = herostats.affix_bar(cat, cat['stats']['stats'], [{'id': 'es'}], where, jewels.ID, item)
        self.assertEqual(([c['stat'] for c in bar], bar[0]['q']), (['es', None, None, None], 0.8))

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_where_nodes_without_a_path_come_from(self):
        """Узлы дерева без пути дают два уникальных самоцвета и узел Восхождения Оракула — с размерами игры в единицах дерева. Узел узнаётся по своей строке:
        нет строк узлов — остаются самоцветы; в каталоге без этого правила источников нет. Странице — названия и строка кольца на её языке."""
        static = Path(HERE) / 'static'
        asc = treeplan.load_geo(static / 'ascendancy.json')
        lines = json.loads((static / 'treestats.json').read_text(encoding='utf-8'))
        rules = jewels.loose(self.cat, lines, asc)
        self.assertEqual([(r['by'], r.get('unique'), r.get('node'), r.get('asc'), r.get('radius')) for r in rules], [
            ('keystone', 'From Nothing', None, None, 840), ('socket', 'Controlled Metamorphosis', None, None, None),
            ('taken', None, 'AscendancyDruid1Notable1', 'Oracle', 1260)])
        self.assertEqual(rules[1]['rings'], [[1, 546, 798], [2, 672, 924], [3, 798, 1050], [4, 924, 1176], [5, 1050, 1302], [6, 1176, 1428],
                                             [7, 1386, 1638], [8, 1512, 1764]])
        self.assertEqual(jewels.loose(self.cat), rules[:2])
        view = jewels.loose_view(self.cat, rules, asc, 'de')
        self.assertEqual([r['name'] for r in view], ['Из ничего (From Nothing)', 'Управляемый метаморфоз (Controlled Metamorphosis)',
                                                     'Переплетённые реальности (Entwined Realities)'])
        self.assertEqual((view[1]['rings'][4], view[2]['asc'], view[2]['node']),
                         ([5, 1050, 1302, 'Beeinflusst nur Passive in mittlerem-großem Ring'], 'Oracle', 'AscendancyDruid1Notable1'))
        bare = dict(self.cat['jewels']['rules'])
        bare.pop('loose')
        self.assertEqual(jewels.loose(dict(self.cat, jewels=dict(self.cat['jewels'], rules=bare)), lines, asc), [])
        self.assertEqual(jewels.loose(None), [])

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_one_knowledge_of_a_line_in_1_0(self):
        """Пара к test_one_knowledge_of_a_line на текущих данных игры 1.0 (каталог 1.0.0.2-early от 11.12.2026 22:40). Знание
        «стат считает строку» то же: паспорт, «несёт», строки редактора, источник у слота. Другое — ступень строки:
        энергощит от фокуса у Сапфира в 1.0 — 32–48 (Mods.JewelFocusEnergyShield игры 1.0.0.2; в 0.5.5 — 30–50), и тот же
        «40%» в полоске аффиксов — 40 / 48 = 0,83, а не 40 / 50 = 0,8. Копий самоцветов из клиента 1.0 у проекта нет:
        копия — та, что написал бы клиент 1.0 (диапазон ступени 1.0)."""
        cat = self.cat
        item = itemcopy.identify(cat, itemcopy.parse(SAPPHIRE_FOCUS.replace('40(30-50)%', '40(32-48)%')))
        p = itemstats.passport(cat, item)
        self.assertEqual(([(x['stat'], x['layer'], x['cls'], x['v']) for x in p['layered']], p['stats']), ([('es', 'from', 'Focus', 40)], {}))
        self.assertEqual(itemstats.carried(cat, item), {'es'})
        self.assertIn('#% увеличение энергетического щита от фокуса в руках', jewels.lines(cat, 'ru')['es'])
        self.assertIn('#% увеличение энергетического щита от фокуса в руках', buildplan.stat_parts(cat, 'es', 'ru')['layers'])
        where = herostats.carriers(cat, {'slots': [jewels.slot(cat)]})
        self.assertIn(jewels.ID, herostats.source_slots(where, 'es'))
        self.assertNotIn(jewels.ID, herostats.sure_slots(where, 'es'))
        fam = next(f for f in cat['mods'].values() if any(m['id'] == 'JewelFocusEnergyShield' for m in f['mods']))
        self.assertEqual([m['vals'] for m in fam['mods'] if m['id'] == 'JewelFocusEnergyShield'], [[[32, 48]]])
        item['advanced'] = True
        bar = herostats.affix_bar(cat, cat['stats']['stats'], [{'id': 'es'}], where, jewels.ID, item)
        self.assertEqual(([c['stat'] for c in bar], bar[0]['q']), (['es', None, None, None], 0.83))

    def test_game_properties_of_a_kind(self):
        """Поле своего списка самоцветов находит свойства игры по виду (замечание автора № 1): строки выбора свойств
        (gamedata.affix_lines), которые бывают аффиксом на базах вида (herostats.spec_lines) — у Сапфира урон приспешников и
        энергощит от фокуса, у Рубина их нет."""
        sap = herostats.spec_lines(self.cat, '%s intjewel' % jewels.CLASS)
        ruby = herostats.spec_lines(self.cat, '%s strjewel' % jewels.CLASS)
        self.assertTrue({'minion_damage_+%', 'energy_shield_from_focus_+%'} <= sap)
        self.assertFalse({'minion_damage_+%', 'energy_shield_from_focus_+%'} & ruby)
        self.assertTrue(sap <= set(gamedata.affix_lines(self.cat)))

    def test_jewel_slot_is_a_source_by_its_layer_line(self):
        """Поправка 1 ведущей к фазе Б куска 3: слот самоцветов — источник стата, который самоцвет несёт обычным свойством,
        в том числе строкой слоя («увеличением», то же знание, что у вида — jewels.carry): энергощит Сапфира — источник у
        слота, и при списке «решают по порядку: энергощит, скорость» номера — {es: 1, speed: 2}; на классе
        самоцветов он бывает (may_carry), но не наверняка — в редкость стата у билда «увеличение» не идёт. Источники вещей
        прежние."""
        helmet = {'id': 'helmet', 'name': 'Шлем', 'gear': 'Helmet'}
        plan = {'slots': [helmet, jewels.slot(self.cat)]}
        where = herostats.carriers(self.cat, plan)
        alone = herostats.carriers(self.cat, {'slots': [helmet]})
        self.assertIn(jewels.ID, herostats.source_slots(where, 'es'))
        self.assertNotIn(jewels.ID, herostats.sure_slots(where, 'es'))
        self.assertTrue(herostats.may_carry(where, 'es', jewels.ID, jewels.CLASS))
        for sid in ('es', 'speed', 'armour', 'life'):
            self.assertEqual([s for s in herostats.source_slots(where, sid) if s != jewels.ID], herostats.source_slots(alone, sid))
            self.assertEqual([s for s in herostats.sure_slots(where, sid) if s != jewels.ID], herostats.sure_slots(alone, sid))
        lists = {jewels.ID: {'own': True, 'order': [{'id': 'es'}, {'id': 'speed'}], 'sum': [], 'tie': []}}
        self.assertEqual(herostats.order_numbers(where, dict(plan, lists=lists), jewels.ID), {'es': 1, 'speed': 2})
        # стат, которого самоцвет не несёт ни одной строкой (здоровье), — не источник; сопротивление огню Рубин несёт
        # максимумом сопротивления (слой capUp) — источник (замечание автора № 1, пункт 5)
        self.assertNotIn(jewels.ID, herostats.source_slots(where, 'life'))
        self.assertIn(jewels.ID, herostats.source_slots(where, 'res_fire'))


class AppJewelTest(unittest.TestCase):
    """Путь пробы на программе: гнездо взято → копия самоцвета → «Вставить» → самоцвет в счёте; второй слабее — «НЕ НУЖНО»;
    гнездо снято — самоцвет ушёл из счёта."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        plan = dict(PLAN, slots=[{'id': 'body', 'name': 'Нательный доспех', 'classes': ['Body Armour'], 'gear': 'Body Armour int_armour'}],
                    stages=[dict(st, stats={'order': ['es'], 'sum': ['res_fire'], 'tie': []}) for st in PLAN['stages']],
                    goals=[])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        self.lines = [
            '2026/11/11 20:07:03 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
            '2026/11/11 20:07:03 1 a [INFO Client 1] [SCENE] Set Source [Берег реки]',
            '2026/11/11 20:08:00 1 a [INFO Client 1] : Проба (Чародейка) достигает 2 уровня',
            '2026/11/11 20:10:55 1 a [DEBUG Client 1] Generating level 2 area "G1_2" with seed 5',
            '2026/11/11 20:10:56 1 a [INFO Client 1] [SCENE] Set Source [Клирфелл]']
        self.log.write_text('\n'.join(self.lines) + '\n', encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self):
        # проверка мира 0.5.5.10 (pinned.world) — программа на его каталоге, дереве и справочнике, по папкам
        app = (pinned.app if pinned.pinned_test(self) else server.App)(self.log, self.plan, self.runs)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if not any(b.get('class') == jewels.CLASS for b in (app.catalog or {}).get('bases', {}).values()):
            self.skipTest('в каталоге нет самоцветов (кусок 1)')
        return app

    def add(self, *lines):
        with self.log.open('a', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')

    def test_no_sockets_yet_says_later(self):
        """Гнёзд у героя ещё нет: окно не молчит и не врёт — «ПОЗЖЕ», первое гнездо по плану — шаг «Клирфелл», кнопки нет;
        самоцвет без ничего из списка — «НЕ НУЖНО»."""
        app = self.start()
        self.assertTrue(app.take_copy(SAPPHIRE_ES, ts=100.0))
        cp = app.view()['copy']
        self.assertTrue(cp['jewel'])
        self.assertEqual([r['row'] for r in cp['rows']], ['jewel:'])
        self.assertEqual(cp['answer']['kind'], 'later')
        self.assertIn('гнёзд ещё нет', cp['answer']['why'])
        self.assertIn('Клирфелл', cp['answer']['why'])
        self.assertFalse(cp['rows'][0]['keep'])                 # вставлять некуда — «Вставить» нет
        self.assertFalse(app.wear({'row': 'jewel:'}))
        self.assertTrue(app.take_copy(SAPPHIRE_JUNK, ts=200.0))
        self.assertEqual(app.view()['copy']['answer']['kind'], 'sell')
        # уникальному — то же: гнёзд нет никаких
        self.assertTrue(app.take_copy(SAPPHIRE_ES.replace('Редкость: Редкий', 'Редкость: Уникальный'), ts=300.0))
        self.assertEqual(app.view()['copy']['answer']['why'], cp['answer']['why'])

    def test_focus_line_is_a_list_stat(self):
        """Замечание автора № 1, пункт 5: «40% увеличение энергетического щита от фокуса в руках» — строка, которой
        энергощит списка считает самоцвет (слой from). В пустое гнездо — «ВСТАВИТЬ · в пустое гнездо 1», хотя фокуса в руке
        героя нет и строка ему сейчас ничего не даёт; строка гнезда о крафте — по тому же вердикту, что у окна: не «в нём
        нет ничего из списка»."""
        app = self.start()
        self.add('2026/11/11 20:12:00 1 a [INFO Client 1] Successfully allocated passive skill id: jewel_slot1969, name: Гнездо для самоцвета')
        with app.cond:
            app.poll_log()
        self.assertTrue(app.take_copy(SAPPHIRE_FOCUS, ts=300.0))
        cp = app.view()['copy']
        t0 = time.time()
        while cp.get('pending') and time.time() - t0 < 120:
            time.sleep(0.05)
            cp = app.view()['copy']
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('jewel:jewel_slot1969', 'insert', 'в пустое гнездо 1'))
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.assertNotIn('нет ничего из списка', str((row.get('craftLine') or {}).get('why') or ''))

    def test_less_damage_does_not_fill_the_socket(self):
        """Пустое гнездо и «Урон героя»: число урона в строке есть и без самоцвета, поэтому «лучше пустого» — это прибавка урона, а
        не само число. Убавил — «так же»."""
        app = self.start()
        self.add('2026/11/11 20:12:00 1 a [INFO Client 1] Successfully allocated passive skill id: jewel_slot1969, name: Гнездо для самоцвета')
        with app.cond:
            app.poll_log()
        real = herostats.compare
        for delta, want in ((-1, 'same'), (1, 'better')):
            def damage(*a, **k):
                got = real(*a, **k)
                if a[2] == jewels.ID and 'raw' not in k:
                    got['lines'] = [{'id': herostats.DAMAGE, 'now': 100, 'new': 100 + 10 * delta, 'rel': 10 * delta, 'delta': delta, 'd': delta,
                                     'cls': 'grow', 'arm': True, 'minor': False, 'name': 'Урон героя', 'short': 'Урон героя', 'unit': '', 'cap': None}]
                return got
            with mock.patch.object(herostats, 'compare', damage):
                self.assertTrue(app.take_copy(SAPPHIRE_JUNK, ts=300.0 + delta))
                row = next(r for r in app.view()['copy']['rows'] if r['row'] == 'jewel:jewel_slot1969')
            self.assertEqual(row['verdict'], want)

    @pinned.world
    def test_insert_count_weaker_and_drop(self):
        """Копии самоцветов автора из клиента 0.5.5 на мире 0.5.5.10 (каталог, дерево, справочник — по папкам)."""
        app = self.start()
        self.add('2026/11/11 20:12:00 1 a [INFO Client 1] Successfully allocated passive skill id: jewel_slot1969, name: Гнездо для самоцвета')
        with app.cond:
            app.poll_log()
        v = app.view()
        self.assertEqual([(t['n'], t['item']) for t in v['jewels']['tiles']], [(1, None)])      # гнездо 1 пусто
        self.assertEqual(v['jewels']['numbers']['jewel_slot1972'], 2)
        # копия — в пустое гнездо 1, «Вставить» залито
        self.assertTrue(app.take_copy(SAPPHIRE_ES, ts=300.0))
        cp = app.view()['copy']
        self.assertEqual((cp['pick'], cp['answer']['kind']), ('jewel:jewel_slot1969', 'insert'))
        self.assertEqual(cp['answer']['why'], 'в пустое гнездо 1')
        self.assertTrue(app.wear({'row': 'jewel:jewel_slot1969'}))
        self.assertEqual(app.run.worn['jewels/jewel_slot1969']['item']['name'], 'Проклятый хрусталь')
        v = app.view()
        self.assertTrue(v['wore']['jewel'])
        self.assertEqual(v['jewels']['tiles'][0]['item']['name'], 'Проклятый хрусталь')
        # полоска плитки: 4 места (жёлтый — 2 + 2), «% увеличение максимума ЭЩ» из списка работает на билд — первым
        bar = v['jewels']['tiles'][0]['item']['bar']
        self.assertEqual(len(bar), 4)
        self.assertEqual((bar[0]['stat'], bar[0]['q']), ('es', 0.95))
        self.assertEqual([c['q'] for c in bar[1:]], [0, 0, 0])
        self.assertIn('jewels/jewel_slot1969', app._worn_counted())
        # «Крафт» знает самоцветы (кусок 3, фаза Б: исключение куска 2 снято): в его Desk — место взятого гнезда и
        # запись вставленного самоцвета
        args = app._desk_args.get('ru')
        self.assertIsNotNone(args)
        self.assertEqual([k for k in herostats.hero_keys(args[2]) if k.startswith(jewels.ID + ':')], ['jewels:jewel_slot1969'])
        self.assertEqual([k for k in args[3] if jewels.node_of(k)], ['jewels/jewel_slot1969'])
        # самоцвет в счёте героя: его место — среди мест героя (как у надетого)
        at = herostats.at_step(app.catalog, app.plan, v['pos'], app.tree_lines(), taken=['jewel_slot1969'])
        self.assertIn('jewels/jewel_slot1969', herostats.hero_keys(at).values())
        # второй слабее, но почти так же — слово, как у вещи (кусок 3, фаза Б): «ОСТАВИТЬ · почти так же» (эмоции герою
        # кампании не падают — пол «с карт»), «вместо [картинка] имя · гнездо 1»; ответ ждёт счёта пути — копия «СЧИТАЮ»
        self.assertTrue(app.take_copy(SAPPHIRE_JUNK, ts=400.0))
        cp = app.view()['copy']
        t0 = time.time()
        while cp.get('pending') and time.time() - t0 < 120:
            time.sleep(0.05)
            cp = app.view()['copy']
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']), ('sell', 'почти так же'))
        self.assertEqual((row['craftLine']['answer'], row['craftLine']['why']), ('Не нужно', 'почти так же'))
        self.assertEqual(row['answer']['vs'][0]['name'], 'Проклятый хрусталь')
        self.assertEqual(row['answer']['vs'][0]['place'], 'гнездо 1')
        self.assertTrue(app.wear({'drop': True}))
        # время вставки — по часам лога пробы (в игре оба времени — одни часы): вставлен раньше, чем гнездо сняли
        app.run.worn['jewels/jewel_slot1969']['at'] = time.mktime(time.strptime('2026/11/11 20:15:00', '%Y/%m/%d %H:%M:%S'))
        # гнездо снято — самоцвет ушёл из счёта, в журнале строка
        self.add('2026/11/11 20:20:00 1 a [INFO Client 1] Successfully unallocated passive skill id: jewel_slot1969, name: Гнездо для самоцвета')
        with app.cond:
            app.poll_log()
        v = app.view()
        self.assertNotIn('jewels/jewel_slot1969', app._worn_counted())
        self.assertFalse((v.get('jewels') or {}).get('tiles'))
        self.assertIn('Гнездо 1 снято: «Проклятый хрусталь» больше не в счёте', [h['text'] for h in v['history']])
        # «Вынуть» в карточке гнезда — забывает одно гнездо
        self.assertTrue(app.wear({'forget': 'jewels/jewel_slot1969'}))
        self.assertNotIn('jewels/jewel_slot1969', app.run.worn)


    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_insert_count_weaker_and_drop_in_1_0(self):
        """Пара к test_insert_count_weaker_and_drop на текущих данных игры 1.0 (каталог 1.0.0.2-early от 11.12.2026 22:40).
        Копий самоцветов из клиента 1.0 у проекта нет: «Проклятый хрусталь» — тот же самоцвет, как его написал бы клиент 1.0
        (строки и ступени — catalog/dat_mods.py из таблицы Mods игры 1.0.0.2, слова — lang-ru.json каталога): энергощит
        12–18 (в 0.5.5 — 10–20), порог оглушения и порог состояний от энергощита — новые строки «Добавляет #% от максимума
        энергетического щита к вашему порогу …», 8–12. Путь тот же — «Вставить», в счёте, второй слабее — «Продать · не лучше
        вставленного»; другое — число полоски: 17 из 18 — 0,94 (в 0.5.5 у «19% из 20» — 0,95). Прежняя копия автора из 0.5.5
        (две строки, которых в 1.0 нет) окно не роняет: строки без семейства, ответ есть на обоих языках страницы."""
        app = self.start()
        ru = app.catalog['lang']['ru']['stats']
        stun, ailment = (ru['add_%%_maximum_energy_shield_to_%s_threshold' % k][0] for k in ('stun', 'ailment'))
        es10 = (SAPPHIRE_ES.replace('19(10-20)% увеличение', '17(12-18)% увеличение')
                .replace('Дарует дополнительный порог оглушения в размере 11(5-15)% от максимума энергетического щита',
                         stun.replace('#', '11(8-12)'))
                .replace('Дарует дополнительный порог состояний в размере 14(5-15)% от максимума энергетического щита',
                         ailment.replace('#', '12(8-12)')))
        self.assertEqual(es10.count('(8-12)'), 2)
        self.add('2026/11/11 20:12:00 1 a [INFO Client 1] Successfully allocated passive skill id: jewel_slot1969, name: Гнездо для самоцвета')
        with app.cond:
            app.poll_log()

        def answer(text, ts, lang='ru'):
            self.assertTrue(app.take_copy(text, ts=ts))
            cp = app.view(lang)['copy']
            t0 = time.time()
            while cp.get('pending') and time.time() - t0 < 120:
                time.sleep(0.05)
                cp = app.view(lang)['copy']
            return cp
        # прежняя копия: две строки без семейства, окно отвечает (страница — и по-английски)
        cp = answer(SAPPHIRE_ES, 290.0)
        self.assertEqual([bool(m.get('fam')) for m in app.copied['mods']], [True, True, False, False])
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('jewel:jewel_slot1969', 'insert', 'в пустое гнездо 1'))
        answer(SAPPHIRE_ES, 290.0, 'en')
        self.assertEqual(json.loads(app.view_json('en'))['copy']['answer']['why'], 'into empty socket 1')
        # копия 1.0: все четыре строки узнаны, «Вставить» — в пустое гнездо 1
        cp = answer(es10, 300.0)
        self.assertTrue(all(m.get('fam') for m in app.copied['mods']))
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('jewel:jewel_slot1969', 'insert', 'в пустое гнездо 1'))
        self.assertTrue(app.wear({'row': 'jewel:jewel_slot1969'}))
        v = app.view()
        bar = v['jewels']['tiles'][0]['item']['bar']
        self.assertEqual([(c['stat'], c['q']) for c in bar], [('es', 0.94), (None, 0), (None, 0), (None, 0)])
        self.assertIn('jewels/jewel_slot1969', app._worn_counted())
        # второй слабее, но меньше чем на 3%: «Не нужно · почти так же», вместо него — вставленный в гнезде 1
        cp = answer(SAPPHIRE_JUNK, 400.0)
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']), ('sell', 'почти так же'))
        self.assertEqual((row['craftLine']['answer'], row['craftLine']['why']), ('Не нужно', 'почти так же'))
        self.assertEqual((row['answer']['vs'][0]['name'], row['answer']['vs'][0]['place']), ('Проклятый хрусталь', 'гнездо 1'))

if __name__ == '__main__':
    unittest.main()
