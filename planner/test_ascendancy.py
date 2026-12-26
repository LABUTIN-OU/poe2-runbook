# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Восхождение — третье дерево билда (их четвёртая задача, 2026-12-02): данные деревьев восхождений, версия — порядок
взятия (по 2 узла на каждое восхождение плана), умение узла — ведётся само по логу, проверка плана, «Игра».

Запуск: python -X utf8 -m unittest planner.test_ascendancy"""
import json
import math
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ascendancy  # noqa: E402
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import planguard  # noqa: E402
import treegeo  # noqa: E402
import treeplan  # noqa: E402

GEO_FILE = Path(HERE) / 'static' / 'ascendancy.json'
DOV = 'Disciple of Varashta'
KELARI, DECEPTION, RUZHAN, TRAP = ('AscendancySorceress3Notable8', 'AscendancySorceress3Notable13',
                                   'AscendancySorceress3Notable9', 'AscendancySorceress3Notable16')
NAVIRA = 'AscendancySorceress3Notable7'
STEPS = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
         {'id': 'after', 'zone': 'G1_3', 'name': 'После'}, {'id': 'trial2', 'zone': 'G1_4', 'name': 'Второе испытание'},
         {'id': 'late', 'zone': 'G1_5', 'name': 'Поздно'}]
STATS = {'order': [], 'sum': [], 'tie': []}
ASC = {'kind': 'ascension', 'title': 'Восхождение (Ascendancy)'}


class AscendancyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        if not cls.cat or not cls.cat.get('gems') or not GEO_FILE.is_file():
            raise unittest.SkipTest('каталог данных игры или planner/static/ascendancy.json не собраны')
        cls.geo = treeplan.load_geo(GEO_FILE)

    def raw(self, goals=(), nodes=(KELARI, DECEPTION, RUZHAN, TRAP), stages=None, hero=DOV):
        return {'title': 'проба', 'steps': STEPS, 'hero': {'class': 'Sorceress', 'ascendancy': hero} if hero else {},
                'stages': stages or [{'id': 'camp', 'name': 'Кампания', 'stats': STATS},
                                     {'id': 'post', 'from': 'after', 'name': 'После восхождения', 'ascendancy': 'asc', 'stats': STATS}],
                'ascendancy': {'phases': [{'id': 'asc', 'name': 'Восхождение', 'nodes': [{'id': n} for n in nodes]}]},
                'goals': [dict(ASC, id='a1', need='trial'), dict(ASC, id='a2', need='trial2')] + list(goals)}

    def plan(self, raw):
        """План, собранный как на сервере: умения узлов — от узлов плана (granted.add), справка игры, узлы восхождения."""
        raw = ascendancy.mark(gamedata.with_facts(self.cat, granted.add(self.cat, raw, self.geo)), self.geo, self.cat)
        plan, problems = core.norm_plan(raw, self.cat)
        return plan

    # --- данные -------------------------------------------------------------------------------------------------------
    def test_data_file_holds_each_ascendancy_tree_and_its_skills(self):
        data = json.loads(GEO_FILE.read_text(encoding='utf-8'))
        k = next(i for i, t in enumerate(data['trees']) if t['name'] == DOV)
        nodes = [n for n in data['nodes'] if n[5] == k]
        self.assertEqual(data['trees'][k]['id'], 'AscendancySorceress3Start')
        self.assertEqual([n[3] for n in nodes if n[0] == 'AscendancySorceress3Start'], [5])
        # три джинна и по три команды каждому: двенадцать узлов с умением
        self.assertEqual(len([nid for nid in data['grants'] if nid.startswith('AscendancySorceress3')]), 12)
        self.assertEqual(data['grants'][KELARI], 'Kelari, the Tainted Sands')

    def test_builder_makes_a_forest_from_the_ggg_export(self):
        ggg = {'classes': [{'name': 'Sorceress', 'ascendancies': [{'id': 'Sorceress3', 'name': DOV}]}],
               'nodes': {'1': {'id': 'S', 'ascendancyId': 'Sorceress3', 'isAscendancyStart': True, 'name': DOV, 'x': 0, 'y': 0},
                         '2': {'id': 'N', 'ascendancyId': 'Sorceress3', 'isNotable': True, 'name': 'Barya', 'x': 10, 'y': 5,
                               'grantedSkill': {'typeLine': 'Kelari, the Tainted Sands'}},
                         '3': {'ascendancyId': 'Sorceress3', 'x': 1, 'y': 1},                      # заглушка без id — не в счёт
                         '4': {'id': 'T', 'name': 'Tree node', 'x': 5, 'y': 5},                   # узел дерева героя — не сюда
                         # очко дерева героя — в points; узел, что превращает очки в очки наборов, — нет
                         '5': {'id': 'P', 'ascendancyId': 'Sorceress3', 'name': 'Passive Point', 'x': 20, 'y': 5,
                               'grantedPassivePoints': 1},
                         '6': {'id': 'W', 'ascendancyId': 'Sorceress3', 'name': 'Weapon Master', 'x': 30, 'y': 5,
                               'passivePointsGranted': -6, 'weaponPassivePointsGranted': 6}},
               'edges': [{'from': 1, 'to': 2}, {'from': 2, 'to': 4}]}
        out = treegeo.ascendancies(ggg)
        self.assertEqual(out['trees'], [{'id': 'S', 'key': 'Sorceress3', 'name': DOV}])
        self.assertEqual([n[0] for n in out['nodes']], ['S', 'N', 'P', 'W'])
        self.assertEqual([n[3] for n in out['nodes']], [5, 2, 0, 0])
        self.assertEqual(out['edges'], [[0, 1]])
        self.assertEqual(out['grants'], {'N': 'Kelari, the Tainted Sands'})
        self.assertEqual(out['points'], {'P': 1})

    def test_builder_puts_the_circle_centre_at_the_start_plus_the_offset(self):
        ggg = {'classes': [{'name': 'Sorceress', 'ascendancies': [{'id': 'Sorceress3', 'name': DOV, 'offsetX': -5.82236e-05,
                                                                     'offsetY': 1332}]}],
               'nodes': {'1': {'id': 'S', 'ascendancyId': 'Sorceress3', 'isAscendancyStart': True, 'name': DOV,
                               'x': -2650.28, 'y': -15491.9}},
               'edges': []}
        self.assertEqual(treegeo.ascendancies(ggg)['trees'][0]['c'], [-2650, -14160])
        # нет смещения в данных — нет и центра (страница возьмёт центр рамки дерева)
        del ggg['classes'][0]['ascendancies'][0]['offsetY']
        self.assertNotIn('c', treegeo.ascendancies(ggg)['trees'][0])

    def test_each_ascendancy_sits_in_the_centre_circle_as_in_the_game(self):
        # центр круга восхождения — в центре дерева героя, масштаб тот же: старт восхождения — в 1332 от центра прямо
        # под стартом своего класса, все узлы — внутри его картинки (радиус 1500)
        data = json.loads(GEO_FILE.read_text(encoding='utf-8'))
        tree = json.loads((Path(HERE) / 'static' / 'tree.json').read_text(encoding='utf-8'))
        at = {n[0]: n for n in tree['nodes']}
        home = {a['id']: at[c['start']] for c in tree['classes'] for a in c.get('ascendancies') or []}
        for k, t in enumerate(data['trees']):
            mine = [n for n in data['nodes'] if n[5] == k]
            start = next(n for n in mine if n[3] == 5)
            cx, cy = t['c']
            sx, sy = start[1] - cx, start[2] - cy
            self.assertAlmostEqual(math.hypot(sx, sy), 1332, delta=2, msg=t['name'])
            self.assertTrue(all(math.hypot(n[1] - cx, n[2] - cy) < 1500 for n in mine), t['name'])
            hx, hy = home[t['key']][1], home[t['key']][2]
            self.assertLess(abs(math.atan2(sx * hy - sy * hx, sx * hx + sy * hy)), math.radians(2), t['name'])
        # Ученица Варашты: центр её круга там же, где у картинки восхождения на poe2db (−2650.28, −14159.9)
        dov = next(t for t in data['trees'] if t['name'] == DOV)
        self.assertEqual(dov['c'], [-2650, -14160])

    def test_one_tree_keeps_only_the_heroes_ascendancy(self):
        one = treeplan.one_tree(self.geo, DOV)
        self.assertEqual(one['root'], 'AscendancySorceress3Start')
        self.assertTrue(all(n.startswith('AscendancySorceress3') for n in one['kind']))
        self.assertIsNone(treeplan.one_tree(self.geo, 'Nobody'))
        # узел чужого восхождения версия взять не может
        found = []
        self.assertIsNone(treeplan._nodes('v', [{'id': 'AscendancyWitch3Small9'}], one, found))
        self.assertTrue(found)

    def test_splice_puts_the_new_section_after_the_atlas(self):
        text = '{\n  "title": "x",\n  "tree": {\n    "phases": []\n  },\n  "atlas": {\n    "phases": []\n  },\n  "goals": []\n}'
        out = treeplan.splice(text, {'phases': [{'id': 'asc', 'name': 'В', 'nodes': [{'id': KELARI}]}]}, 'ascendancy')
        self.assertEqual(list(json.loads(out)), ['title', 'tree', 'atlas', 'ascendancy', 'goals'])

    def test_plan_guard_takes_the_section_and_the_stage_field(self):
        build = {'version': 1, 'title': 'x', 'stages': [{'id': 'post', 'name': 'После', 'ascendancy': 'asc'}],
                 'ascendancy': {'phases': [{'id': 'asc', 'name': 'В', 'nodes': [{'id': KELARI, 'name': 'Бария Келари'}]}]}}
        self.assertEqual(planguard.problems({'steps': []}, build), [])

    # --- справка о дереве восхождения героя ---------------------------------------------------------------------------
    def test_mark_names_the_node_of_a_skill(self):
        raw = ascendancy.mark({'hero': {'ascendancy': DOV}, 'goals': [
            {'id': 'k', 'kind': 'skill', 'title': 'Келари (Kelari)'},
            {'id': 'r', 'kind': 'skill', 'title': 'Ружан, Пылающий меч (Ruzhan, the Blazing Sword)'},
            {'id': 'x', 'kind': 'skill', 'title': 'Искра (Spark)'}]}, self.geo, self.cat)
        by = {g['id']: g for g in raw['goals']}
        self.assertEqual((by['k']['fromNode'], by['r']['fromNode']), (KELARI, RUZHAN))
        self.assertNotIn('fromNode', by['x'])
        self.assertEqual(raw['ascPoints'], 2)
        self.assertEqual(len(raw['ascGrants']), 12)
        self.assertEqual(raw['ascGrants'][KELARI]['skill'], 'Kelari, the Tainted Sands')
        # восхождение не названо — план прежний, кроме таблиц узлов, что дают очко дерева и что своего очка не стоят (данные
        # игры для любого плана)
        same = {'hero': {}, 'goals': [{'id': 'k', 'kind': 'skill', 'title': 'Келари (Kelari)'}]}
        got = ascendancy.mark(same, self.geo, self.cat)
        self.assertEqual({k: v for k, v in got.items() if k not in ('ascTreePoints', 'ascFree', 'ascGone')}, same)
        self.assertEqual((got['ascTreePoints'], got['ascFree']), (self.geo['points'], self.geo['free']))

    def test_nodes_that_give_a_tree_point(self):
        """«Очко пассивных умений» (grantedPassivePoints выгрузки GGG): два узла у Оракула, два у Следопыта, один у Мастера
        оружия — по обычному очку дерева героя; у Следопыта ещё оба варианта «Path Seeker» — по четыре (узел с выбором с 1.0.1). Узлы, что превращают обычные очки в очки наборов оружия («Manifold Master»,
        «Weapon Master»: passivePointsGranted < 0), очков не дают. Таблица — из данных игры для любого плана: план её не
        подменит."""
        self.assertEqual(sorted(self.geo['points'].items()), [
            ('AscendancyDruid1Small1', 1), ('AscendancyDruid1Small2', 1), ('AscendancyDuelist1Style1Choice1Small3', 1),
            ('AscendancyRanger3Notable8_1', 4), ('AscendancyRanger3Notable8_3', 4),
            ('AscendancyRanger3Small8', 1), ('AscendancyRanger3Small9', 1)])
        raw = ascendancy.mark({'hero': {}, 'goals': [], 'ascTreePoints': {'AscendancySorceress3Small1': 5}}, self.geo, self.cat)
        self.assertEqual(raw['ascTreePoints'], self.geo['points'])
        plan = self.plan(self.raw())
        self.assertEqual(plan['ascTreePoints'], self.geo['points'])

    # --- узлы, которые очка не стоят ----------------------------------------------------------------------------------
    def of(self, cls, hero, nodes, goals=()):
        return self.plan(dict(self.raw(goals, nodes=nodes), hero={'class': cls, 'ascendancy': hero}))

    def test_nodes_that_cost_no_point(self):
        """Вариант узла выбора (isMultipleChoiceOption выгрузки GGG) и узел, который игра называет бесплатным (isFree), очка
        восхождения не стоят; сам узел выбора стоит. Таблица — из данных игры для любого плана: план её не подменит."""
        ggg = {'classes': [{'name': 'Ranger', 'ascendancies': [{'id': 'Ranger3', 'name': 'Pathfinder'}]}],
               'nodes': {'1': {'id': 'S', 'ascendancyId': 'Ranger3', 'isAscendancyStart': True, 'name': 'Pathfinder', 'x': 0, 'y': 0},
                         '2': {'id': 'C', 'ascendancyId': 'Ranger3', 'isNotable': True, 'isMultipleChoice': True, 'name': 'Choice',
                               'x': 10, 'y': 0},
                         '3': {'id': 'O', 'ascendancyId': 'Ranger3', 'isMultipleChoiceOption': True, 'name': 'Option', 'x': 20, 'y': 0},
                         '4': {'id': 'F', 'ascendancyId': 'Ranger3', 'isNotable': True, 'isFree': True, 'name': 'Gift', 'x': 0, 'y': 9}},
               'edges': [{'from': 1, 'to': 2}, {'from': 2, 'to': 3}, {'from': 1, 'to': 4}]}
        self.assertEqual(treegeo.ascendancies(ggg)['free'], ['O', 'F'])
        self.assertEqual(sorted(self.geo['en'][nid] for nid in self.geo['free']), [
            'Karui Artefacts', 'Maraketh Artefacts', 'Path of the Sorceress', 'Path of the Warrior', 'Sacred Unity', 'Sanguimancy',
            "Smith's Masterwork", 'Vaal Artefacts', 'Weapon Mastery: Bombardment', 'Weapon Mastery: Consideration',
            'Weapon Mastery: Conviction', 'Weapon Mastery: Determination', 'Weapon Mastery: Malice', 'Weapon Mastery: Pinpoint',
            'Weapon Mastery: Ruin'])
        raw = ascendancy.mark({'hero': {}, 'goals': [], 'ascFree': [KELARI, DECEPTION]}, self.geo, self.cat)
        self.assertEqual((raw['ascFree'], self.plan(self.raw())['ascFree']), (self.geo['free'], self.geo['free']))

    def test_a_chosen_way_takes_no_point(self):
        """Следопыт: «Искательница путей» — второй узел за очко, её вариант — третий узел того же восхождения; второе
        восхождение берёт четвёртый и пятый. «Игра» считает так же: свободные очки, что взять, номер восхождения узла."""
        order = ['AscendancyRanger3' + x for x in ('Small8', 'Notable8_Choice_', 'Notable8_1', 'Small9', 'Notable9')]
        plan = self.of('Ranger', 'Pathfinder', order)
        self.assertEqual([ascendancy.taken_at(plan, p, 2) for p in range(5)], [[], [], order[:3], order, order])
        self.assertEqual(core.asc_numbers(order, plan['ascFree']), [1, 1, 1, 2, 2])
        self.assertEqual(core.asc_numbers(order), [1, 1, 2, 2, 3])               # бесплатных узлов нет — по два подряд

        def asc(ascends, took):
            events = [{'type': 'ascend', 'n': i + 1, 'ts': 250 + i} for i in range(ascends)] + [
                {'type': 'passive', 'op': 'take', 'id': nid, 'ts': 260 + i} for i, nid in enumerate(order[:took])]
            a = self.view(plan, events)['ascendancy']
            return a['points'], a['free'], a['next']
        self.assertEqual([asc(*x) for x in ((0, 0), (1, 0), (1, 1), (1, 2), (1, 3), (2, 3), (2, 4), (2, 5))], [
            (0, 0, []), (2, 2, order[:3]), (2, 1, order[1:3]), (2, 0, order[2:3]), (2, 0, []), (4, 2, order[3:]), (4, 1, order[4:]),
            (4, 0, [])])
        rows = self.view(plan)['ascendancy']['nodes']
        self.assertEqual([(r['ascend'], r.get('free')) for r in rows], [(1, None), (1, None), (1, True), (2, None), (2, None)])

    def test_a_skill_after_a_free_node_comes_with_its_ascension(self):
        """«Кровомантия» Мага крови очка не стоит: «Господство крови» — третий узел версии, но второй за очко, и его умение
        приходит с первым восхождением; «Обескровливание» — со вторым."""
        order = ['AscendancyWitch2' + x for x in ('Notable3', 'Small9', 'Notable9', 'Small4_', 'Notable4')]
        goals = [{'id': 'd', 'kind': 'skill', 'title': 'Подчинение (Dominate)', 'need': 'after'},
                 {'id': 'e', 'kind': 'skill', 'title': 'Обескровливание (Exsanguinate)', 'need': 'after'}]
        by = {g['id']: g for g in self.of('Witch', 'Blood Mage', order, goals)['goals']}
        self.assertEqual((by['d']['need'], by['e']['need']), ('after', 'trial2'))

    def test_free_nodes_are_no_points_for_the_plan_check(self):
        """Мастер оружия: восемь узлов за очки и вариант «Традиций боя» — девять узлов на восемь очков, замечания нет; девятый
        узел за очко — лишний, и в числе узлов бесплатный не считан."""
        nine = ['AscendancyDuelist1' + x for x in (
            'Style1Choice1Small3', 'ThreeWeaponSetsNode_', 'Style1Choice1Small2', 'StyleSelection1', 'Style1Choice2Small1',
            'StyleSelection3', 'Style3Choice2Notable1', 'Style1Choice2Small2', 'Style3Choice2Notable3')]

        def over(nodes):
            plan = self.of('Duelist', 'Master at Arms', nodes)
            return [f['text'] for f in buildcheck.ascendancy_findings(self.cat, plan) if 'очков восхождения' in f['text']]
        self.assertEqual(over(nine), [])
        self.assertEqual(over(nine + ['AscendancyDuelist1Style1Choice1Small1']),
                         ['Восхождение «Восхождение»: узлов 9, а очков восхождения в игре всего 8 — по 2 за каждое из 4'])

    def test_the_program_reads_the_log_by_the_same_rule(self):
        """Путь целиком: журнал игры → программа → «Игра». Вариант «Искательницы путей», взятый третьим, — не второе восхождение."""
        import tempfile
        import server
        import test_core as tc
        order = ['AscendancyRanger3' + x for x in ('Small8', 'Notable8_Choice_', 'Notable8_1', 'Small9', 'Notable9')]
        raw = dict(self.raw(nodes=order), hero={'class': 'Ranger', 'ascendancy': 'Pathfinder'})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'plan.json').write_text(json.dumps(raw, ensure_ascii=False), encoding='utf-8')

            def asc(took):
                lines = tc.zone('20:00:00', 1, 'G1_1', 'Берег') + tc.zone('20:10:00', 2, 'G1_2', 'Испытание') + [
                    tc.ascend('20:20:0%d' % i, nid) for i, nid in enumerate(order[:took])]
                (root / 'Client.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
                app = server.App(root / 'Client.txt', root / 'plan.json', root / ('runs%d' % took), backup_dir=root / 'backup')
                with app.cond:
                    app.load_plan()
                    app.poll_log(initial=True)
                    app.attach_run()
                    a = app.view(bosses=False)['ascendancy']
                return [e['n'] for e in app.run.events if e['type'] == 'ascend'], a['points'], a['free'], a['next']
            self.assertEqual([asc(3), asc(5)], [([1], 2, 0, []), ([1, 2], 4, 0, [])])

    def test_nodes_come_two_per_ascension_of_the_plan(self):
        plan = self.plan(self.raw())
        at = lambda pos: ascendancy.taken_at(plan, pos, 2)   # noqa: E731
        self.assertEqual([at(p) for p in range(5)], [[], [], [KELARI, DECEPTION], [KELARI, DECEPTION, RUZHAN, TRAP],
                                                     [KELARI, DECEPTION, RUZHAN, TRAP]])
        self.assertEqual(ascendancy.first_at(plan, RUZHAN, 0, 2), 3)

    # --- проверка плана -----------------------------------------------------------------------------------------------
    def test_plan_check(self):
        goals = [{'id': 'k', 'kind': 'skill', 'title': 'Келари (Kelari)', 'need': 'after'},
                 {'id': 'r', 'kind': 'skill', 'title': 'Ружан, Пылающий меч (Ruzhan, the Blazing Sword)', 'need': 'after'},
                 {'id': 'n', 'kind': 'skill', 'title': 'Навира, Последний мираж (Navira, the Last Mirage)', 'need': 'after'}]
        stages = [{'id': 'camp', 'name': 'Кампания', 'stats': STATS},
                  {'id': 'post', 'from': 'after', 'name': 'После восхождения', 'ascendancy': 'asc', 'stats': STATS},
                  {'id': 'maps', 'from': 'late', 'name': 'Карты', 'stats': STATS}]
        plan = self.plan(self.raw(goals, stages=stages))
        found = buildcheck.ascendancy_findings(self.cat, plan)
        got = [(f['kind'], f.get('goal'), f['text']) for f in found]
        # шаги умения узла — от узла (их слова 2026-12-15: «внешний источник этим управляет»): Келари — первый узел версии, он
        # взят к концу «После»; Ружан — третий, со второго восхождения; этап «Карты» версии не назвал — на нём узлов нет
        by = {g['id']: g for g in plan['goals']}
        self.assertEqual([(by[x]['need'], by[x].get('until')) for x in ('k', 'r')], [('after', 'late'), ('trial2', 'late')])
        self.assertFalse([g for g in got if g[1] in ('k', 'r')])
        # Навиры план не берёт вовсе — умению неоткуда взяться
        self.assertEqual([g[2] for g in got if g[1] == 'n'], ['Умение даёт узел восхождения «Бария Навиры» — по плану этот узел не берут'])
        self.assertNotIn('need', by['n'])
        # этап «Карты» — после восхождения, версии не назвал; «Кампания» кончается на шаге испытания — ей не нужно
        self.assertIn(('choice', None, 'Этап «Карты» не назвал версию восхождения — узлы восхождения на нём не взяты'), got)
        self.assertFalse([g for g in got if '«Кампания»' in g[2]])
        # узлов больше, чем очков в игре всего
        many = ['AscendancySorceress3Small%d' % i for i in (1, 2, 4, 5)] + [KELARI, DECEPTION, RUZHAN, TRAP,
                                                                           'AscendancySorceress3Notable2']
        texts = [f['text'] for f in buildcheck.ascendancy_findings(self.cat, self.plan(self.raw(nodes=many)))]
        self.assertIn('Восхождение «Восхождение»: узлов 9, а очков восхождения в игре всего 8 — по 2 за каждое из 4', texts)
        # и всё это — в общем списке проверки, группой «Восхождение»
        self.assertIn('asc', {f['kind'] for f in buildcheck.run(self.cat, self.plan(self.raw(goals, stages=stages)), {}, None)})

    def test_a_djinn_of_the_heroes_ascendancy_reserves_no_spirit(self):
        """В данных игры у джинна только метка HasReservation без числа; на poe2db «Reservation» нет; игрок: «это умение не
        потребляет дух». Умение узла восхождения героя дух не занимает: поля «Дух» нет, замечания нет, ноль автора
        строкой в составе предела не идёт. Без восхождения героя план узла не знает — как прежде, цена не известна."""
        import limits
        goals = [{'id': 'k', 'kind': 'skill', 'title': 'Келари (Kelari)', 'need': 'after', 'spiritCost': 0}]
        plan = self.plan(self.raw(goals))
        self.assertNotIn('k', limits.skills(self.cat, plan))
        self.assertEqual(buildcheck.spirit_findings(self.cat, plan), [])
        self.assertNotIn('k', [x['goal'] for x in limits.Prep(self.cat, plan).at(3)['spirit']['parts']])
        bare = self.plan(self.raw([dict(goals[0], spiritCost=None)], hero=None))
        self.assertTrue(limits.skills(self.cat, bare)['k']['need'])

    def test_commands_are_part_of_their_djinn(self):
        """Команды джинна висят на узле джинна: в игре у них с джинном один набор камней поддержки. Данные: 9 частей у трёх
        джиннов, у других восхождений частей нет. План: часть умения отдельной целью не ставят. «Игра»: своей плитки нет."""
        data = json.loads(GEO_FILE.read_text(encoding='utf-8'))
        self.assertEqual(data['parents'][DECEPTION], KELARI)
        self.assertEqual(data['parents'][TRAP], RUZHAN)
        self.assertEqual(len(data['parents']), 9)
        self.assertEqual({p[:len('AscendancySorceress3')] for p in data['parents']}, {'AscendancySorceress3'})
        goals = [{'id': 'd', 'kind': 'skill', 'title': 'Обман Келари (Kelari\'s Deception)', 'need': 'after'}]
        plan = self.plan(self.raw(goals))
        found = [(f['goal'], f['text']) for f in buildcheck.ascendancy_findings(self.cat, plan)]
        self.assertEqual(found, [('d', 'Это часть умения «Келари, Порочные пески (Kelari, the Tainted Sands)»: камни поддержки у '
                                       'них общие — отдельной целью её не ставят')])
        plan = self.plan(self.raw())
        v = self.view(plan, [{'type': 'ascend', 'n': 1, 'ts': 250},
                             {'type': 'passive', 'op': 'take', 'id': KELARI, 'ts': 260},
                             {'type': 'passive', 'op': 'take', 'id': DECEPTION, 'ts': 270}])
        # Келари план берёт — умение в плане само (granted.add), не «нет в плане»; у команды своей цели нет
        self.assertEqual([x['skill'] for x in v['itemSkills'] if x.get('node')], [])
        self.assertEqual(sorted(g['id'] for g in plan['goals'] if g.get('kind') == 'skill'),
                         ['skill-kelari', 'skill-ruzhan'])
        self.assertEqual([r['partOf'] for r in v['ascendancy']['nodes']][:2],
                         [None, 'Келари, Порочные пески (Kelari, the Tainted Sands)'])

    def test_every_skill_of_the_trees_is_an_ascendancy_skill(self):
        """Все умения узлов восхождений, а не только те, чей камень зовётся SkillGemAscendancy…: 3-е, 4-е и 5-е гнездо открывает уровень
        героя, а не сфера златокузнеца, и даёт умение узел, а не предмет. До 25.12.2026 четырнадцать из них («Обескровливание (Exsanguinate)»,
        «Метка убийцы (Assassin's Mark)», …) программа считала умениями камня или предмета: советовала сферы, а у «Обескровливания»
        называла источником «Жезл подношения (Offering Wand)», которого в игре не получить."""
        data = json.loads(GEO_FILE.read_text(encoding='utf-8'))
        at = {str(n): lv for n, lv in ((3, 36), (4, 64), (5, 90))}
        self.assertEqual(self.cat['rules']['gemSockets']['level'], at)
        facts, checked = buildplan.gem_facts(self.cat), 0
        for k, tree in enumerate(data['trees']):
            grants = {n[0]: data['grants'][n[0]] for n in data['nodes'] if n[5] == k and n[0] in data['grants']}
            goals = [{'id': 's%d' % i, 'kind': 'skill', 'title': gamedata.skill_title(self.cat, en), 'need': 'after'}
                     for i, en in enumerate(sorted(set(grants.values())))]
            plan = self.plan(self.raw(goals, nodes=list(grants)[:2], hero=tree['name']))
            for g in plan['goals']:
                if g.get('kind') != 'skill':
                    continue
                en = core.english_name(g['title'])
                with self.subTest(tree=tree['name'], skill=en):
                    checked += 1
                    self.assertEqual(g['sockets'], {'by': 'hero', 'at': at})
                    self.assertEqual((grants.get(g.get('fromNode')), g.get('fromItem')), (en, None))
                    # что даёт умение: вещи, которой не получить, не называет ни «Игра», ни «Билд»
                    f = facts[en]
                    self.assertEqual((f['level'], f.get('ascendancy'), f.get('sockets')), (0, True, at))
                    self.assertEqual(sorted(set(f.get('bases') or ()) - set(f.get('gone') or ())), [])
                    self.assertEqual(g.get('grantTitles') or [], f.get('uniques') or [])
        self.assertGreaterEqual(checked, 60)

    # --- «Игра» -------------------------------------------------------------------------------------------------------
    def test_sockets_of_an_ascendancy_skill_open_by_the_hero_level(self):
        """«Обескровливание (Exsanguinate)» Мага крови: гнёзда открывают 36, 64 и 90 уровни героя; сферой их не открыть."""
        blood = 'AscendancyWitch2Notable4'
        raw = self.raw([{'id': 'k', 'kind': 'skill', 'title': 'Обескровливание (Exsanguinate)', 'need': 'after'}], nodes=(blood,), hero='Blood Mage')
        plan = self.plan(raw)
        took = [{'type': 'ascend', 'n': 1, 'ts': 250}, {'type': 'passive', 'op': 'take', 'id': blood, 'name': 'Кровавые шипы', 'ts': 260}]
        for level, n in ((1, 2), (35, 2), (36, 3), (64, 4), (89, 4), (90, 5)):
            v = self.view(plan, took + ([{'type': 'level', 'name': 'Имя', 'cls': 'Маг крови', 'level': level, 'ts': 300}] if level > 1 else []))
            where, g = self.skill(v, 'k')
            s = next(r['socks'] for r in v['holders'] if any(((r.get('base') or {}).get(x) or {}).get('id') == 'k' for x in ('have', 'next')))
            self.assertEqual((where, s['by'], s['n']), ('have', 'hero', n), level)
            self.assertEqual([c['hero'] for c in s['cols'][:5]], [None, None, 36, 64, 90])
            self.assertEqual({c['click'] for c in s['cols']} | {c['orb'] and 1 for c in s['cols']}, {None})
        self.assertNotIn('Жезл', self.skill(self.view(plan), 'k')[1].get('fact') or '')

    def view(self, plan, events=(), marks=()):
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100 + 100 * i, 'code': s['zone'], 'level': i + 1, 'name': s['zone'], 'seed': 1}
                      for i, s in enumerate(STEPS[:3])] + list(events)
        run.marks = [{'goal': g, 'status': st, 'ts': ts} for g, st, ts in marks]
        return core.derive(plan, run, 1000)

    def skill(self, v, gid):
        for r in v['holders']:
            for lad in [r.get('base') or {}] + (r.get('parts') or []):
                for k in ('have', 'next', 'later', 'bag'):
                    if (lad.get(k) or {}).get('id') == gid:
                        return k, lad[k]
        return None, None

    def test_the_skill_follows_the_node_in_the_log(self):
        plan = self.plan(self.raw([{'id': 'k', 'kind': 'skill', 'title': 'Келари (Kelari)', 'need': 'after'}]))
        took = [{'type': 'ascend', 'n': 1, 'ts': 250}, {'type': 'passive', 'op': 'take', 'id': KELARI, 'name': 'Бария Келари', 'ts': 260}]
        # узла нет — умения нет; рукой его не отметить; что его даёт, сказано
        where, g = self.skill(self.view(plan, marks=[('k', 2, 150)]), 'k')
        self.assertNotEqual(where, 'have')
        self.assertTrue(g['fromNode'] and g['locked'])
        self.assertIn('даёт узел восхождения «Бария Келари»', g.get('fact') or '')
        # узел взят — умение есть
        v = self.view(plan, took)
        where, g = self.skill(v, 'k')
        self.assertEqual((where, g['nodeName']), ('have', 'Бария Келари'))
        # раздел восхождения: два очка, один узел взят — брать «Обман Келари»
        a = v['ascendancy']
        self.assertEqual((a['points'], a['free'], a['next'], a['have']), (2, 1, [DECEPTION], [KELARI]))
        self.assertEqual([r['ascend'] for r in a['nodes']], [1, 1, 2, 2])
        # узел сняли — умения снова нет
        where, _ = self.skill(self.view(plan, took + [{'type': 'passive', 'op': 'drop', 'id': KELARI, 'ts': 300}]), 'k')
        self.assertNotEqual(where, 'have')

    def test_a_skill_of_a_node_outside_the_plan_is_shown(self):
        plan = self.plan(self.raw(nodes=(KELARI, DECEPTION)))
        v = self.view(plan, [{'type': 'ascend', 'n': 1, 'ts': 250}, {'type': 'passive', 'op': 'take', 'id': RUZHAN, 'ts': 260}])
        rows = [x for x in v['itemSkills'] if x.get('node')]
        self.assertEqual([(x['skill'], x['node']) for x in rows], [('Ruzhan, the Blazing Sword', 'Бария Ружана')])

    # --- язык страницы ------------------------------------------------------------------------------------------------
    def test_the_node_name_is_in_the_page_language(self):
        """Язык страницы не русский: название узла восхождения — на нём (таблицы игры языка страницы по id узла, names-<язык>;
        нет там — английское) в строке цели «даёт узел восхождения «…»», на плашке «от восхождения: …», у умения взятого
        узла, которого нет в плане, и в проверке билда. В плане и в расчёте — id узла; по-русски всё как было."""
        import i18n
        plan = self.plan(self.raw([{'id': 'k', 'kind': 'skill', 'title': 'Келари (Kelari)', 'need': 'after'},
                                   {'id': 'r', 'kind': 'skill', 'title': 'Навира, Последний мираж (Navira, the Last Mirage)',
                                    'need': 'after'}]))
        k = next(g for g in plan['goals'] if g['id'] == 'k')
        self.assertEqual((k['fromNode'], k['grantNode'].nid, k['grantNode']), (KELARI, KELARI, 'Бария Келари'))
        bare = self.view(plan)                                                     # узла нет: строка цели говорит, какой его даёт
        took = self.view(plan, [{'type': 'ascend', 'n': 1, 'ts': 250},             # узел взят: плашка у умения
                                {'type': 'passive', 'op': 'take', 'id': KELARI, 'name': 'Бария Келари', 'ts': 260}])
        other = self.view(self.plan(self.raw(nodes=(KELARI, DECEPTION))), [{'type': 'ascend', 'n': 1, 'ts': 250},
                                                                         {'type': 'passive', 'op': 'take', 'id': RUZHAN, 'ts': 260}])
        found = buildcheck.run(self.cat, plan, {}, None)         # Навиры план не берёт: замечание называет её узел
        en = {KELARI: 'Barya of Kelari', RUZHAN: 'Barya of Ruzhan', NAVIRA: 'Barya of Navira'}
        langs = [x['code'] for x in i18n.languages() if x['code'] != i18n.SOURCE]
        self.assertEqual(len(langs), 9)          # восемь языков и турецкий (у игры — с 1.0)
        for lang in langs:
            pack = gamedata.names_pack(self.cat, lang)
            names = i18n.Names(lang, self.cat, None, pack)
            want = {nid: ((pack or {}).get('nodes') or {}).get(nid) or e for nid, e in en.items()} if lang != 'en' else en
            page = lambda data: i18n.render(data, lang, names, plain=True)        # noqa: E731 — «Игра»
            fact = self.skill(page(bare), 'k')[1]['fact']
            self.assertIn(want[KELARI], fact, lang)
            self.assertEqual(self.skill(page(took), 'k')[1]['nodeName'], want[KELARI], lang)
            self.assertEqual([x['node'] for x in page(other)['itemSkills'] if x.get('node')], [want[RUZHAN]], lang)
            texts = [f['text'] for f in i18n.render(found, lang, names) if f.get('goal') == 'r']   # ответ редактору
            self.assertEqual(len(texts), 1, lang)
            self.assertIn(want[NAVIRA], texts[0], lang)
            self.assertNotIn('Бария', fact + texts[0], lang)
        de = i18n.Names('de', self.cat, None, gamedata.names_pack(self.cat, 'de'))
        self.assertIn('gewährt vom Aszendenzknoten „Barya von Kelari“', self.skill(i18n.render(bare, 'de', de, plain=True), 'k')[1]['fact'])
        self.assertEqual(self.skill(i18n.render(took, 'de', de, plain=True), 'k')[1]['nodeName'], 'Barya von Kelari')
        # по-русски — как было: названия из таблиц игры русского клиента
        self.assertIs(i18n.render(took, i18n.SOURCE), took)
        self.assertEqual(self.skill(took, 'k')[1]['nodeName'], 'Бария Келари')
        self.assertIn('даёт узел восхождения «Бария Келари»', self.skill(bare, 'k')[1]['fact'])


if __name__ == '__main__':
    unittest.main()
