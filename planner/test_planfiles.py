# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка плана из частей: маршрут и билд. Запуск: python -m unittest planner.test_planfiles"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import buildplan  # noqa: E402
import core  # noqa: E402
import planfiles  # noqa: E402
import routeplan  # noqa: E402
import server  # noqa: E402
import treeplan  # noqa: E402
from test_planlib import text as planlib_text  # noqa: E402

ROUTE = {
    'version': 2, 'id': 'campaign',
    'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки', 'target': '11:00', 'filter': 'f1', 'filterName': 'Первый',
               'notes': []},
              {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл', 'target': '5:30', 'notes': ['Точка'], 'touch': ['G1_town']}],
    'goals': [{'id': 'boss-miller', 'kind': 'boss', 'title': 'Мельник', 'must': True, 'need': 'riverbank'},
              {'id': 'hero-3', 'group': 'Уровень', 'title': '3 уровень героя', 'reach': 3, 'need': 'clearfell'}],
}
BUILD = {
    'version': 2, 'title': 'Герой', 'routeId': 'campaign',
    'slots': [{'id': 'weapon', 'name': 'Оружие'}],
    'goals': [{'id': 'bow', 'slot': 'weapon', 'title': 'Самострел', 'need': 'clearfell'},
              {'id': 'bomb', 'kind': 'skill', 'group': 'Навыки', 'title': 'Бомба', 'need': 'clearfell'},
              {'id': 'gold', 'kind': 'resource', 'group': 'Ресурсы', 'title': 'Золото', 'need': 'clearfell'}],
}
MANIFEST = {'version': 2, 'route': 'routes/campaign.json', 'build': 'builds/hero.json', 'groups': ['Уровень', 'Ресурсы', 'Навыки']}
LOG = '\n'.join([
    '2026/11/11 20:07:03 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
    '2026/11/11 20:07:03 1 a [INFO Client 1] [SCENE] Set Source [Берег реки]',
    '2026/11/11 20:10:55 1 a [DEBUG Client 1] Generating level 2 area "G1_2" with seed 5',
    '2026/11/11 20:10:56 1 a [INFO Client 1] [SCENE] Set Source [Клирфелл]',
]) + '\n'

# Как план записывают другие программы
LAYOUTS = {
    'отступ 2': lambda x: json.dumps(x, ensure_ascii=False, indent=2) + '\n',
    'отступ 4': lambda x: json.dumps(x, ensure_ascii=False, indent=4),
    'табуляция, строки Windows': lambda x: json.dumps(x, ensure_ascii=False, indent='\t').replace('\n', '\r\n') + '\r\n',
    'одна строка': lambda x: json.dumps(x, ensure_ascii=False),
    'одна строка без пробелов': lambda x: json.dumps(x, separators=(',', ':')),
}


