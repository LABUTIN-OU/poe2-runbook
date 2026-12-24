# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Узлы деревьев, которых в этой версии игры нет (oldnodes): замена в версиях плана, счёт очков забега, запись из
редактора. На настоящих данных — «Несущая зиму (Shaper of Winter)» Ткача бурь, вошедшая в 1.0.1 в «Несущую бурю (Shaper of
Storms)». Запуск: python -X utf8 -m unittest planner.test_oldnodes"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ascendancy  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import oldnodes  # noqa: E402
import planlib  # noqa: E402
import buildplan  # noqa: E402
import treeplan  # noqa: E402

GEO = {'nodes': [['root', 0, 0, 5, 'Start'], ['a', 0, 0, 1, 'Small A'], ['b', 0, 0, 1, 'Small B'], ['new', 0, 0, 2, 'Joined']],
       'edges': [[0, 1], [0, 2], [1, 3], [2, 3]], 'ru': {'Joined': 'Соединённый'}}
CAT = {'rules': {'nodesBefore': {'old': 'new', 'here': 'a', 'lost': 'nowhere'}}}


class RuleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'tree.json'
            p.write_text(json.dumps(dict(GEO, nodes=GEO['nodes'] + [['here', 0, 0, 1, 'Still']])), encoding='utf-8')
            cls.geo = treeplan.load_geo(p)

    def up(self, nodes, cat=CAT, geo=None, key='ascendancy'):
        build = {'title': 'x', key: {'phases': [{'id': 'v', 'name': 'В', 'nodes': nodes}, {'id': 'w', 'nodes': [{'id': 'a'}]}]}}
        return build, oldnodes.upgrade(cat, build, lambda kind: geo or self.geo)

    def test_only_a_node_that_left_with_an_heir(self):
        """Узел ещё в дереве, замены в дереве нет, правила нет, данных дерева нет — заменять нечего."""
        self.assertEqual(oldnodes.table(CAT, self.geo), {'old': 'new'})
        self.assertEqual((oldnodes.gone(CAT, self.geo), oldnodes.gone(CAT, None), oldnodes.gone(None, self.geo)), (['old'], [], []))
        for nodes, cat in (([{'id': 'here'}], CAT), ([{'id': 'lost'}], CAT), ([{'id': 'a'}], CAT), ([{'id': 'old'}], {}),
                           ([{'id': 'old'}], None), ([{'id': 'old'}], {'rules': {'nodesBefore': 'нет'}})):
            build, got = self.up(nodes, cat)
            self.assertIs(got, build)
        for odd in (None, [], {'ascendancy': None}, {'ascendancy': {'phases': None}}, {'ascendancy': {'phases': [None, {'nodes': None}]}},
                    {'ascendancy': {'phases': [{'nodes': [None, 'old', {'id': ['old']}, {}]}]}}):
            self.assertIs(oldnodes.upgrade(CAT, odd, lambda kind: self.geo), odd)

    def test_the_heir_stands_in_its_place_once(self):
        """Замена — на месте прежнего узла, с названием и видом из данных игры; она в версии уже есть — раньше или позже —
        пишется один раз. Прочие узлы и другие версии не трогаются; одинаковые узлы, записанные автором, остаются: о них
        скажет проверка."""
        joined = {'id': 'new', 'name': 'Соединённый', 'kind': 'notable'}
        for key in oldnodes.SECTIONS:
            build, got = self.up([{'id': 'a'}, {'id': 'old', 'name': 'Прежний'}, {'id': 'b'}, {'id': 'b'}], key=key)
            self.assertEqual(got[key]['phases'][0]['nodes'], [{'id': 'a'}, joined, {'id': 'b'}, {'id': 'b'}])
            self.assertIs(got[key]['phases'][1], build[key]['phases'][1])
            self.assertEqual(build[key]['phases'][0]['nodes'][1]['id'], 'old')          # присланный план цел
        ids = lambda nodes: [n['id'] for n in self.up(nodes)[1]['ascendancy']['phases'][0]['nodes']]       # noqa: E731
        self.assertEqual(ids([{'id': 'a'}, {'id': 'new'}, {'id': 'b'}, {'id': 'old'}]), ['a', 'new', 'b'])
        self.assertEqual(ids([{'id': 'b'}, {'id': 'old'}, {'id': 'a'}, {'id': 'new'}]), ['b', 'new', 'a'])


