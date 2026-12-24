# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Отказы программы на языке страницы. Отказ, подставленный в другой текст (tr('план не добавлен: %s') % e), выходит целиком на
языке страницы, сколько бы раз он ни был вложен, а слова Windows и Python, название плана и имя файла — как записаны. До 23.12.2026
хвост такого отказа на девяти языках оставался русским: «Plan nicht hinzugefügt: это не файл плана».

Запуск: python -m unittest planner.test_refusals
"""
import contextlib
import io
import json
import re
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import i18n  # noqa: E402
import planguard  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402
from i18n import tr  # noqa: E402
from test_planlib import ROUTE, Lib, build, text  # noqa: E402

LANGS = [x['code'] for x in i18n.languages()]
OTHERS = [x for x in LANGS if x != i18n.SOURCE]
WINDOWS = OSError(13, 'Отказано в доступе', 'C:\\Планы\\Ведьма.json')       # так отказывает русская Windows
try:
    json.loads('{')
except ValueError as err:
    NOT_JSON = str(err)                                                     # что говорит о такой части плана Python


class FaultTest(unittest.TestCase):
    """Исключение на месте %s и {0} в тексте программы (i18n.said, i18n.Fault)."""

    def test_a_refusal_inside_a_text(self):
        t = tr('план не добавлен: %s') % ValueError(tr('это не файл плана'))
        self.assertEqual((str(t), i18n.to(t, 'de')), ('план не добавлен: это не файл плана', 'Plan nicht hinzugefügt: das ist keine Plandatei'))

    def test_it_reads_as_if_said_at_once(self):
        """Отказ, поднятый исключением, — тот же текст, что без исключения: сам по себе, вторым и третьим вложением, среди других
        значений и в тексте с местами {0}."""
        plain = tr('раздел «%s» записан непривычно — править его со страницы нельзя') % 'goals'
        for kind in (ValueError, OSError, planguard.Refused):
            e = kind(plain)
            twice = tr('План не прочитан, показан прежний: %s') % kind(tr('файл %s не читается (%s): %s') % (tr('билда'), 'build.json', e))
            for got, want in (
                    (tr('план не записан: %s') % e, tr('план не записан: %s') % plain),
                    (tr('план не создан: %s') % twice, tr('план не создан: %s') % (tr('План не прочитан, показан прежний: %s') % (
                        tr('файл %s не читается (%s): %s') % (tr('билда'), 'build.json', plain)))),
                    (tr('позже: {0} — {1}').format(e, 2), tr('позже: {0} — {1}').format(plain, 2)),
                    (i18n.join('; ', [tr('план не записан: %s') % e, 'x']), i18n.join('; ', [tr('план не записан: %s') % plain, 'x']))):
                self.assertEqual(str(got), str(want))
                for lang in OTHERS:
                    self.assertEqual(i18n.to(got, lang), i18n.to(want, lang), (lang, kind))
                    self.assertNotRegex(i18n.to(got, lang), i18n.CYR, lang)

    def test_words_that_are_not_the_programs(self):
        """Слова Windows и Python, строка без tr и исключение, которое говорит о себе иначе, чем его текст, — как раньше, на любом языке."""
        class Own(ValueError):
            def __str__(self):
                return 'своими словами'
        inner = tr('это не файл плана')
        for e in (WINDOWS, ValueError(NOT_JSON), ValueError('это не файл плана'), ValueError(), ValueError(7), ValueError(inner, 7),
                  KeyError('goals'), KeyError(inner), Own(inner)):
            for lang in LANGS:
                head = i18n.to(tr('план не добавлен: %s'), lang)
                self.assertEqual(i18n.to(tr('план не добавлен: %s') % e, lang), head % e, (lang, repr(e)))
                self.assertEqual(str(i18n.to(e, lang)), str(e))

    def test_the_russian_answer_is_the_same_text(self):
        t = tr('план не добавлен: %s') % ValueError(tr('это не файл плана'))
        data = {'ok': False, 'problems': [t]}
        self.assertIs(i18n.to(t, 'ru'), t)
        self.assertIs(i18n.render(data, 'ru'), data)

    def test_the_journal(self):
        """Журнал: на месте %r — запись самого исключения, как раньше, на любом языке журнала; на месте %s — слова отказа."""
        e = ValueError(tr('это не файл плана'))
        for lang, want in (('ru', ["Ошибка в цикле чтения: ValueError('это не файл плана')", 'План не перенесён в библиотеку: это не файл плана']),
                           ('en', ["Error in the reading loop: ValueError('это не файл плана')", 'The plan was not moved into the plan library: this is not a plan file'])):
            with mock.patch.object(i18n, 'CONSOLE', [lang]), contextlib.redirect_stdout(io.StringIO()) as out:
                i18n.say(tr('Ошибка в цикле чтения: %r') % e)
                i18n.say(tr('План не перенесён в библиотеку: %s') % e)
            self.assertEqual(out.getvalue().splitlines(), want)


def spoiled(real):
    """План записан в библиотеку, а файл его маршрута тут же испортился: программа такой план не прочтёт."""
    def write(root, *args, **more):
        pid = real(root, *args, **more)
        (Path(root) / pid / 'route.json').write_text('{', encoding='utf-8')
        return pid
    return write


class ServerTest(Lib):
    """Настоящие запросы страниц: каждый обработчик сервера, который отдаёт странице отказ библиотеки или записи плана."""

    def setUp(self):
        super().setUp()
        for pid, title in (('dov', 'HC SSF · DoV'), ('mine', 'Ведьма (Witch)'), ('odd', 'Odd')):
            self.plan(pid, title)
        # файл билда записан не так, как его пишет программа: править его со страницы нельзя
        (self.plans / 'odd' / 'build.json').write_text(json.dumps(build('Odd'), indent=3), encoding='utf-8')
        self.good = dict(planlib.bundle(self.plans, 'dov'), uid='fresh01')
        self.app = self.start()
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(self.app, 0))
        self.port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(self.app, self.port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

    def ask(self, path, body, lang, **query):
        """Запрос страницы на языке lang: слова отказа, как их получит страница."""
        req = urllib.request.Request('http://127.0.0.1:%d%s?%s' % (self.port, path, urllib.parse.urlencode(dict(query, lang=lang))),
                                     data=None if body is None else json.dumps(body).encode('utf-8'),
                                     headers={} if body is None else {'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req) as r:
                said = r.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            with e:
                said = e.read().decode('utf-8')
        if body is None:
            return said
        said = json.loads(said)
        return '; '.join(said.get('problems') or [f['text'] for f in said.get('findings') or [] if f['kind'] == 'plan'])

    def check(self, want, path, body, author='', **query):
        """На каждом языке отказ — текст want целиком: по-русски — каким и был, на остальных — без русских слов, кроме названия плана
        author."""
        for lang in LANGS:
            with self.subTest(refusal=str(want)[:60], lang=lang), contextlib.redirect_stdout(io.StringIO()):
                said = self.ask(path, body, lang, **query)
                self.assertEqual(said, i18n.to(want, lang, self.app.names(lang)))
                self.assertIn(author, said)
                if lang != i18n.SOURCE:
                    self.assertNotRegex(said.replace(author, ''), i18n.CYR)

    def test_a_plan_file_that_is_refused(self):
        not_added = tr('план не добавлен: %s')
        route = lambda n: text(dict(ROUTE, steps=[dict(ROUTE['steps'][0], id='s%d' % i, zone=7) for i in range(n)]))     # noqa: E731
        spot = lambda i: tr('часть «%s» файла плана, %s: %s') % (tr('маршрут'), 'steps[%d].zone' % i, tr('записано не так'))      # noqa: E731
        for change, why in (
                ({'format': 'x'}, tr('это не файл плана')),
                ({'version': planlib.NEWEST + 1}, tr('файл плана новее программы: обновите программу')),
                ({'build': ''}, tr('в файле плана нет части «%s»') % tr('билд')),
                ({'build': '{'}, tr('часть «%s» файла плана не читается: %s') % (tr('билд'), NOT_JSON)),
                ({'route': '[]'}, tr('часть «%s» файла плана записана не так') % tr('маршрут')),
                ({'build': '{"a": 1, "a": 2}'}, tr('часть «%s» файла плана: в одной записи ключ записан дважды') % tr('билд')),
                ({'build': '{"a": NaN}'}, tr('часть «%s» файла плана: вместо числа — %s') % (tr('билд'), 'NaN')),
                ({'build': '[' * 40 + ']' * 40}, tr('часть «%s» файла плана вложена глубже %d уровней') % (tr('билд'), planguard.MAX_DEPTH)),
                # замечания проверки: одно и больше, чем помещается в отказ
                ({'route': route(1)}, spot(0)),
                ({'route': route(8)}, tr('%s (и ещё замечаний: %d)') % (i18n.join('; ', [spot(i) for i in range(planguard.MAX_SAY)]),
                                                                       8 - planguard.MAX_SAY))):
            self.check(not_added % why, '/api/plans', {'import': dict(self.good, **change), 'file': 'x.plan'})

    def test_a_plan_file_for_a_plan_of_ones_own(self):
        """Название плана автора стоит в отказе, как автор его записал: «Ведьма (Witch)» на другом языке не переводится."""
        self.check(tr('план не добавлен: %s') % (tr('план «%s» — ваш: присланный файл его не заменяет') % i18n.Raw('Ведьма (Witch)')),
                   '/api/plans', {'import': self.good, 'replace': 'mine'}, author='Ведьма (Witch)')
        self.check(tr('план не добавлен: %s') % (tr('плана «%s» нет') % 'nope'), '/api/plans', {'import': self.good, 'replace': 'nope'})

    def test_a_plan_that_cannot_be_read(self):
        """Отказ в отказе: план записан, а прочесть его не вышло."""
        unread = tr('План не прочитан, показан прежний: %s') % (tr('файл %s не читается (%s): %s') % (tr('маршрута'), 'route.json', NOT_JSON))
        with mock.patch.object(planlib, 'add', spoiled(planlib.add)):
            self.check(tr('план не добавлен: %s') % unread, '/api/plans', {'import': self.good, 'file': 'x.plan'})
            entry = {'uid': 'fresh01', 'version': 1, 'author': {'name': 'A'}, 'sha256': ''}
            with mock.patch.multiple(self.app.plancat, entry=lambda uid: entry, load=lambda e: self.good):
                self.check(tr('план не поставлен: %s') % unread, '/api/plancat', {'get': 'fresh01'})
        with mock.patch.object(planlib, 'copy', spoiled(planlib.copy)):
            self.check(tr('план не создан: %s') % unread, '/api/plans', {'create': {'title': 'N', 'base': 'dov', 'take': 'all'}})
        # то же о плане героя — на «Игре»
        (self.plans / 'dov' / 'route.json').write_text('{', encoding='utf-8')
        with self.app.cond:
            self.app.load_plan()
            for lang in LANGS:
                self.assertEqual(json.loads(self.app.view_json(lang))['planError'], i18n.to(unread, lang), lang)

    def test_the_other_refusals(self):
        nope = tr('плана «%s» нет') % 'nope'
        odd = lambda key: tr('план не записан: %s') % (tr('раздел «%s» записан непривычно — править его со страницы нельзя') % key)      # noqa: E731
        broken = tr('план с такими правками не собирается: %s')
        self.check(tr('копия не сделана: %s') % nope, '/api/plans', {'copy': 'nope'})
        self.check(tr('файл плана не записан: %s') % nope, '/api/plans', {'save': 'nope'})
        self.check(broken % (tr('раздел %s прислан не так') % 'goals'), '/api/check', {'goals': {}}, plan='mine')
        self.check(broken % tr('у маршрута нет шагов'), '/api/check', {'route': {'steps': 7}}, plan='mine')
        with self.app.cond, self.app.editing('odd'):
            stamp = self.app.plan_stamp()
        self.check(odd('hero'), '/api/build', {'hero': {'class': 'Witch'}, 'stamp': stamp}, plan='odd')
        # план убрали, пока его убирали
        with mock.patch.object(planlib, 'remove', mock.Mock(side_effect=ValueError(tr('плана «%s» нет') % 'odd'))):
            self.check(tr('план не убран: %s') % (tr('плана «%s» нет') % 'odd'), '/api/plans', {'remove': 'odd'})
        # ссылка «Скачать файл плана»: ответ — одни слова отказа
        self.check(nope, '/api/plan-file', None, plan='nope')

    def test_windows_says_no(self):
        """Слова самой Windows стоят в отказе, как она их сказала, — на любом языке страницы, даже если они совпали с названием из
        игры."""
        for e in (WINDOWS, OSError('Ведьма')):
            with mock.patch.object(planlib, 'copy', mock.Mock(side_effect=e)):
                for lang in LANGS:
                    self.assertEqual(self.ask('/api/plans', {'copy': 'dov'}, lang), i18n.to(tr('копия не сделана: %s'), lang) % e)


class PageTest(unittest.TestCase):
    def test_the_link_to_a_plan_file_names_the_language(self):
        """Ссылка «Скачать файл плана» называет язык страницы: отказ по ней — тоже на нём."""
        page = (HERE / 'static' / 'admin.html').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'href="([^"]*/api/plan-file[^"]*)"', page), ["${esc(planUrl('/api/plan-file'))}"])


if __name__ == '__main__':
    unittest.main()
