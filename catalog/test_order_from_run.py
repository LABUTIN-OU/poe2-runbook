# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки catalog/order_from_run.py: порядок шагов акта — по первому прохождению (файл забега).

    python -X utf8 -m unittest catalog.test_order_from_run
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'planner'))
import insert_acts  # noqa: E402
import order_from_run as ofr  # noqa: E402
import planlib  # noqa: E402

AREAS = {'G4_1': {}, 'G5_town': {'town': True, 'waypoint': True}, 'G5_1': {'waypoint': True, 'links': ['G5_town']},
         'G5_2': {'waypoint': True, 'links': ['G5_1']}, 'G5_3': {'links': ['G5_2']}, 'G5_4': {'waypoint': True, 'links': ['G5_1']},
         'G5_9': {'links': ['G5_4']}, 'G2_13': {}, 'G_Endgame_Town': {'town': True, 'waypoint': True}}
ROUTE = {'steps': [{'id': 's4', 'zone': 'G4_1', 'name': 'S4'},
                   {'id': 'a', 'zone': 'G5_1', 'name': 'A', 'touch': [{'zone': 'G5_2'}]},
                   {'id': 'b', 'zone': 'G5_2', 'name': 'B'}, {'id': 'ev', 'event': 'ascend3', 'name': 'Ev'},
                   {'id': 'c', 'zone': 'G5_3', 'name': 'C'}, {'id': 'd', 'zone': 'G5_4', 'name': 'D'},
                   {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'M'}], 'goals': []}


def events(*visits):
    return [{'type': 'zone', 'ts': ts, 'code': code, 'level': 1} for ts, code in visits]


class OrderTest(unittest.TestCase):
    def test_steps_follow_the_first_entry(self):
        """Шаг встаёт по первому входу в его зону; шаг события и шаг в зоне без входа — за шагом перед ними; в отчёте —
        время входа, шаги и зоны без входа, повторные входы (город не в счёт) и откуда; точки перехода новым соседям."""
        run = events((100, 'G4_1'), (200, 'G5_town'), (300, 'G5_1'), (350, 'G5_town'), (400, 'G5_4'), (500, 'G5_2'),
                     (600, 'G5_4'), (700, 'G_Endgame_Town'))
        res = ofr.reorder(ROUTE, ofr.zone_visits(run), {5}, AREAS)
        self.assertEqual([s['id'] for s in res['steps']], ['s4', 'a', 'd', 'b', 'ev', 'c', 'maps'])
        act = res['report'][0]
        self.assertEqual((act['start'], act['moved']), (200, True))
        self.assertEqual([(sid, ts, kind) for sid, _, _, ts, kind in act['steps']],
                         [('a', 300, 'zone'), ('d', 400, 'zone'), ('b', 500, 'zone'), ('ev', None, 'event'),
                          ('c', None, 'zone')])
        self.assertEqual((act['unvisited'], act['zonesUnvisited']), (['c'], ['G5_3', 'G5_9']))
        self.assertEqual(act['repeats'], {'G5_4': [(400, 'G5_town'), (600, 'G5_2')]})
        # точка перехода — только к соседней зоне (связи): G5_4 соседствует с G5_1; G5_2 от G5_4 не достать
        self.assertEqual(act['touched'], [('a', 'G5_4')])
        self.assertIn(('a', 'G5_2'), act['check'])            # прежняя точка шага a называет уже не следующую зону
        self.assertNotIn('touch', ROUTE['steps'][5])            # маршрут, который передали, не меняется
        text = '\n'.join(ofr.report_lines(res['report'], {'G5_4': 'Четвёртая'}))
        self.assertIn('Повторные входы: G5_4 «Четвёртая» — 2:', text)
        self.assertIn('из G5_2', text)
        self.assertIn('Зоны акта, куда герой не входил: G5_3 «G5_3», G5_9 «G5_9»', text)

    def test_return_step_by_its_entry_in_this_act(self):
        """Шаг-возврат в зону прежнего акта встаёт по входу в этом акте, а не по входу, что был раньше."""
        route = {'steps': [{'id': 's4', 'zone': 'G4_1', 'name': 'S4'}, {'id': 'a', 'zone': 'G5_1', 'name': 'A'},
                           {'id': 'r', 'zone': 'G2_13', 'name': 'R'}, {'id': 'b', 'zone': 'G5_2', 'name': 'B'}],
                 'goals': []}
        run = events((50, 'G2_13'), (100, 'G4_1'), (200, 'G5_1'), (300, 'G5_2'), (400, 'G2_13'))
        res = ofr.reorder(route, ofr.zone_visits(run), {5}, AREAS)
        self.assertEqual([s['id'] for s in res['steps']], ['s4', 'a', 'b', 'r'])

    def test_act_not_entered_or_absent(self):
        res = ofr.reorder(ROUTE, ofr.zone_visits(events((100, 'G4_1'))), {5, 6}, AREAS)
        self.assertEqual([a.get('missing') for a in res['report']], ['герой в акт не входил', 'шагов акта в маршруте нет'])
        self.assertEqual(res['steps'], ROUTE['steps'])