REAL = gamedata.load(HERE.parent / 'catalog' / 'data')
FILES = {k: HERE / 'static' / ('%s.json' % k) for k in oldnodes.SECTIONS}
WINTER, STORMS = 'AscendancySorceress1Notable8', 'AscendancySorceress1Notable6'
BLIZZARD = ['AscendancySorceress1Small7', 'AscendancySorceress1Notable7', 'AscendancySorceress1Small8', WINTER]
THUNDER = ['AscendancySorceress1Small5', 'AscendancySorceress1Notable5', 'AscendancySorceress1Small6', STORMS]


@unittest.skipUnless(REAL and (REAL.get('rules') or {}).get('nodesBefore') and all(p.is_file() for p in FILES.values()),
                     'каталог данных игры без правила nodesBefore или деревья не собраны')
class RealTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geo = {k: treeplan.load_geo(p) for k, p in FILES.items()}

    def test_the_rule_names_nodes_of_this_game(self):
        """Прежнего узла нет ни в одном дереве, замена есть ровно в одном."""
        for old, new in REAL['rules']['nodesBefore'].items():
            self.assertFalse([k for k, g in self.geo.items() if old in g['kind']], old)
            self.assertEqual(len([k for k, g in self.geo.items() if new in g['kind']]), 1, new)
        self.assertIn(WINTER, REAL['rules']['nodesBefore'])

    def test_old_paths_can_be_walked_in_the_game(self):
        """Дорога к прежнему узлу — от «Обильного снегопада», обе дороги в любом порядке: версия с заменой проходится."""
        one = treeplan.one_tree(self.geo['ascendancy'], 'Stormweaver')
        for path, want in ((BLIZZARD, BLIZZARD[:3] + [STORMS]), (THUNDER + BLIZZARD, THUNDER + BLIZZARD[:3]),
                           (BLIZZARD + THUNDER, BLIZZARD[:3] + [STORMS] + THUNDER[:3])):
            build = {'ascendancy': {'phases': [{'id': 'v', 'name': 'В', 'nodes': [{'id': i} for i in path]}]}}
            nodes = oldnodes.upgrade(REAL, build, self.geo.get)['ascendancy']['phases'][0]['nodes']
            problems = []
            self.assertEqual([n['id'] for n in treeplan._nodes('v', nodes, one, problems) or ()], want)
            self.assertEqual(problems, [])
            was = []
            self.assertIsNone(treeplan._nodes('v', build['ascendancy']['phases'][0]['nodes'], one, was))
            self.assertIn(WINTER, was[0])                  # без замены версию не записать

    def test_the_run_gives_the_point_back(self):
        """Лог помнит, что герой взял «Несущую зиму», а что игра её сняла — не пишет: взятой она не считается, её очко
        свободно, «лишним» узлом не названа; по плану брать «Несущую бурю»."""
        raw = {'steps': [{'id': 's%d' % i, 'zone': z, 'name': z} for i, z in enumerate(('G1_1', 'G1_2', 'G1_4'))],
               'hero': {'class': 'Sorceress', 'ascendancy': 'Stormweaver'}, 'goals': [],
               'stages': [{'id': 'start', 'name': 'Старт', 'ascendancy': 'v'}],
               'ascendancy': {'phases': [{'id': 'v', 'name': 'В', 'nodes': [{'id': i} for i in BLIZZARD]}]}}
        raw = ascendancy.mark(oldnodes.upgrade(REAL, raw, self.geo.get), self.geo['ascendancy'], REAL)
        self.assertEqual(raw['ascGone'], sorted(REAL['rules']['nodesBefore']))
        plan, _problems = core.norm_plan(raw, REAL)
        run = core.Run('r', 100)
        take = lambda i, nid, op='take': {'type': 'passive', 'op': op, 'id': nid, 'name': nid, 'ts': 300 + i}       # noqa: E731
        run.events = [{'type': 'zone', 'ts': 200, 'code': 'G1_1', 'level': 1, 'name': 'G1_1', 'seed': 1},
                      {'type': 'ascend', 'n': 2, 'ts': 250}] + [take(i, nid) for i, nid in enumerate(BLIZZARD)]
        a = core.derive(plan, run, 1000)['ascendancy']
        self.assertEqual((a['points'], a['free'], a['have'], a['next'], a['extra']), (4, 1, BLIZZARD[:3], [STORMS], []))
        # игрок потратил очко заново — строка лога о замене; снятие прежнего узла, записанное раньше, ничего не ломает
        run.events += [take(8, WINTER, 'drop'), take(9, STORMS)]
        a = core.derive(plan, run, 1000)['ascendancy']
        self.assertEqual((a['free'], a['have'], a['next'], a['extra']), (0, BLIZZARD[:3] + [STORMS], [], []))
        # план своей таблицы не подсунет
        self.assertEqual(ascendancy.mark(dict(raw, ascGone=['x']), self.geo['ascendancy'], REAL)['ascGone'], raw['ascGone'])
        self.assertEqual([core.norm_plan(dict(raw, ascGone=x), REAL)[0]['ascGone'] for x in (None, 'x', [1, 'x'])], [[], [], ['x']])

    def test_the_program_reads_and_saves_an_old_plan(self):
        """План из частей с прежним узлом: программа и редактор видят замену, файл прежний, пока автор не запишет дерево; та
        же версия, присланная страницей обратно, записывается."""
        import server
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'Client.txt').write_text('', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps({'id': 'r', 'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}]},
                                                    ensure_ascii=False), encoding='utf-8')
        asc = {'phases': [{'id': 'v', 'name': 'В', 'nodes': [{'id': i, 'name': i} for i in BLIZZARD]}]}
        text = buildplan.render_sections(planlib.empty_build('проба', 'r'), {
            'hero': {'class': 'Sorceress', 'ascendancy': 'Stormweaver'}, 'goals': [],
            'stages': [{'id': 'start', 'name': 'Старт', 'ascendancy': 'v', 'attrs': [], 'stats': {'order': [], 'sum': ['life'], 'tie': []}}]})
        build = root / 'build.json'
        build.write_text(treeplan.splice(text, asc, 'ascendancy'), encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with app.cond:
            app.load_plan()
        want = BLIZZARD[:3] + [STORMS]
        ids = lambda sec: [n['id'] for n in sec['phases'][0]['nodes']]                   # noqa: E731
        self.assertEqual((app.plan_error, ids(app.plan['ascendancy']), ids(app.plan_parts()['build']['ascendancy'])), (None, want, want))
        self.assertIn(WINTER, build.read_text(encoding='utf-8'))
        page = app.build_view()['treePlan']['ascendancy']
        self.assertEqual([n['id'] for n in page['versions'][0]['nodes']], want)
        with app.cond:
            ok, problems = app.save_build({'ascendancy': {'versions': page['versions']}})
        self.assertEqual((ok, problems), (True, []))
        saved = json.loads(build.read_text(encoding='utf-8'))['ascendancy']['phases'][0]['nodes']
        self.assertEqual([n['id'] for n in saved], want)
        self.assertEqual((saved[3]['name'], saved[3]['kind']), (self.geo['ascendancy']['name'][STORMS], 'notable'))


if __name__ == '__main__':
    unittest.main()
