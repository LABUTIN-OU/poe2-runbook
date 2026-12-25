# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Узлы деревьев, которых в этой версии игры нет (oldnodes): замена в версиях плана, счёт очков забега, запись из
редактора; узлы, которых герой не возьмёт (real), — в игре их нет, или они другого восхождения. На настоящих данных — «Несущая зиму (Shaper of Winter)» Ткача бурь, вошедшая в 1.0.1 в «Несущую бурю (Shaper of
Storms)». Запуск: python -X utf8 -m unittest planner.test_oldnodes"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ascendancy  # noqa: E402
import buildcheck  # noqa: E402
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


    def test_the_plan_goes_on_without_nodes_that_are_not_in_the_game(self):
        """Узла в дереве нет — версия без него, порядок остальных прежний; сколько убрано, помнит lost, а lost из файла не в счёт.
        Нечего убирать или данных дерева нет — тот же план; присланный план цел."""
        real = lambda build, geo=self.geo: oldnodes.real(build, lambda kind: geo)       # noqa: E731
        phase = lambda **ph: {'title': 'x', 'atlas': {'phases': [dict({'id': 'v', 'name': 'В'}, **ph), {'id': 'w', 'nodes': [{'id': 'a'}]}]}}   # noqa: E731
        for key in ('tree', 'atlas'):
            build = {key: phase(nodes=[{'id': 'b'}, {'id': 'x1'}, {'id': 'a'}, {'id': 'x2'}, {'id': 'x2'}])['atlas']}
            got = real(build)[key]['phases']
            self.assertEqual((got[0]['nodes'], got[0]['lost']), ([{'id': 'b'}, {'id': 'a'}], {'alien': 0, 'gone': 2}))
            self.assertIs(got[1], build[key]['phases'][1])
            self.assertEqual(len(build[key]['phases'][0]['nodes']), 5)
        self.assertEqual(real(phase(nodes=[{'id': 'a'}], lost={'gone': 7}))['atlas']['phases'][0], {'id': 'v', 'name': 'В', 'nodes': [{'id': 'a'}]})
        for same, geo in ((phase(nodes=[{'id': 'a'}]), self.geo), (phase(nodes=[{'id': 'x1'}]), None), (phase(nodes=None), self.geo),
                          (phase(nodes=[None, 'x1', {'id': ['x1']}, {}]), self.geo), ({'atlas': {'phases': [None]}}, self.geo),
                          ({'atlas': None}, self.geo), (None, self.geo), ([], self.geo)):
            self.assertIs(real(same, geo), same)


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

    def test_nodes_of_another_ascendancy(self):
        """Герой возьмёт узлы только своего восхождения: чужие сосчитаны отдельно от тех, которых в игре нет. Восхождение не названо или
        его в данных нет — судить не о чем."""
        nodes = [{'id': i} for i in THUNDER + ['AscendancyWitch3Small9', 'NoSuchNode']]
        plan = lambda **hero: {'hero': hero, 'ascendancy': {'phases': [{'id': 'v', 'name': 'В', 'nodes': nodes}]}}      # noqa: E731
        got = oldnodes.real(plan(ascendancy='Stormweaver'), self.geo.get)['ascendancy']['phases'][0]
        self.assertEqual(([n['id'] for n in got['nodes']], got['lost']), (THUNDER, {'alien': 1, 'gone': 1}))
        got = oldnodes.real(plan(ascendancy='Lich'), self.geo.get)['ascendancy']['phases'][0]
        self.assertEqual(([n['id'] for n in got['nodes']], got['lost']), (['AscendancyWitch3Small9'], {'alien': 4, 'gone': 1}))
        for hero in ({}, {'ascendancy': ''}, {'ascendancy': 'Nobody'}, {'ascendancy': None}):
            same = plan(**hero)
            self.assertIs(oldnodes.real(same, self.geo.get), same)
        same = dict(plan(), hero='Stormweaver')
        self.assertIs(oldnodes.real(same, self.geo.get), same)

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

    def app(self, hero, goals=(), catalog=None, **trees):
        """Программа с планом из частей: герой hero, цели goals, деревья trees — {раздел: [узлы]}, у каждого одна версия «В» первого
        этапа; catalog — папка каталога игры. Возвращает (программа, файл билда)."""
        import server
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'Client.txt').write_text('', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps({'id': 'r', 'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}]},
                                                    ensure_ascii=False), encoding='utf-8')
        text = buildplan.render_sections(planlib.empty_build('проба', 'r'), {
            'hero': hero, 'goals': list(goals),
            'stages': [dict({'id': 'start', 'name': 'Старт', 'attrs': [], 'stats': {'order': [], 'sum': ['life'], 'tie': []}},
                            **{key: 'v' for key in trees})]})
        for key, nodes in trees.items():
            text = treeplan.splice(text, {'phases': [{'id': 'v', 'name': 'В', 'nodes': [{'id': i, 'name': i} for i in nodes]}]}, key)
        build = root / 'build.json'
        build.write_text(text, encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', catalog_dir=catalog, backup_dir=root / 'backup')
        with app.cond:
            app.load_plan()
        return app, build

    def test_the_program_reads_and_saves_an_old_plan(self):
        """План из частей с прежним узлом: программа и редактор видят замену, файл прежний, пока автор не запишет дерево; та
        же версия, присланная страницей обратно, записывается."""
        app, build = self.app({'class': 'Sorceress', 'ascendancy': 'Stormweaver'}, ascendancy=BLIZZARD)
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

    def test_the_program_drops_what_the_hero_cannot_take(self):
        """Узел, которого в игре нет, и узлы другого восхождения: «Игра» идёт без них, проверка билда говорит о каждом дереве, редактор
        получает версию, как она записана (сказать, сколько их, и убрать), файл прежний."""
        two = lambda key: [n for n in list(self.geo[key]['kind'])[:2]]      # noqa: E731
        trees = {'tree': two('tree') + ['NoSuchNode'], 'atlas': ['NoSuchNode'] + two('atlas'), 'ascendancy': THUNDER + ['NoSuchNode']}
        app, build = self.app({'class': 'Sorceress', 'ascendancy': 'Chronomancer'}, **trees)
        self.assertIsNone(app.plan_error)
        ids = lambda plan, key: [n['id'] for n in plan[key]['phases'][0]['nodes']]      # noqa: E731
        self.assertEqual({k: ids(app.plan, k) for k in trees}, {'tree': two('tree'), 'atlas': two('atlas'), 'ascendancy': []})
        self.assertEqual({k: ids(app.plan_parts()['build'], k) for k in trees}, trees)
        self.assertEqual({k: ids(json.loads(build.read_text(encoding='utf-8')), k) for k in trees}, trees)
        want = [('tree', 'tree:tree:v', 'Дерево «В»: узлов, которых нет в игре, — 1'), ('tree', 'tree:atlas:v', 'Атлас «В»: узлов, которых нет в игре, — 1'),
                ('asc', 'tree:ascendancy:v', 'Восхождение «В»: узлов другого восхождения — 4'),
                ('asc', 'tree:ascendancy:v', 'Восхождение «В»: узлов, которых нет в игре, — 1')]
        # одни слова — и у плана из файла, и у плана с правками страницы
        for req in ({}, {'goals': []}):
            with app.cond:
                found = app.check_page(req)['findings']
            got = [(f['kind'], f['tab'], f['text']) for f in found if f['level'] == 'bad' and ('нет в игре' in f['text'] or 'другого восхождения' in f['text'])]
            self.assertEqual(got, want)
        # план без таких узлов ни о чём таком не говорит
        app, build = self.app({'class': 'Sorceress', 'ascendancy': 'Stormweaver'}, ascendancy=THUNDER)
        self.assertFalse([f for f in buildcheck.ascendancy_findings(app.catalog, app.plan) if 'узлов' in f['text']])
        self.assertNotIn('lost', app.plan['ascendancy']['phases'][0])

    def test_a_new_ascendancy_and_its_nodes_in_one_request(self):
        """Восхождение сменили и узлы нового отметили одной правкой: проверка и запись сверяют узлы с новым героем, а не с тем, что в
        файле. Узлы прежнего с новым героем не записываются."""
        new = {'class': 'Sorceress', 'ascendancy': 'Chronomancer'}
        one = treeplan.one_tree(self.geo['ascendancy'], 'Chronomancer')
        first = sorted(one['near'][one['root']])[0]
        mine, old = [{'id': 'v', 'name': 'В', 'nodes': [{'id': first}]}], [{'id': 'v', 'name': 'В', 'nodes': [{'id': i} for i in THUNDER]}]
        app, build = self.app({'class': 'Sorceress', 'ascendancy': 'Stormweaver'}, ascendancy=THUNDER)
        bad = lambda req: [f['text'] for f in app.check_page(req)['findings'] if f['kind'] == 'plan']      # noqa: E731
        with app.cond:
            self.assertEqual(bad({'hero': new, 'ascendancy': {'versions': mine}}), [])
            self.assertTrue(bad({'ascendancy': {'versions': mine}}))           # героя не меняли — узел чужой
            ok, problems = app.save_build({'hero': new, 'ascendancy': {'versions': old}})
            self.assertFalse(ok)
            self.assertEqual(len(problems), 1, problems)
            self.assertIn('Stormweaver', build.read_text(encoding='utf-8'))    # отказ — в файле ничего не изменилось
            self.assertEqual(app.save_build({'hero': new, 'ascendancy': {'versions': mine}}), (True, []))
        saved = json.loads(build.read_text(encoding='utf-8'))
        self.assertEqual((saved['hero'], [n['id'] for n in saved['ascendancy']['phases'][0]['nodes']]), (new, [first]))
        self.assertEqual([n['id'] for n in app.plan['ascendancy']['phases'][0]['nodes']], [first])


if __name__ == '__main__':
    unittest.main()
