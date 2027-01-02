# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Строки «Игры» о файлах со словами игрока — испорчен, не записывается — и «Журнал программы» в «Настройках».

Запуск: python -m unittest planner.test_keptlines
"""
import contextlib
import io
import json
import os
import re
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import appsettings  # noqa: E402
import keepfile  # noqa: E402
import server  # noqa: E402
import test_page_ready as pages  # noqa: E402
from test_planlib import Lib, area, ln  # noqa: E402

A = '20261111-200703'
FULL = OSError(28, 'No space left on device')
PAGE = (Path(__file__).parent / 'static' / 'index.html').read_text(encoding='utf-8')


class LinesTest(Lib):
    def setUp(self):
        super().setUp()
        self.plan('dov', 'HC SSF · DoV', 'Druid')
        self.more_log(ln('20:12:00', ': Vesna (Тень) достигает 2 уровня'))
        self.app = self.start()
        self.app.settings_path = self.root / 'settings.json'
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(self.app, 0))
        self.port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(self.app, self.port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

    def post(self, path, body):
        """Нажатие на странице. -> принято ли."""
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path), data=json.dumps(body).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read().decode('utf-8'))['ok']
        except urllib.error.HTTPError as e:
            with e:
                return json.loads(e.read().decode('utf-8'))['ok']

    def rows(self, lang='ru'):
        with self.app.cond:
            return json.loads(self.app.view_json(lang))['kept']

    def test_all_is_well(self):
        self.assertEqual(self.rows(), [])

    def test_what_is_lost(self):
        """Файл героя — с именем героя (не названного логом — с началом забега), прочие — каждый со своим делом."""
        with self.app.cond:
            self.app.lost = {A + '.json': 5.0, '20260101-000000.json': 0, 'plans.json': 7.0, 'switches.json': 0, 'gone.json': 0, 'atlas.json': 0,
                             'settings.json': 0}
        self.assertEqual(self.rows(), [
            {'file': 'hero', 'hero': '20260101-000000.json', 'at': 0, 'lost': '20260101-000000.json'},     # забега нет ни в логе, ни в файлах
            {'file': 'hero', 'hero': 'Vesna', 'at': 5.0, 'lost': A + '.json'},
            {'file': 'atlas', 'hero': None, 'at': 0, 'lost': 'atlas.json'}, {'file': 'gone', 'hero': None, 'at': 0, 'lost': 'gone.json'},
            {'file': 'plans', 'hero': None, 'at': 7.0, 'lost': 'plans.json'}, {'file': 'settings', 'hero': None, 'at': 0, 'lost': 'settings.json'},
            {'file': 'switches', 'hero': None, 'at': 0, 'lost': 'switches.json'}])

    def test_a_hero_the_log_has_not_named(self):
        """До второго уровня журнал героя не называет: в строке о его файле — начало забега, и страницы отвечают. До 30.12.2026 с таким
        героем в журнале любая строка о пропавшем файле глушила «Игру» и окна поверх игры — и после перезапуска."""
        new = '20261111-202000'
        self.more_log(area('20:20:00', 1, 'G1_1', 'Берег реки'))
        with self.app.cond:
            self.app.poll_log()
        self.assertEqual([(r['id'], r['name']) for r in self.app.run_list()], [(A, 'Vesna'), (new, None)])
        for name, file, hero in (('plans.json', 'plans', None), (A + '.json', 'hero', 'Vesna'), (new + '.json', 'hero', '2026-11-11 20:20:00')):
            with self.app.cond:
                self.app.lost = {name: 0}
                self.app._bump()
            self.assertEqual(self.rows(), [{'file': file, 'hero': hero, 'at': 0, 'lost': name}])
            for page in ('view', 'craft', 'review', 'plans', 'build'):
                with urllib.request.urlopen('http://127.0.0.1:%d/api/%s?lang=ru' % (self.port, page)) as r:
                    self.assertEqual(r.status, 200, (name, page))

    def test_every_kept_file_has_its_line(self):
        """Файлы, которые программа ведёт, и настройки — у каждого на странице своя фраза, ни один не назван героем."""
        names = {k.path.name for k in self.app.kept.values()} | {'settings.json'}
        self.assertEqual(names - {A + '.json'}, set(server.App.KEPT_FILES))
        body = PAGE[PAGE.index('function lostText(r)'):]
        said = set(re.findall(r"r\.file === '(\w+)'", body[:body.index('\nfunction render()')]))
        self.assertEqual(said, {'hero', *server.App.KEPT_FILES.values()} - {'settings'})         # «Настройки» — последняя, без условия

    def test_the_player_removes_the_line(self):
        with self.app.cond:
            self.app.lost = {A + '.json': 5.0, 'plans.json': 0}
            appsettings.update(self.app.settings_path, lost=self.app.lost)
        self.assertTrue(self.post('/api/mark', {'lost': A + '.json'}))
        self.assertEqual([r['lost'] for r in self.rows()], ['plans.json'])
        self.assertEqual(appsettings.load(self.app.settings_path)['lost'], {'plans.json': 0})
        self.assertFalse(self.post('/api/mark', {'lost': A + '.json'}))         # её уже нет
        self.assertFalse(self.post('/api/mark', {'lost': '../settings.json'}))
        self.assertTrue(self.post('/api/mark', {'lost': 'plans.json'}))
        self.app.lost = None
        self.app.load_lost()
        self.assertEqual((self.app.lost, self.rows()), ({}, []))

    def test_nothing_can_be_written(self):
        """Диск полон: строка говорит почему; место нашлось — уходит без нажатия, а отметка — в файле."""
        real = keepfile.put
        with mock.patch.object(keepfile, 'put', side_effect=FULL), contextlib.redirect_stdout(io.StringIO()):
            with self.app.cond:
                self.app.mark('bomb', 2)
            row, = self.rows()
            self.assertEqual(row, {'say': 'Новые отметки и надетое не записываются: на диске нет места. Закроете программу — они пропадут.'})
            self.app.again()
            seen = self.app.version
            self.app.again()
            self.assertEqual(self.app.version, seen)             # ничего не изменилось — страницу не тревожим
        self.assertIs(keepfile.put, real)
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(keepfile.time, 'monotonic', return_value=1e9):
            self.app.again()
            self.app.again()
        self.assertGreater(self.app.version, seen)
        self.assertEqual(self.rows(), [])
        self.assertEqual([m['goal'] for m in json.loads(self.app._run_path().read_text(encoding='utf-8'))['marks']], ['bomb'])

    def test_a_short_failure(self):
        """Не записалось, строка уже на странице, а через полсекунды записалось: она уходит с первого же раза."""
        with mock.patch.object(keepfile, 'put', side_effect=FULL), contextlib.redirect_stdout(io.StringIO()):
            with self.app.cond:
                self.app.mark('bomb', 2)
            self.assertEqual(len(self.rows()), 1)
        seen = self.app.version
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(keepfile.time, 'monotonic', return_value=1e9):
            self.app.again()
        self.assertGreater(self.app.version, seen)
        self.assertEqual(self.rows(), [])
        seen = self.app.version
        self.app.again()
        self.assertEqual(self.app.version, seen)

    def test_the_journal(self):
        """Папку журнала открывает только окно программы, и только свою: путь от страницы не берётся."""
        shown = []
        self.app.revealer = shown.append
        self.assertFalse(self.app.settings_view()['journal'])
        self.assertFalse(self.post('/api/open', {'page': 'journal'}))
        self.app.journal = Path(r'C:\data\program.log')
        self.assertTrue(self.app.settings_view()['journal'])
        self.assertTrue(self.post('/api/open', {'page': 'journal', 'path': r'C:\Windows', 'id': 'x'}))
        self.assertEqual(shown, [self.app.journal])
        out = io.StringIO()
        with mock.patch.object(self.app, 'revealer', side_effect=OSError('no explorer')), contextlib.redirect_stdout(out):
            self.assertFalse(self.post('/api/open', {'page': 'journal'}))
        self.assertIn('journal folder not opened: no explorer', out.getvalue())

    def test_settings_are_the_same_on_both_pages(self):
        """Окно «Настройки» — с «Обновлением» и «О программе» — хранится в двух копиях: у «Игры» и у «Редактора». Код и вид у них одни до знака,
        журнал — последняя строка."""
        code, look = [], []
        for name in ('index.html', 'admin.html'):
            text = (Path(__file__).parent / 'static' / name).read_text(encoding='utf-8')
            code.append(text[text.index('// --- Настройки программы'):text.index('// --- Герой и план')].splitlines())
            look.append(re.findall(r'^\.(?:set|abt|abb|upd)[^{]*\{[^}]*\}', text[:text.index('<script')], re.M))
        self.assertEqual(*code)
        self.assertEqual(*look)
        self.assertGreater(len(code[0]), 200)         # сравнивать было что
        self.assertGreater(len(look[0]), 20)
        self.assertEqual(re.findall(r"\bline\(T\('([^']+)'", '\n'.join(code[0]))[-1], 'Журнал программы')

    def test_the_explorer(self):
        """Проводник — из папки Windows, путь — в кавычках: в нём бывают пробелы и запятые."""
        with mock.patch.object(server.subprocess, 'Popen') as run, mock.patch.dict(os.environ, SystemRoot=r'C:\Windows'):
            server.show_in_folder(Path(r'D:\Games, tools\PoE2 Runbook\program.log'))
        run.assert_called_once_with(r'"C:\Windows\explorer.exe" /select,"D:\Games, tools\PoE2 Runbook\program.log"')


class PageTest(pages.Pages):
    """Те же строки на настоящей странице: что на них написано и что делают кнопки."""

    def setUp(self):
        super().setUp()
        self.door.close()
        self.door.opened.set()

    def until(self, js, want):
        end = time.time() + 60
        while True:
            got = self.tab.js(js)
            if got == want:
                return
            if time.time() > end:
                self.fail('страница не дождалась: %r вместо %r' % (got, want))
            self.tab.pump(0.05)

    def open(self, path=''):
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/api/lang' % self.port)
        self.until('location.pathname', '/api/lang')
        self.tab.js("localStorage.setItem('lang', 'ru')")
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/%s' % (self.port, path))

    def test_what_is_lost(self):
        hero, lines = self.app.run.id + '.json', "[...document.querySelectorAll('.warn [data-lost]')].map(b => b.dataset.lost)"
        with self.app.cond:
            self.app.lost = {hero: time.mktime((2026, 12, 25, 18, 20, 0, 0, 0, -1)), 'plans.json': 0}
            self.app._bump()
        self.open()
        self.until(lines, [hero, 'plans.json'])
        said = self.tab.js("[...document.querySelectorAll('.warn')].filter(e => e.querySelector('[data-lost]')).map(e => e.innerText)")
        who = next(r['name'] or server.core.fmt_ts(r['started']) for r in self.app.run_list() if r['id'] == self.app.run.id)
        self.assertRegex(said[0], '^Файл героя «%s» испорчен, взята копия от 25[.]12,? 18:20[.] Что сделали позже — отметьте снова[.] Убрать$' % re.escape(who))
        self.assertEqual(said[1], 'Файл «plans.json» испорчен, копии нет. Проверьте, по какому плану идёт герой. Убрать')
        for name, left in (('plans.json', [hero]), (hero, [])):
            self.tab.js("document.querySelector('[data-lost=\"%s\"]').click()" % name)
            self.until(lines, left)
        self.assertEqual(self.app.lost, {})

    @unittest.skipUnless((Path(__file__).resolve().parent / 'static/icons/skill-companion-0.webp').is_file(), 'картинок игры рядом нет (выгрузка исходников)')
    def test_a_missing_picture_does_not_blink(self):
        """Картинка, файла которой у программы нет: при перерисовке страница прячет её сразу, до показа кадра. Раньше прятала после ответа «такого
        файла нет», и пустая рамка мигала при каждом обновлении («иконка хочет нарисоваться, но не рисуется», 30.12.2026). Картинка,
        которая на месте, видна; о картинке, на которую программа не ответила совсем, страница ничего не запоминает."""
        put = ("(async s => { let b = document.getElementById('probe') || document.body.appendChild(Object.assign(document.createElement('div'), "
               "{id: 'probe'})); b.innerHTML = `<img data-hide alt=\"\" src=\"${s}\">`; await null; return b.firstChild.style.visibility; })('%s')")
        gone, here, silent = '/icons/no-such-picture.webp', '/icons/skill-companion-0.webp', 'http://127.0.0.1:9/icons/x.webp'
        self.open()
        self.until("typeof NO_PIC === 'object' && !!document.body", True)
        self.assertEqual([self.tab.js(put % s) for s in (gone, here)], ['', ''])
        self.tab.js(put % gone)
        self.until("NO_PIC.has('%s')" % gone, True)
        self.assertEqual([self.tab.js(put % s) for s in (gone, here)], ['hidden', ''])
        self.until("document.querySelector('#probe img').naturalWidth > 0", True)
        self.tab.js(put % silent)
        self.until("document.querySelector('#probe img').style.visibility", 'hidden')
        self.assertEqual(self.tab.js("[...NO_PIC].filter(s => !s.startsWith('/icons/'))"), [])

    def test_second_enter(self):
        """«Убрать» с клавиатуры: на место убранной строки встаёт следующая, ещё не прочитанная, — второй Enter её не уберёт."""
        left = "[...document.querySelectorAll('[data-lost]')].map(b => b.dataset.lost)"
        with self.app.cond:
            self.app.lost = dict.fromkeys(('atlas.json', 'gone.json', 'plans.json'), 0)
            self.app._bump()
        self.open()
        self.until(left, ['atlas.json', 'gone.json', 'plans.json'])
        self.tab.js("document.querySelector('[data-lost]').focus()")
        enter = {'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13}
        self.tab.call('Input.dispatchKeyEvent', type='keyDown', text='\r', **enter)
        self.tab.call('Input.dispatchKeyEvent', type='keyUp', **enter)
        self.until(left, ['gone.json', 'plans.json'])
        self.assertEqual(self.tab.js("[document.activeElement !== document.body, document.activeElement.matches('[data-lost]')]"), [True, False])

    def test_the_journal(self):
        """«Настройки» на «Игре» и в «Редакторе»: кнопка последней строки открывает папку журнала."""
        shown, row = [], "document.querySelectorAll('.setp [data-cfgv=\"journal:open\"]').length"
        self.addCleanup(setattr, self.app, 'journal', None)
        self.addCleanup(pages.hp.set_page, self.tab)
        self.tab.call('Network.setBlockedURLs', urls=[])        # проверкам страниц /api/open закрыт: он открывает окна
        self.app.journal, self.app.revealer = Path(r'C:\data\program.log'), shown.append
        for n, path in enumerate(('', 'admin'), 1):
            with self.subTest(path):
                self.open(path)
                self.until("document.querySelectorAll('[data-cfg=\"toggle\"]').length", 1)
                self.tab.js("document.querySelector('[data-cfg=\"toggle\"]').click()")
                self.until(row, 1)
                self.tab.js("document.querySelector('[data-cfgv=\"journal:open\"]').click()")
                end = time.time() + 60
                while len(shown) < n and time.time() < end:
                    self.tab.pump(0.05)
                self.assertEqual(shown, [self.app.journal] * n)


if __name__ == '__main__':
    unittest.main()
