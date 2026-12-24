# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки planner/treegeo.py: связи узлов из выгрузки дерева GGG — и прежнего вида (список edges), и вида 1.0 (связи
записаны у узлов: out и connections), и защита от дерева без связей.

    python -X utf8 -m unittest planner.test_treegeo

11.12.2026 выгрузка GGG для 1.0 пришла без списка edges: файл дерева программы собрался без единой связи (на карте нет
линий, старт класса и путь не проверить), а установка данных прошла молча. Проверки ниже — чтобы так больше не вышло.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'catalog'))
import refresh  # noqa: E402
import treegeo  # noqa: E402
import treeplan  # noqa: E402

# три узла дерева и связь по дуге — как их пишет выгрузка 1.0: у узла out (куда ведёт связь) и connections (дуга)
NEW = {'tree': 'Default', 'classes': [{'name': 'Witch', 'base_str': 7, 'base_dex': 7, 'base_int': 15}], 'nodes': {
    '10': {'id': 'witch595', 'skill': 10, 'name': 'WITCH', 'x': 0, 'y': 0, 'classStartIndex': 0,
           'out': ['20', '30'], 'in': [], 'connections': [{'to': '30', 'orbit': 3, 'orbitX': 55.4, 'orbitY': -10.6}]},
    '20': {'id': 'spells18', 'skill': 20, 'name': 'Spell Damage', 'x': 100, 'y': 0, 'out': [], 'in': ['10']},
    '30': {'id': 'energy_shield15', 'skill': 30, 'name': 'Energy Shield', 'x': 0, 'y': 100, 'out': [], 'in': ['10'],
           'connections': [{'to': '20', 'orbit': 0}]}}}


def old_shape(data):
    """Те же данные в прежнем виде выгрузки: связи — списком edges."""
    out = copy.deepcopy(data)
    out['edges'] = treegeo.ggg_edges(data)
    for n in out['nodes'].values():
        n.pop('connections', None)
    return out


class EdgesTest(unittest.TestCase):
    def test_links_of_the_new_export_come_from_the_nodes(self):
        """Вид 1.0: связь — из out узла, дуга — из его connections; связь, названная только в connections, тоже связь."""
        self.assertEqual(treegeo.ggg_edges(NEW), [
            {'from': '10', 'to': '20'}, {'from': '10', 'to': '30', 'orbit': 3, 'orbitX': 55.4, 'orbitY': -10.6},
            {'from': '30', 'to': '20', 'orbit': 0}])
        geo = treegeo.build(copy.deepcopy(NEW))
        ids = [n[0] for n in geo['nodes']]
        named = sorted(tuple(sorted((ids[e[0]], ids[e[1]]))) + tuple(e[2:]) for e in geo['edges'])
        self.assertEqual(named, [('energy_shield15', 'spells18'), ('energy_shield15', 'witch595', 55, -11),
                                 ('spells18', 'witch595')])
        self.assertEqual(geo['starts'], {'witch595': [7, 7, 15]})

    def test_quest_rewards_are_not_nodes(self):
        """С 1.0.1 выгрузка GGG называет узлами награды заданий (isFree, без значка и связей, с местом у стартов классов): на
        карту, в строки и числа узлов они не идут. Узел восхождения без цены (тоже isFree) остаётся."""
        data = copy.deepcopy(NEW)
        data['nodes'].update({
            '55625': {'id': 'QuestFlagRewardPassiveGemcrustSkullUsed', 'skill': 55625, 'name': 'Gemcrust Skull', 'icon': '',
                      'isFree': True, 'stats': ['+40 to [Spirit|Spirit]'], 'x': 50, 'y': 50, 'out': [], 'in': []},
            '8415': {'id': 'AscendancyWitch2Free', 'skill': 8415, 'name': 'Sanguimancy', 'ascendancyId': 'Witch2', 'isFree': True,
                     'stats': ['Grants Skill: Life Remnants'], 'x': 900, 'y': 900, 'out': [], 'in': []}})
        self.assertEqual(treegeo.build(copy.deepcopy(data)), treegeo.build(copy.deepcopy(NEW)))
        self.assertEqual(treegeo.stats(data), {'AscendancyWitch2Free': ['Grants Skill: Life Remnants']})

    def test_the_old_export_reads_as_before(self):
        """Прежний вид: список edges берётся как есть — геометрия та же, что из вида 1.0."""
        old = old_shape(NEW)
        self.assertIs(treegeo.ggg_edges(old), old['edges'])
        self.assertEqual(treegeo.build(copy.deepcopy(old)), treegeo.build(copy.deepcopy(NEW)))

    def test_a_tree_without_links_is_refused(self):
        """Установка данных не берёт дерево, у которого связи не прочитаны (catalog/refresh.py, check_tree)."""
        big = {'tree': 'Default', 'classes': [], 'groups': {}, 'nodes': {
            str(i): {'id': 'n%d' % i, 'name': 'N', 'x': i, 'y': 0, 'out': [str(i + 1)] if i < 1499 else [], 'in': []}
            for i in range(1500)}}
        ok = [x for x in refresh.check_tree(big) if 'связ' in x]
        self.assertEqual(ok, [])
        bare = copy.deepcopy(big)
        for n in bare['nodes'].values():
            n['out'] = []
        found = [x for x in refresh.check_tree(bare) if 'связ' in x]
        self.assertEqual(found, ['дерево: связей между узлами 0 при 1500 узлах — выгрузка другого вида, связи не прочитаны'])


class InstalledTreeTest(unittest.TestCase):
    """Файлы дерева, с которыми идёт программа (planner/static): связи на месте."""

    def test_the_tree_of_the_program_has_its_links(self):
        path = HERE / 'static' / 'tree.json'
        if not path.is_file():
            self.skipTest('нет planner/static/tree.json')
        raw = json.loads(path.read_text(encoding='utf-8'))
        self.assertGreater(len(raw['nodes']), 1000)
        self.assertGreater(len(raw['edges']), len(raw['nodes']))               # связей больше, чем узлов (у 1.0 — 5181 на 4481)
        geo = treeplan.load_geo(path)
        hidden = set(raw.get('hidden') or [])
        alone = [nid for nid, near in geo['near'].items() if not near and nid not in hidden]
        self.assertEqual(alone, [])                                             # без связей — только скрытые узлы
        for start in geo['starts']:
            self.assertTrue(geo['near'].get(start), start)                      # от старта класса есть куда шагнуть

    def test_the_ascendancy_trees_have_their_links(self):
        path = HERE / 'static' / 'ascendancy.json'
        if not path.is_file():
            self.skipTest('нет planner/static/ascendancy.json')
        raw = json.loads(path.read_text(encoding='utf-8'))
        self.assertGreater(len(raw['edges']), len(raw['nodes']) * 0.8)
        linked = {i for e in raw['edges'] for i in e[:2]}
        self.assertEqual([n[0] for i, n in enumerate(raw['nodes']) if i not in linked], [])


if __name__ == '__main__':
    unittest.main()
