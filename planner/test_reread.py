# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Файл сменили, заняли или убрали, пока программа его читала: прочитанным он не считается, и следующий проход читает его снова.

Запуск: python -m unittest planner.test_reread
"""
import contextlib
import io
import itertools
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import buildplan  # noqa: E402
import landmarks  # noqa: E402
import planfiles  # noqa: E402
import planlib  # noqa: E402
from test_planlib import ROUTE, Lib, build, text  # noqa: E402
from test_refusals import held  # noqa: E402

CHANGED = 'План изменился после того, как эта страница его открыла'


def route(name):
    """Маршрут, первый шаг которого назван name; босс — ссылкой на справочник игры."""
    first, *rest = ROUTE['steps']
    return dict(ROUTE, steps=[dict(first, name=name), *rest], goals=[*ROUTE['goals'], {'id': 'boss-miller', 'need': 'clearfell'}])


def book(boss):
    return {'version': 1, 'landmarks': [{'id': 'boss-miller', 'kind': 'boss', 'zone': 'G1_2', 'title': boss + ' (The Miller)', 'must': True}]}


@contextlib.contextmanager
def once(owner, name, before=None, after=None):
    """Когда программа в первый раз зовёт owner.name, случается before — перед самым вызовом, after — сразу после него."""
    real, first = getattr(owner, name), [True]

    def call(*args, **more):
        now = first and first.pop()
        if now and before:
            before()
        got = real(*args, **more)
        if now and after:
            after()
        return got
    with mock.patch.object(owner, name, call):
        yield


@contextlib.contextmanager
def unread(path, how, nth=1):
    """Файл path не даётся программе, когда она читает его в nth-й раз: 'busy' — его держит другая программа, 'gone' — его нет. Сразу
    после этого он на месте, тот же и с тем же временем."""
    real, left = Path.read_text, [nth]

    def read(self, *args, **more):
        left[0] -= self == path
        if self != path or left[0]:
            return real(self, *args, **more)
        if how == 'busy':
            with held(path):
                return real(self, *args, **more)
        away = path.with_name('away')
        os.replace(path, away)
        try:
            return real(self, *args, **more)
        finally:
            os.replace(away, path)
    with mock.patch.object(Path, 'read_text', read):
        yield


class Files(Lib):
    """План из трёх файлов и справочник игры. Время у каждой записи своё: у двух записей подряд оно бывает одним."""

    def setUp(self):
        super().setUp()
        self.clock = itertools.count(4102444800)
        folder = self.plan('dov', 'Первый')
        self.manifest, self.route, self.build = (folder / name for name in ('plan.json', 'route.json', 'build.json'))
        self.marks = self.root / 'knowledge' / 'landmarks.json'
        self.marks.parent.mkdir()
        self.names = json.loads(self.manifest.read_text(encoding='utf-8'))
        self.first()
        self.app = self.start(knowledge_dir=self.marks.parent)

    def put(self, path, data):
        path.write_text(text(data), encoding='utf-8')
        now = next(self.clock)
        os.utime(path, (now, now))

    def first(self):
        """Все файлы — первые; оглавления это касается последним."""
        self.put(self.marks, book('Мельник'))
        self.put(self.route, route('Берег'))
        self.put(self.build, build('Первый'))
        self.put(self.manifest, self.names)

    def shown(self):
        """План в памяти программы: (первый шаг, название билда, босс)."""
        plan = self.app.plan
        return plan['steps'][0]['name'], plan['title'], next((g['title'].split(' (')[0] for g in plan['goals'] if g['id'] == 'boss-miller'), None)

    @contextlib.contextmanager
    def passes(self):
        """Чтение плана — по одному проходу: read() отвечает, узнала ли страница новое; said — строки журнала; reads — сколько раз
        прочитаны части плана."""
        self.reads, said = 0, io.StringIO()
        real = planfiles.read_parts

        def count(path, raw):
            self.reads += 1
            return real(path, raw)
        with mock.patch.object(planfiles, 'read_parts', count), contextlib.redirect_stdout(said), self.app.cond:
            yield self.app.load_plan, lambda: [s for s in said.getvalue().splitlines() if s.startswith('plan ')]


WAS = ('Берег', 'Первый', 'Мельник')


class PlanTest(Files):
    def test_a_file_changed_while_the_plan_was_read(self):
        """Файл прочитан, и тут его сменили: до конца чтения — прежний план, следующий проход читает новый, а дальше читать нечего. С
        отметкой времени, взятой после чтения, новый файл считался прочитанным, и прежний план стоял до перезапуска."""
        other = self.build.with_name('other.json')
        self.put(other, route('Чужой берег'))
        for path, data, want in ((self.route, route('Новый берег'), ('Новый берег', 'Первый', 'Мельник')), (self.build, build('Второй'), ('Берег', 'Второй', 'Мельник')),
                                 (self.marks, book('Кузнец'), ('Берег', 'Первый', 'Кузнец')),
                                 (self.manifest, dict(self.names, route='other.json'), ('Чужой берег', 'Первый', 'Мельник'))):
            self.first()
            with self.subTest(path.name), once(landmarks, 'load', after=lambda: self.put(path, data)), self.passes() as (read, _):
                self.assertEqual((read(), self.shown()), (True, WAS))
                self.assertEqual((read(), self.shown()), (True, want))
                self.assertEqual((read(), read(), self.reads), (False, False, 2))

    def test_every_plan_is_read_once(self):
        """Программа запущена, оглавление назвало другой маршрут: какие части читать, видно только из оглавления, но дважды план не читается."""
        with self.passes() as (read, _):
            self.app = self.start(knowledge_dir=self.marks.parent)
            self.assertEqual((self.shown(), self.reads), (WAS, 1))
        self.put(self.build.with_name('other.json'), route('Чужой берег'))
        self.put(self.manifest, dict(self.names, route='other.json'))
        with self.passes() as (read, _):
            self.assertEqual(([read() for _ in range(4)], self.shown()[0], self.reads), ([True, False, False, False], 'Чужой берег', 1))

    def test_the_program_rewrote_the_file_itself(self):
        """Этапы прежнего вида программа переводит в файле: своё она прочтёт ещё раз, и на этом всё — второй записи и второй копии нет.
        А билд, который другая программа сменила перед самой записью, не потерян и показан."""
        old = [{'id': 'start', 'name': 'Кампания', 'stats': ['life']}]
        for theirs, title in ((None, 'Первый'), (lambda: self.put(self.build, dict(build('Чужая правка'), stages=old)), 'Чужая правка')):
            self.put(self.build, dict(build('Первый'), stages=old))
            with (self.subTest(title), once(self.app, 'write_upgraded', before=theirs), self.passes() as (read, _),
                  mock.patch.object(buildplan, 'write_text', wraps=buildplan.write_text) as wrote):
                self.assertTrue(read())
                mine = self.build.read_bytes(), self.build.stat().st_mtime_ns
                self.assertIsInstance(json.loads(mine[0])['stages'][0]['stats'], dict)
                again = [read() for _ in range(5)]
                self.assertEqual((again[1:], self.reads <= 2, self.shown()[1]), ([False] * 4, True, title))
                self.assertEqual((self.build.read_bytes(), self.build.stat().st_mtime_ns, wrote.call_count), (*mine, 1))

    @unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
    def test_a_file_busy_or_gone_while_the_plan_was_read(self):
        """Файл только что был на месте, а прочесть его не дали — и сразу вернули прежним: показан прежний план целиком, с боссами,
        причина названа, а следующий проход читает план снова."""
        want = {self.manifest: WAS, self.route: ('Новый берег', 'Первый', 'Мельник'), self.build: ('Берег', 'Второй', 'Мельник'),
                self.marks: ('Берег', 'Первый', 'Кузнец')}
        for path, data in ((self.manifest, dict(self.names, groups=['Навыки'])), (self.route, route('Новый берег')), (self.build, build('Второй')),
                           (self.marks, book('Кузнец'))):
            for how in ('busy', 'gone'):
                self.first()
                with self.subTest(path.name, how=how), self.passes() as (read, said):
                    read()
                    self.put(path, data)
                    with unread(path, how, 2 if path == self.manifest else 1):      # оглавление сначала читает проверка, не занято ли оно
                        self.assertEqual((read(), self.shown()), (True, WAS))
                    self.assertIn(path.name, str(self.app.plan_error))
                    self.assertIn('показан прежний', str(self.app.plan_error))
                    self.assertEqual((read(), self.shown(), self.app.plan_error), (True, want[path], None))
                    self.assertEqual((read(), len(said()) <= 1), (False, True), said())

    @unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
    def test_a_file_that_stays_away(self):
        """Файла нет или он занят надолго: сказано один раз, и страница, и журнал не повторяют это каждые полсекунды. Части, которой нет,
        программа не ищет заново, пока она не появится."""
        away = self.route.with_name('away')
        self.put(self.route, route('Новый берег'))
        os.replace(self.route, away)
        with self.passes() as (read, said):
            self.assertEqual(([read() for _ in range(5)], self.reads, self.shown(), len(said())), ([True] + [False] * 4, 1, WAS, 0))
            self.assertIn('нет файла маршрута', str(self.app.plan_error))
            os.replace(away, self.route)
            self.assertEqual((read(), self.shown(), self.app.plan_error), (True, ('Новый берег', 'Первый', 'Мельник'), None))
        for path, data, want in ((self.marks, book('Кузнец'), ('Новый берег', 'Первый', 'Кузнец')), (self.build, build('Второй'), ('Новый берег', 'Второй', 'Кузнец'))):
            was = self.shown()
            self.put(path, data)
            with self.subTest(path.name), self.passes() as (read, said):
                with held(path):
                    self.assertEqual(([read() for _ in range(5)], self.shown(), len(said())), ([True] + [False] * 4, was, 1), said())
                    self.assertIn('нет доступа к «%s»' % path.name, str(self.app.plan_error))
                self.assertEqual((read(), self.shown(), self.app.plan_error, read()), (True, want, None, False))

    def test_no_reference_is_not_a_trouble(self):
        """Справочника игры нет совсем — план работает без него, как и прежде; появится — прочтётся."""
        self.marks.unlink()
        with self.passes() as (read, _):
            self.assertEqual((read(), self.shown(), self.app.plan_error, read()), (True, ('Берег', 'Первый', None), None, False))
            self.put(self.marks, book('Кузнец'))
            self.assertEqual((read(), self.shown(), read()), (True, ('Берег', 'Первый', 'Кузнец'), False))


class PageTest(Files):
    """Редактор плана: страница присылает запись с отпечатком файлов, какими она их прочла; с чужим отпечатком запись затёрла бы правку,
    которой страница не видела."""

    def setUp(self):
        super().setUp()
        if not self.app.catalog or not self.app.catalog.get('stats'):
            self.skipTest('каталог данных игры не собран')

    def view(self, pid=''):
        with self.app.cond, self.app.editing(pid):
            return self.app.build_view()

    def save(self, stamp, title):
        ok, answer = self.app.save_page('', {'stamp': stamp, 'title': title})
        return ok, json.loads(answer)

    def filed(self):
        return json.loads(self.build.read_text(encoding='utf-8'))['title']

    def refused(self, stamp):
        """Запись с этим отпечатком не принята, и файл остаётся чужим."""
        ok, answer = self.save(stamp, 'Мой')
        self.assertFalse(ok)
        self.assertIn(CHANGED, answer['problems'][0])
        self.assertEqual(self.filed(), 'Чужая правка')

    def test_the_page_gets_the_plan_of_its_print(self):
        """Билд только что сменили, цикл его ещё не прочёл, а страницу открыли: план на ней — из новых файлов, как и отпечаток. Обычный запрос
        страницы плана не называет: это план героя."""
        for pid in ('', 'dov'):
            title = 'Новый ' + pid
            self.put(self.build, build(title))
            with self.subTest(pid):
                got = self.view(pid)
                self.assertEqual((got['title'], got['buildTitle'], got['stamp']), (title, title, self.app.plan_stamp()))

    def test_the_run_page_hears_of_it(self):
        """План героя первым прочёл запрос редактора, а не цикл: «Игра» узнаёт о нём тогда же — цикл нового уже не увидит."""
        for pid in ('', 'dov'):
            self.put(self.build, build('Новый ' + pid))
            with self.subTest(pid):
                was = self.app.state_version
                self.view(pid)
                self.assertGreater(self.app.state_version, was)
                with self.app.cond:
                    self.assertFalse(self.app.load_plan())

    def test_a_file_changed_twice(self):
        """Второй раз файл сменили, пока запрос страницы перечитывал план: план на странице — из тех же файлов, что и отпечаток."""
        self.put(self.build, build('Второй'))
        with once(landmarks, 'load', after=lambda: self.put(self.build, build('Чужая правка'))):
            got = self.view()
        self.assertEqual((got['title'], got['buildTitle'], got['stamp']), ('Чужая правка', 'Чужая правка', self.app.plan_stamp()))

    def test_a_file_changed_while_the_page_was_built(self):
        with once(buildplan, 'describe', after=lambda: self.put(self.build, build('Чужая правка'))):
            stamp = self.view()['stamp']
        self.refused(stamp)

    @unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
    def test_a_file_changed_while_the_edit_was_checked(self):
        """Отпечаток сошёлся, а пока правка проверялась, файл сменили или заняли: она не записана, и сказано почему."""
        stamp = self.view()['stamp']
        with once(self.app, 'plan_with', after=lambda: self.put(self.build, build('Чужая правка'))):
            self.refused(stamp)
        stamp, busy = self.view()['stamp'], held(self.route)
        with contextlib.redirect_stdout(io.StringIO()), once(self.app, 'plan_with', after=busy.__enter__):
            ok, answer = self.save(stamp, 'Мой')
        busy.__exit__(None, None, None)
        self.assertEqual((ok, self.filed()), (False, 'Чужая правка'))
        self.assertIn('нет доступа к «route.json»', answer['problems'][0])
        self.assertEqual((self.save(stamp, 'Мой')[0], self.filed()), (True, 'Мой'))

    def test_a_file_changed_right_after_the_page_was_saved(self):
        """Правка записана, программа перечитывает план, и в это время файл меняют: отпечаток в ответе — записанного, а не чужого."""
        with once(landmarks, 'load', after=lambda: self.put(self.build, build('Чужая правка'))):
            ok, answer = self.save(self.app.plan_stamp(), 'Мой')
        self.assertTrue(ok, answer)
        self.refused(answer['stamp'])
        # без чужих правок страница записывает дальше с этим же отпечатком, и та же запись второй раз не пишется
        with self.app.cond:
            self.app.load_plan()
        body = {'stamp': self.app.plan_stamp(), 'title': 'Мой'}
        first, again = (json.loads(self.app.save_page('', body)[1]) for _ in range(2))
        self.assertEqual((first['ok'], again['ok'], first['stamp'], again['stamp']), (True, True, self.app.plan_stamp(), self.app.plan_stamp()))
        self.assertEqual((self.save(again['stamp'], 'Мой второй')[0], self.filed()), (True, 'Мой второй'))


class OtherFilesTest(Files):
    """Та же ошибка в других местах, где программа помнит время файла."""

    def test_the_row_of_the_list(self):
        """Оглавление сменили после того, как список планов его прочёл: строка плана собирается заново."""
        uid = lambda: self.app.library()[0]['uid']                              # noqa: E731
        self.put(self.manifest, dict(self.names, uid='second'))
        with once(planlib, 'stamp', before=lambda: self.put(self.manifest, dict(self.names, uid='third'))):
            self.assertEqual(uid(), 'second')
        self.assertEqual(uid(), 'third')

    def test_the_tree_map(self):
        """Карту дерева на языке игры страница получает с названиями узлов: собранное помнится, пока файл тот же."""
        if 'de' not in ((self.app.catalog or {}).get('namePacks') or ()):
            self.skipTest('в каталоге нет названий из игры на немецком')
        path, real = self.root / 'tree.json', Path.read_bytes
        tree = lambda x: {'nodes': [['fire37', x, 0, 1, 'Volcanic Skin']]}      # noqa: E731
        at = lambda: json.loads(self.app.geo_file(path, 'de'))['nodes'][0][1]   # noqa: E731
        self.put(path, tree(1))
        todo = [path]

        def read(file):
            body = real(file)
            if file in todo:
                todo.remove(file)
                self.put(path, tree(2))
            return body
        with mock.patch.object(Path, 'read_bytes', read):
            self.assertEqual((at(), at()), (1, 2))

    @unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
    def test_the_settings_of_the_game(self):
        """Игра как раз пишет свои настройки: выбранный фильтр прочтёт следующий проход, а не следующая их запись."""
        path = self.root / 'poe2_production_Config.ini'
        path.write_text('[UI]\nitem_filter=f1\n', encoding='utf-8')
        app = self.start(config_path=path)
        with app.cond:
            self.assertEqual((app.load_config(), app.selected_filter), (True, 'f1'))
            path.write_text('[UI]\nitem_filter=f2\n', encoding='utf-8')
            os.utime(path, (4102444800, 4102444800))
            with held(path):
                self.assertEqual((app.load_config(), app.selected_filter), (False, 'f1'))
            self.assertEqual((app.load_config(), app.selected_filter, app.load_config()), (True, 'f2', False))


if __name__ == '__main__':
    unittest.main()