class ComposeTest(unittest.TestCase):
    def test_plan_from_two_parts(self):
        raw, notes = planfiles.compose(MANIFEST, ROUTE, BUILD)
        self.assertEqual(notes, [])
        # шаги — шаги маршрута как они записаны: фильтр шага и его название — поля самого шага
        self.assertEqual([s['id'] for s in raw['steps']], ['riverbank', 'clearfell'])
        self.assertEqual(raw['steps'][0], ROUTE['steps'][0])
        self.assertEqual((raw['steps'][1]['target'], raw['steps'][1]['touch']), ('5:30', ['G1_town']))
        # цели — билда, потом маршрута; разделы — из билда; фильтров с названиями здесь нет — их даёт игра (сервер)
        self.assertEqual([g['id'] for g in raw['goals']], ['bow', 'bomb', 'gold', 'boss-miller', 'hero-3'])
        self.assertEqual((raw['title'], 'filters' in raw, raw['slots'][0]['id']), ('Герой', False, 'weapon'))
        self.assertEqual(raw['groupOrder'], ['Уровень', 'Ресурсы', 'Навыки'])
        plan, problems = core.norm_plan(raw)
        self.assertEqual(problems, [])
        # части не меняются оттого, что из них собрали план
        raw['steps'][0]['name'] = 'другое'
        self.assertEqual(ROUTE['steps'][0]['name'], 'Берег реки')

    def test_group_order_comes_from_the_table_of_contents(self):
        """Порядок групп на странице задан в оглавлении, а не местом цели в файле."""
        raw, _ = planfiles.compose(MANIFEST, ROUTE, BUILD)
        plan, _ = core.norm_plan(raw)
        view = core.derive(plan, core.Run(), 0)
        self.assertEqual([g['name'] for g in view['groups']], ['Уровень', 'Ресурсы', 'Навыки'])
        # без оглавления — как раньше: по первой цели каждой группы; не названная группа встаёт следом
        raw, _ = planfiles.compose({}, ROUTE, BUILD)
        self.assertEqual([g['name'] for g in core.derive(core.norm_plan(raw)[0], core.Run(), 0)['groups']],
                         ['Навыки', 'Ресурсы', 'Уровень'])
        raw, _ = planfiles.compose({'groups': ['Уровень', 'Пустая']}, ROUTE, BUILD)
        self.assertEqual([g['name'] for g in core.derive(core.norm_plan(raw)[0], core.Run(), 0)['groups']],
                         ['Уровень', 'Навыки', 'Ресурсы'])

    def test_what_does_not_fit_is_said(self):
        # раздел steps в файле билда, записанном раньше (проверки шага), не читается вовсе
        build = dict(BUILD, routeId='other', steps={'nowhere': {'gate': {'title': 'Перед боссом', 'goals': ['bow']}}})
        raw, notes = planfiles.compose(MANIFEST, ROUTE, build)
        self.assertEqual(notes, ['Билд написан для маршрута «other», а подключён «campaign»'])
        self.assertEqual(['gate' in s for s in raw['steps']], [False, False])
        self.assertTrue(planfiles.is_manifest(MANIFEST))
        self.assertFalse(planfiles.is_manifest({'steps': [], 'goals': []}))
        self.assertFalse(planfiles.is_manifest({'route': 'r.json'}))