@unittest.skipUnless((ROOT / 'catalog' / 'data' / 'current.txt').is_file(), 'нет каталога данных игры')
class RealTemplateTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / 'knowledge' / planlib.TEMPLATE).read_bytes().decode('utf-8-sig')
        self.tpl = json.loads(self.text)
        ranks = insert_acts.section_ranks(self.tpl['steps'])
        self.act1 = [s for s, r in zip(self.tpl['steps'], ranks) if r == 1]
        # два шага акта 1 подряд, которые встают по первому входу (не город, не повторный заход, не событие)
        kind = ofr.order_block(self.act1, [], 0)[2]
        self.pair = next(k for k in range(len(self.act1) - 1)
                         if kind[self.act1[k]['id']] == kind[self.act1[k + 1]['id']] == 'zone')

    def run_file(self, tmp, swap):
        steps = list(self.act1)
        if swap:
            k = self.pair
            steps[k], steps[k + 1] = steps[k + 1], steps[k]
        visits = [(1000 + 10 * n, s['zone']) for n, s in enumerate(steps) if s.get('zone')]
        path = Path(tmp) / 'run.json'
        path.write_text(json.dumps({'id': 'trial', 'events': events(*visits)}), encoding='utf-8')
        return path

    def test_template_order_from_a_run(self):
        """Забег в порядке шаблона — менять нечего; два шага в другом порядке — черновик шаблона с ними наоборот,
        маршрут проходит проверку программы, сам шаблон не тронут."""
        with tempfile.TemporaryDirectory() as tmp:
            same = ofr.main(['--run', str(self.run_file(tmp, False)), '--acts', '1', '--out', str(Path(tmp) / 'same')])
            self.assertEqual(same, 0)
            self.assertFalse((Path(tmp) / 'same').exists())
            code = ofr.main(['--run', str(self.run_file(tmp, True)), '--acts', '1', '--out', str(Path(tmp) / 'out')])
            self.assertEqual(code, 0)
            got = json.loads((Path(tmp) / 'out' / planlib.TEMPLATE).read_text(encoding='utf-8-sig'))
            ids = [s['id'] for s in got['steps']]
            a, b = self.act1[self.pair]['id'], self.act1[self.pair + 1]['id']
            self.assertEqual(ids.index(b) + 1, ids.index(a))
            self.assertEqual(sorted(ids), sorted(s['id'] for s in self.tpl['steps']))
            self.assertEqual((ROOT / 'knowledge' / planlib.TEMPLATE).read_bytes().decode('utf-8-sig'), self.text)

    def test_own_plan_through_the_program(self):
        """Свой план — тем же путём, что сохранение в редакторе: программа принимает маршрут, план не тронут без --write."""
        with tempfile.TemporaryDirectory() as tmp:
            pid = planlib.create(Path(tmp) / 'plans', 'Проба', self.text,
                                 planlib.empty_build('Проба', self.tpl.get('id')), planlib.TEMPLATE_GROUPS,
                                 {'template': 'campaign'})
            folder = Path(tmp) / 'plans' / pid
            before = (folder / 'route.json').read_bytes()
            code = ofr.main(['--run', str(self.run_file(tmp, True)), '--acts', '1', '--plan', str(folder),
                             '--out', str(Path(tmp) / 'out')])
            self.assertEqual(code, 0)
            got = [s['id'] for s in json.loads((Path(tmp) / 'out' / 'route.json').read_text(encoding='utf-8'))['steps']]
            a, b = self.act1[self.pair]['id'], self.act1[self.pair + 1]['id']
            self.assertEqual(got.index(b) + 1, got.index(a))
            self.assertEqual((folder / 'route.json').read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
