# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Узлы дерева, которые у класса или вознесения героя в игре другие (замены, treegeo.swaps): данные дерева, выбор
замен по герою плана (treeplan.face), страница «Игра» и расчёт.
Запуск: python -m unittest planner.test_faces"""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_wearcheck  # noqa: E402
import treegeo  # noqa: E402
import treeplan  # noqa: E402
STATIC = Path(HERE) / 'static'

# Выгрузка GGG в миниатюре: у ведьмы узел дерева 10 (spells18) — замена 20, у её вознесения Witch3b узел 11 — замена
# 21; пара 99 — без узла в данных; у чародейки замен нет (пустой список, как в выгрузке).
DATA = {
    'nodes': {
        '10': {'id': 'spells18', 'name': 'Spell Damage', 'stats': ['10% increased [Spell] Damage'], 'x': 0, 'y': 0},
        '11': {'id': 'AscendancyWitch3Small3', 'name': 'Mana', 'stats': ['4% increased maximum Mana'], 'x': 5, 'y': 5,
               'ascendancyId': 'Witch3'},
        '12': {'id': 'witch_start', 'name': 'WITCH', 'x': 1, 'y': 1, 'classStartIndex': [1, 2]}},
    'skillOverrides': {
        '20': {'id': 'spell_and_minion_damage1', 'name': 'Spell and Minion Damage',
               'stats': ['10% increased [Spell] Damage', '[Minion|Minions] deal 10% increased Damage']},
        '21': {'id': 'AscendancyAltWitch3Small3', 'name': 'Minion Duration', 'stats': ['15% increased Minion Duration']},
        '22': {'id': 'generic_attribute_strength', 'name': 'Strength', 'stats': ['+5 to [Strength]']}},
    'classes': [
        {'name': 'Marauder', 'base_str': 15, 'base_dex': 7, 'base_int': 7, 'ascendancies': []},
        {'name': 'Witch', 'base_str': 7, 'base_dex': 7, 'base_int': 15, 'overridePairs': {'10': 20, '99': 20},
         'ascendancies': [{'id': 'Witch3', 'name': 'Lich', 'overridePairs': []},
                          {'id': 'Witch3b', 'name': 'Abyssal Lich', 'overridePairs': {'11': 21}}]},
        {'name': 'Sorceress', 'base_str': 7, 'base_dex': 7, 'base_int': 15, 'overridePairs': [],
         'ascendancies': [{'id': 'Sorceress3', 'name': 'Disciple of Varashta', 'overridePairs': []}]}],
    'edges': []}


class DataTest(unittest.TestCase):
    """treegeo: замены классов и вознесений — в tree.json, что дают замены — под их id в файлах строк и чисел."""

    def test_swaps_of_classes_and_ascendancies_go_to_the_tree_file(self):
        geo = treegeo.build(copy.deepcopy(DATA))
        cls = {c['id']: c for c in geo['classes']}
        self.assertEqual(cls['Witch']['swap'], {'spells18': 'spell_and_minion_damage1'})     # пара без узла не идёт
        self.assertNotIn('swap', cls['Sorceress'])
        self.assertEqual([a.get('swap') for a in cls['Witch']['ascendancies']],
                         [None, {'AscendancyWitch3Small3': 'AscendancyAltWitch3Small3'}])
        self.assertEqual(geo['faces'], {'AscendancyAltWitch3Small3': 'Minion Duration',
                                        'spell_and_minion_damage1': 'Spell and Minion Damage'})

    def test_lines_of_a_swap_stay_under_its_own_id(self):
        stats = treegeo.stats(copy.deepcopy(DATA))
        self.assertEqual(stats['spells18'], ['10% increased Spell Damage'])
        self.assertEqual(stats['spell_and_minion_damage1'], ['10% increased Spell Damage', 'Minions deal 10% increased Damage'])
        self.assertEqual(stats['AscendancyAltWitch3Small3'], ['15% increased Minion Duration'])


class FaceTest(unittest.TestCase):
    """treeplan.face — замены героя по классу и вознесению; treeplan.faced — данные узлов для него."""
    GEO = {'classes': {'Witch': {'swap': {'a': 'a2'}, 'ascendancies': [
        {'id': 'Witch3', 'name': 'Lich'}, {'id': 'Witch3b', 'name': 'Abyssal Lich', 'swap': {'b': 'b2'}}]},
        'Sorceress': {'ascendancies': [{'id': 'Sorceress3', 'name': 'Disciple of Varashta'}]}}}

    def test_swaps_of_the_class_and_of_its_ascendancy(self):
        self.assertEqual(treeplan.face(self.GEO, {'class': 'Witch'}), {'a': 'a2'})
        self.assertEqual(treeplan.face(self.GEO, {'class': 'Witch', 'ascendancy': 'Lich'}), {'a': 'a2'})
        self.assertEqual(treeplan.face(self.GEO, {'class': 'Witch', 'ascendancy': 'Abyssal Lich'}), {'a': 'a2', 'b': 'b2'})
        for hero in ({'class': 'Sorceress', 'ascendancy': 'Disciple of Varashta'}, {}, None, {'class': 'Druid'},
                     {'ascendancy': 'Abyssal Lich'}):
            self.assertEqual(treeplan.face(self.GEO, hero), {}, hero)

    def test_node_data_for_the_hero(self):
        data = {'a': ['A'], 'a2': ['A2'], 'b': ['B'], 'c': ['C']}
        self.assertIs(treeplan.faced(data, {}), data)
        got = treeplan.faced(data, {'a': 'a2', 'c': 'none'})
        self.assertEqual(dict(got), {'a': ['A2'], 'a2': ['A2'], 'b': ['B']})     # у замены без данных — ничего
        self.assertEqual(got.face, {'a': 'a2', 'c': 'none'})
        self.assertEqual(data, {'a': ['A'], 'a2': ['A2'], 'b': ['B'], 'c': ['C']})   # данные файла не тронуты


class RealTreeTest(unittest.TestCase):
    """Настоящие файлы дерева (planner/static, их собирает treegeo.py из выгрузки GGG)."""

    @classmethod
    def setUpClass(cls):
        cls.geo = treeplan.load_geo(STATIC / 'tree.json')
        cls.lines = json.loads((STATIC / 'treestats.json').read_text(encoding='utf-8'))
        cls.values = json.loads((STATIC / 'treevalues.json').read_text(encoding='utf-8'))
        cls.ru = json.loads((STATIC / 'treestats.ru.json').read_text(encoding='utf-8'))

    def test_witch_has_her_own_nodes_by_the_start(self):
        face = treeplan.face(self.geo, {'class': 'Witch', 'ascendancy': 'Lich'})
        self.assertEqual(len(face), 23)
        self.assertEqual(face['witch_sorceress_notable1'], 'witch_notable1')
        self.assertEqual(self.geo['faces']['witch_notable1'], 'Raw Destruction')
        self.assertEqual(treeplan.face(self.geo, {'class': 'Sorceress', 'ascendancy': 'Disciple of Varashta'}), {})
        # «Сила стихий» у чародейки даёт сопротивления; у ведьмы на её месте «Власть мёртвых» — урон приспешников
        self.assertIn('+3% to all Elemental Resistances', self.lines['cold34'])
        lines, values = treeplan.faced(self.lines, face), treeplan.faced(self.values, face)
        self.assertEqual(lines['cold34'], ['Minions deal 20% increased Damage', 'Minions have 4% increased Attack and Cast Speed'])
        self.assertNotIn(['base_resist_all_elements_%', 3], values['cold34'])
        self.assertEqual(self.ru['witch_notable1'][1], 'Приспешники имеют 16% увеличение урона')

    def test_every_swap_has_a_name_lines_and_a_known_node(self):
        for cls in self.geo['classes'].values():
            for swap in [cls.get('swap')] + [a.get('swap') for a in cls.get('ascendancies') or ()]:
                for base, sub in (swap or {}).items():
                    self.assertTrue(self.geo['faces'].get(sub), sub)
                    self.assertTrue(self.lines.get(sub), sub)
                    self.assertTrue(self.ru.get(sub), sub)
                    self.assertTrue(base in self.geo['kind'] or base.startswith('Ascendancy'), base)


class ServerTest(unittest.TestCase):
    """Герой плана — ведьма: узел, который лог зовёт как у чародейки («Урон чарами», spells18), на странице «Игра»
    назван, расписан и посчитан своей заменой («Урон от чар и приспешников»)."""

    def make(self, hero):
        import server
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'Client.txt').write_text(test_wearcheck.LOG, encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}),
                                        encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(test_wearcheck.ROUTE, ensure_ascii=False), encoding='utf-8')
        build = dict(test_wearcheck.BUILD, hero=hero) if hero else test_wearcheck.BUILD
        (root / 'build.json').write_text(json.dumps(build, ensure_ascii=False), encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        return app

    def test_witch_sees_her_own_node(self):
        app = self.make({'class': 'Witch'})
        v = app.view()
        self.assertEqual(v['tree']['face'].get('spells18'), 'spell_and_minion_damage1')
        names = {n['id']: n['name'] for n in v['tree']['plan']}
        self.assertEqual(names['spells18'], 'Урон от чар и приспешников')
        self.assertIn('Minions deal 10% increased Damage', app.tree_lines()['spells18'])
        self.assertIn(['minion_damage_+%', 10], app.tree_values()['spells18'])

    def test_sorceress_and_a_plan_without_class_see_the_common_tree(self):
        for hero in ({'class': 'Sorceress'}, None):
            app = self.make(hero)
            v = app.view()
            self.assertEqual(v['tree']['face'], {}, hero)
            names = {n['id']: n['name'] for n in v['tree']['plan']}
            self.assertEqual(names['spells18'], 'Урон чарами', hero)
            self.assertEqual(app.tree_lines()['spells18'], ['10% increased Spell Damage'], hero)


if __name__ == '__main__':
    unittest.main()
