# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Узлы с условием: игра даёт взять такой узел, когда взяты ВСЕ названные ему узлы (unlockConstraint выгрузки GGG). Откуда условие берётся
(treegeo.needed), в каком порядке узлы берут (treeplan.locked) и что говорит «Проверка билда» о версии, которой в игре не бывает: узел раньше
нужных ему, узел Оракула у другого героя или раньше его восхождения, «Священное единство (Sacred Unity)» первым.

Карта редактора — test_treemap.py.

Запуск: python -m unittest planner.test_lockednodes
"""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import buildcheck  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import server  # noqa: E402
import treegeo  # noqa: E402
import treeplan  # noqa: E402
import test_treegeo as tg  # noqa: E402

STATIC, CATALOG = HERE / 'static', HERE.parent / 'catalog' / 'data'
UNSEEN = 'AscendancyDruid1Notable2'         # «Незримый путь (The Unseen Path)» Оракула
RENEGADE = 'armour_and_evasion45'           # «Путь отступника (Path of the Renegade)»
UNITY = 'AscendancyHuntress2Notable9'       # «Священное единство (Sacred Unity)»
ASC = {'kind': 'ascension', 'title': 'Восхождение (Ascendancy)'}


def way(geo, start, goal):
    """Кратчайший путь от start до goal по связям, об условиях не думая: узлы без start."""
    back, queue = {start: None}, [start]
    for a in queue:
        for b in sorted(geo['near'][a]):
            if b not in back and geo['kind'][b] != treeplan.START:
                back[b] = a
                queue.append(b)
    out = [goal]
    while back[out[-1]] != start:
        out.append(back[out[-1]])
    return out[::-1]


class DataTest(unittest.TestCase):
    """Условия из выгрузки GGG."""

    def export(self):
        data = copy.deepcopy(tg.NEW)
        data['classes'][0]['ascendancies'] = [{'id': 'Witch2', 'name': 'Blood Mage'}]
        data['nodes']['40'] = {'id': 'AscendancyWitch2Notable1', 'skill': 40, 'name': 'Blood [Path|Path]', 'ascendancyId': 'Witch2', 'x': 900, 'y': 900}
        data['nodes']['50'] = {'id': 'life9', 'skill': 50, 'name': 'Life', 'x': 100, 'y': 100, 'out': ['20'], 'in': []}
        return data

    def test_every_named_node_is_needed(self):
        data = self.export()
        data['nodes']['50']['unlockConstraint'] = {'nodes': [20, 30, 40]}
        geo = treegeo.build(data)
        self.assertEqual(geo['needs'], {'life9': ['spells18', 'energy_shield15', 'AscendancyWitch2Notable1']})
        # узел восхождения на этом дереве не стоит: он назван отдельно, с его восхождением
        self.assertEqual(geo['openers'], {'AscendancyWitch2Notable1': ['Blood Path', 'Blood Mage']})

    def test_a_node_the_export_lacks_is_no_condition(self):
        """Нужного узла в выгрузке нет (варианты «Lessons in War» Мастера оружия) — назвать его нечем, и условия программа не выдумывает."""
        data = self.export()
        for rule in ({'nodes': [777]}, {'nodes': []}, {}, None):
            data['nodes']['50']['unlockConstraint'] = rule
            geo = treegeo.build(copy.deepcopy(data))
            self.assertEqual((geo['needs'], geo['openers']), ({}, {}), rule)

    def test_the_files_of_the_program(self):
        """Дерево и восхождения, с которыми идёт программа: у каждого условия нужный узел — на этой карте или назван открывающим, и до него
        можно дойти без узлов с условием."""
        geo, forest = (treeplan.load_geo(STATIC / (k + '.json')) for k in ('tree', 'ascendancy'))
        self.assertEqual(geo['openers'], {UNSEEN: ['The Unseen Path', 'Oracle']})
        self.assertGreater(sum(need == [UNSEEN] for need in geo['needs'].values()), 100)
        self.assertEqual(sorted(geo['needs'][RENEGADE]), ['armour_and_evasion37', 'armour_and_evasion41', 'armour_and_evasion44'])
        self.assertEqual(geo['needs']['shadow_stealth3'], ['shadow_stealth2'])
        names = {c['name'] for rec in geo['classes'].values() for c in rec['ascendancies']}
        for nid, need in geo['needs'].items():
            self.assertIn(nid, geo['kind'])
            for x in need:
                self.assertTrue(x in geo['kind'] or geo['openers'][x][1] in names, (nid, x))
        open_, queue = set(geo['starts']), list(geo['starts'])
        while queue:
            new = [n for n in geo['near'][queue.pop()] if n not in open_ and (n not in geo['needs'] or set(geo['needs'][n]) <= open_)]
            open_.update(new)
            queue += new
        common = {x for need in geo['needs'].values() for x in need} - set(geo['openers'])
        self.assertEqual(common - open_, set())
        one = treeplan.one_tree(forest, 'Spirit Walker')
        self.assertEqual({k: sorted(v) for k, v in one['needs'].items()}, {UNITY: ['AscendancyHuntress2Notable%d' % n for n in (1, 3, 5)]})
        self.assertEqual(treeplan.one_tree(forest, 'Oracle')['needs'], {})


class OrderTest(unittest.TestCase):
    """treeplan.locked: узлы по порядку версии."""
    GEO = {'needs': {'c': ['a', 'b'], 'd': ['open']}}

    def test_a_node_waits_for_all_it_needs(self):
        locked = lambda ids, held=(): treeplan.locked(ids, self.GEO, held)        # noqa: E731
        self.assertEqual(locked(['a', 'b', 'c']), {})
        self.assertEqual(locked(['a', 'c', 'b']), {'c': ['b']})
        self.assertEqual(locked(['c']), {'c': ['a', 'b']})
        self.assertEqual(locked(['b', 'c'], held=['a']), {})                        # узел a — с предмета
        self.assertEqual((locked(['d']), locked(['d'], held=['open'])), ({'d': ['open']}, {}))
        self.assertEqual(treeplan.locked(['c'], {}), {})                            # дерево прежнего вида условий не знает


@unittest.skipUnless((CATALOG / 'current.txt').is_file(), 'каталог данных игры не собран')
class CheckTest(unittest.TestCase):
    """«Проверка билда»."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(CATALOG)
        cls.geo, cls.forest = (treeplan.load_geo(STATIC / (k + '.json')) for k in ('tree', 'ascendancy'))
        cls.far = min((n for n, need in cls.geo['needs'].items() if need == [UNSEEN]), key=lambda n: len(way(cls.geo, cls.start('Druid'), n)))

    @classmethod
    def start(cls, name):
        return cls.geo['classes'][name]['start']

    def said(self, hero, trees, asc=(), stages=None, lang='ru', forest=True):
        """Что проверка говорит об условиях. trees — {версия дерева: узлы} (или готовая запись), asc — узлы версии восхождения."""
        steps = [{'id': 's%d' % i, 'zone': 'G1_%d' % (i + 1), 'name': 'Шаг %d' % (i + 1)} for i in range(6)]
        row = lambda vid, v: v if isinstance(v, dict) else {'id': vid, 'name': vid, 'nodes': [{'id': x} for x in v]}        # noqa: E731
        plan = {'hero': dict(zip(('class', 'ascendancy'), hero)), 'steps': steps, 'slots': [],
                'goals': [dict(ASC, id='asc1', need='s1'), dict(ASC, id='asc2', need='s4')],
                'stages': stages or [{'id': 'a', 'name': 'Начало', 'from': 's0', 'tree': next(iter(trees)), 'stats': {}}],
                'tree': {'phases': [row(*x) for x in trees.items()]}, 'ascendancy': {'phases': [row('x', asc)] if asc else []}}
        found = buildcheck.run(self.cat, plan, {}, self.geo, lang=lang, asc=self.forest if forest else None)
        rows = [f for f in found if f['kind'] in ('tree', 'asc') and ('игра даёт взять' in f['text'] or 'открывает узел восхождения' in f['text'])]
        self.assertEqual({f['level'] for f in rows} - {'bad'}, set())
        return [(f['tab'], i18n.to(f['text'], lang)) for f in rows]

    def test_a_node_before_what_it_needs(self):
        """К «Пути отступника» ведёт дорога через один из трёх нужных узлов: замечание называет два других."""
        road = way(self.geo, self.start('Duelist'), RENEGADE)
        text = 'Дерево «t»: узел «Путь отступника» игра даёт взять только после «Ловкость Немого ветра», «Дисциплина Красных сабель»'
        self.assertEqual(self.said(('Duelist', 'Gladiator'), {'t': road}), [('tree:tree:t', text)])
        # все три раньше него — говорить не о чем; те же узлы после него — порядок игре не подходит
        rest = [x for x in self.geo['needs'][RENEGADE] if x not in road]
        full = road[:-1] + [y for x in rest for y in way(self.geo, self.start('Duelist'), x) if y not in road]
        full = list(dict.fromkeys(full))
        self.assertEqual(self.said(('Duelist', 'Gladiator'), {'t': full + [RENEGADE]}), [])
        self.assertEqual(self.said(('Duelist', 'Gladiator'), {'t': road + [x for x in full if x not in road]}), [('tree:tree:t', text)])

    def test_the_path_to_a_needed_node_is_given_back(self):
        """«Дар Вириди (Viridi's Boon)» взят, когда к обоим нужным ему узлам был свой путь; потом путь к одному сняли — в игре он держится через
        сам «Дар». Прежняя версия плана это показывает, и говорить не о чем. Прежней версии нет, «Дара» в ней нет или нужный узел сняли совсем —
        замечание прежнее."""
        boon, hero = 'flasks26', ('Duelist', 'Gladiator')
        own = dict(self.geo, near={x: near - {boon} for x, near in self.geo['near'].items()})        # свой путь — не через «Дар»
        near, far = sorted((way(own, self.start('Duelist'), x) for x in self.geo['needs'][boon]), key=len)
        whole = list(dict.fromkeys(near + far)) + [boon]
        rest = [x for x in near if x != far[-1]] + [boon, far[-1]]
        self.assertGreater(len(whole), len(rest))
        stages = [{'id': 's%d' % i, 'name': 'Этап %d' % i, 'from': 's%d' % (2 * i), 'tree': vid, 'stats': {}} for i, vid in enumerate('tu')]
        text = 'Дерево «%%s»: узел «Дар Вириди» игра даёт взять только после «%s»' % gamedata.node_name(self.cat, far[-1], 'ru')
        self.assertEqual(self.said(hero, {'t': whole, 'u': rest}, stages=stages), [])
        self.assertEqual(self.said(hero, {'t': rest}), [('tree:tree:t', text % 't')])
        self.assertEqual(self.said(hero, {'t': near, 'u': rest}, stages=stages), [('tree:tree:u', text % 'u')])
        self.assertEqual(self.said(hero, {'t': whole, 'u': near + [boon]}, stages=stages), [('tree:tree:u', text % 'u')])
        # запасная версия (without) действует на этапах той, чьё место держит, — и приходит к ним с тем же
        spare = {'t': whole, 'u': {'id': 'u', 'name': 'u', 'nodes': [{'id': x} for x in near], 'items': [{'id': 'life9', 'slot': 'amulet'}], 'without': 'v'}, 'v': rest}
        self.assertEqual(self.said(hero, spare, stages=stages), [])

    def test_the_nodes_of_the_oracle(self):
        """Узел, который открывает «Незримый путь» Оракула: другому герою и Оракулу, который его не отметил, игра такой не даст."""
        road = {c: way(self.geo, self.start(c), self.far) for c in ('Sorceress', 'Druid')}
        text = 'Дерево «t»: узлов, которые открывает узел восхождения «Незримый путь» (%s), — %d, а на этапах этой версии он не взят'
        count = lambda road: sum(self.geo['needs'].get(x) == [UNSEEN] for x in road)       # noqa: E731
        for hero in (('Sorceress', 'Stormweaver'), ('Druid', 'Oracle')):
            got = self.said(hero, {'t': road[hero[0]]})
            self.assertEqual([x[0] for x in got], ['tree:tree:t'], hero)
            self.assertIn(got[0][1], [text % (name, count(road[hero[0]])) for name in ('Оракул', 'Oracle')], hero)

    def test_the_oracle_takes_his_node_in_time(self):
        """«Незримый путь» план берёт на втором шаге: версия, которая живёт дольше, цела; та, что кончается раньше, таких узлов взять не успеет."""
        one = treeplan.one_tree(self.forest, 'Oracle')
        asc, road = way(one, one['root'], UNSEEN), way(self.geo, self.start('Druid'), self.far)
        stage = lambda sid, at, tree, **more: dict({'id': sid, 'name': sid, 'from': at, 'tree': tree, 'stats': {}}, **more)        # noqa: E731
        whole = [stage('a', 's0', 't', ascendancy='x')]
        self.assertEqual(self.said(('Druid', 'Oracle'), {'t': road}, asc, whole), [])
        early = [stage('a', 's0', 't', ascendancy='x'), stage('b', 's1', 'u', ascendancy='x')]
        self.assertEqual([x[0] for x in self.said(('Druid', 'Oracle'), {'t': road, 'u': road}, asc, early)], ['tree:tree:t'])
        # версия t держит место версии с амулетом, пока узла нет на нём (without): живёт и на её шагах
        spare = {'t': road, 'u': {'id': 'u', 'name': 'u', 'nodes': [{'id': x} for x in road], 'items': [{'id': 'life9', 'slot': 'amulet'}], 'without': 't'}}
        self.assertEqual(self.said(('Druid', 'Oracle'), spare, asc, early), [])

    def test_a_node_of_the_amulet_is_there(self):
        """Нужный узел даёт зачарование амулета: засчитает ли его игра, не проверено — программа молчит."""
        road = way(self.geo, self.start('Duelist'), RENEGADE)
        rest = [x for x in self.geo['needs'][RENEGADE] if x not in road]
        row = {'id': 't', 'name': 't', 'nodes': [{'id': x} for x in road], 'items': [{'id': x, 'slot': 'amulet'} for x in rest]}
        self.assertEqual(self.said(('Duelist', 'Gladiator'), {'t': row}), [])

    def test_a_node_of_the_ascendancy(self):
        """«Священное единство» стоит у самого старта и очка не стоит, а игра даёт его после трёх узлов духов."""
        one, start = treeplan.one_tree(self.forest, 'Spirit Walker'), [self.near('Huntress')]
        need = list(dict.fromkeys(y for x in one['needs'][UNITY] for y in way(one, one['root'], x)))
        text = 'Восхождение «x»: узел «Священное единство» игра даёт взять только после «Буйное стадо», «Дикий защитник», «Первобытный дар»'
        hero = ('Huntress', 'Spirit Walker')
        self.assertEqual(self.said(hero, {'t': start}, [UNITY]), [('tree:ascendancy:x', text)])
        self.assertEqual(self.said(hero, {'t': start}, need + [UNITY]), [])
        self.assertEqual(self.said(hero, {'t': start}, [UNITY], forest=False), [])          # данных восхождений нет — судить не по чему

    def near(self, cls):
        return min(n for n in self.geo['near'][self.start(cls)] if self.geo['kind'][n] != treeplan.START)


@unittest.skipUnless((CATALOG / 'current.txt').is_file(), 'каталог данных игры не собран')
class NamesTest(unittest.TestCase):
    def test_the_node_that_opens_others_is_named_in_the_page_language(self):
        """Узла восхождения на карте дерева нет, а подсказка его называет: имя на языке страницы приходит вместе с картой."""
        app = mock.Mock(catalog=gamedata.load(CATALOG), _geo_lang={})
        for lang in ('ru', 'de', 'ja'):
            nodes = gamedata.names_pack(app.catalog, lang)['nodes']
            geo = json.loads(server.App.geo_file(app, STATIC / 'tree.json', lang).decode('utf-8'))
            self.assertEqual({x: geo['here'][x] for x in geo['openers']}, {UNSEEN: nodes[UNSEEN]}, lang)


if __name__ == '__main__':
    unittest.main()