class WriteTest(unittest.TestCase):
    """Раздел записывается в файл плана, как бы тот ни был записан. До 26.12.2026 в план, который другая программа сохранила одной строкой или с отступом
    в четыре пробела, со страницы записывались только название и герой."""
    TREE = {'phases': [{'id': 't', 'name': 'Дерево', 'nodes': [{'id': 'a', 'name': 'Урон "чар"'}, {'id': 'b', 'name': 'Мана'}]}]}
    WHOLE = dict(BUILD, hero={'class': 'Witch'}, statDefs=[{'id': 'st_a', 'name': 'Моё', 'lines': ['x']}], stages=[{'id': 'start', 'name': 'Старт'}],
                 tree=TREE, atlas=TREE, ascendancy=TREE)

    def test_every_section_of_any_file(self):
        """Записан один раздел: остальные целы знак в знак, файл остаётся одной строкой или со своим отступом, а та же запись ещё раз ничего не меняет."""
        rows = [{'id': 'new', 'name': 'Новая: [{"}]', 'n': [1, {'a': None}]}, {'id': 'two'}]
        tree = {'attr': 'int', 'phases': [dict(self.TREE['phases'][0], name='Другое'), {'id': 'empty', 'nodes': []}]}
        part = lambda text, key, value: buildplan.render_sections(text, {key: value})          # noqa: E731
        trees = lambda text, key, value: treeplan.splice(text, value, key)                     # noqa: E731
        edits = [(self.WHOLE, k, v, part) for k, v in (('title', 'Другой'), ('hero', {'class': 'Monk'}), ('statDefs', rows), ('slots', []), ('stages', rows),
                                                       ('goals', [BUILD['goals'][2], rows[0], BUILD['goals'][0]]), ('goals', []))]
        edits += [(self.WHOLE, k, tree, trees) for k in buildplan.TREES]
        edits += [(ROUTE, 'steps', [dict(ROUTE['steps'][1], target='7:00'), ROUTE['steps'][0]], lambda text, key, value: routeplan.splice_steps(text, value)),
                  (ROUTE, 'goals', ROUTE['goals'][1:], part)]
        for name, dump in LAYOUTS.items():
            for data, key, value, write in edits:
                for was in (data, {k: v for k, v in data.items() if k != key}):               # раздел в файле есть — и его там ещё нет
                    with self.subTest(name, key=key, new=key not in was):
                        text = dump(was)
                        got = write(text, key, value)
                        now, others = json.loads(got), [k for k in was if k != key]
                        self.assertEqual((now, [k for k in now if k != key]), (dict(was, **{key: value}), others))
                        for k in others:
                            self.assertIn(dump({k: was[k]}).strip()[1:-1].strip(), got)
                        self.assertEqual(write(got, key, value), got)
                        lines, unit = got.rstrip().split('\r\n' if '\r\n' in text else '\n'), re.search(r'\s*$', text[:text.index('"')]).group().strip('\r\n')
                        self.assertEqual(len(lines) > 1, '\n' in text.strip())
                        self.assertEqual(got.count('\r\n'), got.count('\n') if '\r\n' in text else 0)
                        for line in lines:
                            self.assertRegex(line, r'^(%s)*[^\s]' % unit)

    def test_how_it_looks(self):
        """Запись — одна строка, как пишет программа сама; отступ — файла. Цель, которая не менялась, остаётся, как была написана."""
        text = LAYOUTS['отступ 4'](self.WHOLE)
        got = treeplan.splice(buildplan.render_sections(text, {'stages': [{'id': 'a'}, {'id': 'b'}], 'goals': [BUILD['goals'][1], {'id': 'new'}]}), self.TREE)
        self.assertIn('    "stages": [\n        {"id": "a"},\n        {"id": "b"}\n    ],\n    "tree": {\n        "phases": [\n            '
                      '{"id": "t", "name": "Дерево", "nodes": [\n                {"id": "a", "name": "Урон \\"чар\\""},\n', got)
        self.assertIn('    "goals": [\n        {\n            "id": "bomb",\n            "kind": "skill",\n            "group": "Навыки",\n            '
                      '"title": "Бомба",\n            "need": "clearfell"\n        },\n        {"id": "new"}\n    ],\n', got)
        self.assertEqual(buildplan.render_sections(text, {'title': self.WHOLE['title'], 'hero': self.WHOLE['hero'], 'goals': self.WHOLE['goals']}), text)
        text = LAYOUTS['одна строка без пробелов']({'title': 'x', 'goals': [{'id': 'a', 'n': 1}, {'id': 'b', 'n': 2}]})
        self.assertEqual(buildplan.render_sections(text, {'stages': [], 'goals': [{'id': 'b', 'n': 2}, {'id': 'c', 'n': 3}]}),
                         '{"title":"x","goals":[{"id":"b","n":2},{"id": "c", "n": 3}],"stages": []}')

    def test_a_section_of_another_kind(self):
        """На месте раздела в файле другое — что это, программа не знает и не затирает: отказ. Наверху файла не объект — тоже."""
        for key, value, write in (('stages', [], lambda text: buildplan.splice(text, 'stages', [])), ('goals', [], lambda text: buildplan.splice_goals(text, [])),
                                  ('tree', {'phases': []}, lambda text: treeplan.splice(text, {'phases': []})),
                                  ('steps', [], lambda text: routeplan.splice_steps(text, []))):
            for data in ({'title': 'x', key: 'другое'}, {'title': 'x', key: [] if isinstance(value, dict) else {}}, {}, [], [{key: value}]):
                with self.subTest(key, data=data), self.assertRaisesRegex(ValueError, '^раздел «%s» записан непривычно — править его' % key):
                    write(json.dumps(data))


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'Client.txt').write_text(LOG, encoding='utf-8')
        self.write('plan.json', MANIFEST)
        self.write('routes/campaign.json', ROUTE)
        self.write('builds/hero.json', BUILD)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data, when=None):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding='utf-8')
        if when:
            os.utime(path, (when, when))
        return path

    def start(self):
        app = server.App(self.root / 'Client.txt', self.root / 'plan.json', self.root / 'runs')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        return app

    def test_server_reads_the_parts_and_notices_changes(self):
        app = self.start()
        v = app.view()
        self.assertEqual((v['planError'], v['planProblems'], v['planTitle'], v['step']['id']), (None, [], 'Герой', 'clearfell'))
        self.assertEqual([c['target'] for c in v['cards']], [660, 330])     # цель по времени — из шага маршрута
        self.assertFalse(app.load_plan())                       # ничего не менялось
        # правка билда подхватывается без перезапуска — как раньше правка единственного файла
        self.write('builds/hero.json', dict(BUILD, title='Другой герой'), when=4102444800)
        self.assertTrue(app.load_plan())
        self.assertEqual(app.view()['planTitle'], 'Другой герой')
        # то же с маршрутом; название фильтра шага, когда игра его не знает, — то, что шаг записал
        self.assertEqual(app.plan['filters']['f1']['name'], 'Первый')
        renamed = [dict(ROUTE['steps'][0], filterName='Другое имя')] + ROUTE['steps'][1:]
        self.write('routes/campaign.json', dict(ROUTE, steps=renamed), when=4102444801)
        self.assertTrue(app.load_plan())
        self.assertEqual(app.plan['filters']['f1']['name'], 'Другое имя')
        self.write('routes/campaign.json', dict(ROUTE, steps=ROUTE['steps'][:1]), when=4102444802)
        self.assertTrue(app.load_plan())
        self.assertEqual(app.view()['planProblems'][0], 'Цель «bow»: нет шага «clearfell»')

    def test_a_plan_saved_by_another_program(self):
        """Правка каждого раздела со страницы записывается, как бы ни были записаны файлы, и план выходит один и тот же."""
        build = {k: v for k, v in WriteTest.WHOLE.items() if k not in ('statDefs', *buildplan.TREES)}
        saved = {}
        for name, dump in {'как пишет программа': lambda x: planlib_text(x), **LAYOUTS}.items():
            files = [self.write('routes/campaign.json', dump(ROUTE)), self.write('builds/hero.json', dump(build))]
            app = self.start()
            if not app.catalog or not app.catalog.get('stats'):
                self.skipTest('каталог данных игры не собран')
            with app.cond:
                v = app.build_view()
                steps = [dict(v['route']['steps'][0], target='7:30'), *v['route']['steps'][1:]]
                got = app.save_build({
                    'title': 'Другой', 'hero': {'class': 'Monk'}, 'statDefs': [{'id': 'st_mine', 'name': 'Моё', 'lines': ['fire_damage_+%']}],
                    'stages': [dict(v['stages'][0], name='Начало')], 'goals': v['goals'][1:], 'route': {'steps': steps, 'goals': v['route']['goals'][1:]},
                    'atlas': {'versions': [{'id': 'maps', 'name': 'Карты', 'nodes': []}]}})
            with self.subTest(name):
                self.assertEqual(got, (True, []))
            saved[name] = [json.loads(p.read_text(encoding='utf-8')) for p in files]
        route, build = saved['как пишет программа']
        self.assertEqual((route['steps'][0]['target'], build['title'], build['stages'][0]['name'], [p['id'] for p in build['atlas']['phases']], len(build['goals'])),
                         ('7:30', 'Другой', 'Начало', ['maps'], 2))
        for name, files in saved.items():
            self.assertEqual(files, [route, build], name)

    def test_old_table_of_contents_with_the_personal_part(self):
        """Оглавление прежнего вида называет личное: файл личного не читается, а план говорит, что строку пора убрать."""
        self.write('plan.json', dict(MANIFEST, profile='profiles/main.json'))
        self.write('profiles/main.json', {'version': 2, 'steps': {'riverbank': {'filter': 'other'}}})
        app = self.start()
        self.assertEqual(app.plan_problems, ['Личное больше не читается: фильтр — поле шага маршрута. Уберите из plan.json строку «profile»'])
        self.assertEqual(app.plan['steps'][0]['filter'], 'f1')

    def test_broken_part_keeps_the_previous_plan(self):
        app = self.start()
        self.write('builds/hero.json', '{ это не json', when=4102444800)
        self.assertTrue(app.load_plan())
        self.assertEqual(app.plan_error, 'План не прочитан, показан прежний: файл билда не читается (builds/hero.json): ошибка в строке 1, знак 3')
        self.assertEqual(app.view()['planTitle'], 'Герой')        # показан прежний план
        (self.root / 'builds' / 'hero.json').unlink()
        self.assertTrue(app.load_plan())
        self.assertIn('нет файла билда: builds/hero.json', app.plan_error)
        # файл вернулся — план снова читается
        self.write('builds/hero.json', BUILD, when=4102444900)
        self.assertTrue(app.load_plan())
        self.assertIsNone(app.plan_error)
        # часть вне папки плана не читается
        self.write('plan.json', dict(MANIFEST, build='../hero.json'), when=4102444901)
        self.assertTrue(app.load_plan())
        self.assertIn('лежит вне папки плана', app.plan_error)

    def test_single_file_plan_still_works(self):
        raw, _ = planfiles.compose(MANIFEST, ROUTE, BUILD)
        self.write('plan.json', raw, when=4102444800)
        app = self.start()
        self.assertEqual((app.plan_error, app.view()['planTitle'], app._plan_parts), (None, 'Герой', []))


if __name__ == '__main__':
    unittest.main()
