# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Отказы программы на языке страницы. Отказ, подставленный в другой текст, выходит целиком на языке страницы, сколько бы раз он ни был
вложен; название плана и имя файла — как записаны. До 23.12.2026 хвост такого отказа на девяти языках оставался русским: «Plan nicht
hinzugefügt: это не файл плана», а до 25.12.2026 в нём стояли слова Windows и Python: «Expecting value: line 1 column 12», «[Errno 13]
Permission denied: 'C:\\Users\\x\\…». Теперь о них говорит программа (faults.why), а сами они — в журнале.

Запуск: python -m unittest planner.test_refusals
"""
import ast
import contextlib
import ctypes
import io
import json
import os
import re
import shutil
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
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import desktop  # noqa: E402
import faults  # noqa: E402
import i18n  # noqa: E402
import planfiles  # noqa: E402
import planguard  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402
from i18n import tr  # noqa: E402
from test_desktop import FullDisk  # noqa: E402
from test_planlib import ROUTE, Lib, build, text  # noqa: E402

LANGS = [x['code'] for x in i18n.languages()]
OTHERS = [x for x in LANGS if x != i18n.SOURCE]
HOME = 'C:\\Users\\Player\\Планы\\'       # имя папки из списка release/export.py (PLACEHOLDER_USERS): другое остановит выгрузку исходников
WINDOWS = OSError(13, 'Отказано в доступе', HOME + 'Ведьма.json')             # так отказывает русская Windows
NOT_JSON = tr('ошибка в строке {0}, знак {1}').format(1, 2)                   # что говорит программа о части плана «{»
BUSY = tr('нет доступа к «%s» — занято другой программой или не хватает прав')
UNREAD = tr('План не прочитан, показан прежний: %s')
BROKEN = tr('ошибка программы — подробности в журнале программы')
SYSTEM = tr('Windows ответила ошибкой — подробности в журнале программы')


def caught(call, *args):
    """Исключение, каким его поднял Python."""
    try:
        call(*args)
    except Exception as e:      # noqa: BLE001
        return e
    raise AssertionError('исключения не было')


READ = 1        # FILE_SHARE_READ


@contextlib.contextmanager
def held(*paths, share=0):
    """Файлы держит другая программа: открыты так, что, пока она их не отпустит, их не прочесть и не записать. share=READ — прочесть можно, заменить
    и переименовать нельзя."""
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    got = []
    try:
        for path in paths:
            h = k.CreateFileW(str(path), 0x80000000, share, None, 3, 0, None)       # чтение; файл уже есть
            if h == ctypes.c_void_p(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            got.append(h)
        yield
    finally:
        for h in got:
            k.CloseHandle(ctypes.c_void_p(h))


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
        """Строка журнала: слова Windows и Python, строка без tr и исключение, которое говорит о себе иначе, чем его текст, — как есть, на
        любом языке."""
        class Own(ValueError):
            def __str__(self):
                return 'своими словами'
        inner = tr('это не файл плана')
        for e in (WINDOWS, caught(json.loads, '{'), ValueError('это не файл плана'), ValueError(), ValueError(7), ValueError(inner, 7),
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


class WhyTest(unittest.TestCase):
    """Что случилось — словами программы (faults.why), а слова Windows и Python — в журнале."""

    def why(self, e, what='plan not saved'):
        """(слова для страницы, строки журнала)"""
        with contextlib.redirect_stdout(io.StringIO()) as out:
            got = faults.why(e, what)
        return got, out.getvalue().splitlines()

    def test_the_programs_own_refusal(self):
        t = tr('плана «%s» нет') % 'dov'
        for kind in (ValueError, OSError, RuntimeError, planguard.Refused):
            self.assertEqual(self.why(kind(t)), (t, []))

    def test_a_file_that_is_written_wrong(self):
        """О таком файле странице сказано всё: где ошибка и какая; журналу добавить нечего."""
        for e, want in ((caught(json.loads, '{\n "steps": ]'), 'ошибка в строке 2, знак 11'), (caught(json.loads, ''), 'ошибка в строке 1, знак 1'),
                        (caught(b'\xcf\xeb\xe0\xed'.decode, 'utf-8'), 'файл записан не в UTF-8'),
                        (caught(json.loads, '{"a": 1%s}' % ('0' * 5000)), 'слишком длинное число')):
            self.assertEqual(self.why(e), (want, []))

    def test_what_windows_said(self):
        """Файл назван одним именем: в пути к нему — имя пользователя. Пишут сначала в «….tmp»: о нём автор не знает."""
        busy = 'нет доступа к «%s» — занято другой программой или не хватает прав'
        for e, want in ((WINDOWS, busy % 'Ведьма.json'), (PermissionError(13, 'Permission denied', HOME + 'build.json.tmp'), busy % 'build.json'),
                        (PermissionError(13, 'Permission denied', HOME + 'x.tmp', None, HOME + 'plan.json'), busy % 'plan.json'),
                        (PermissionError(13, 'Permission denied', Path(HOME) / 'dov'), busy % 'dov'),
                        (FileNotFoundError(2, 'No such file or directory', HOME + 'route.json'), 'нет файла или папки «route.json»'),
                        (OSError(28, 'No space left on device', HOME + 'build.json.tmp'), 'на диске нет места'),
                        (PermissionError(13, 'Permission denied'), str(SYSTEM)), (FileNotFoundError(2, 'No such file or directory'), str(SYSTEM)),
                        (OSError(22, 'Invalid argument', HOME + 'a?.json'), str(SYSTEM)), (OSError('Ведьма'), str(SYSTEM)),
                        (shutil.Error([(HOME + 'a', HOME + 'b', 'Access is denied')]), str(SYSTEM))):
            got, journal = self.why(e.with_traceback(None))
            self.assertEqual((got, journal), (want, ['plan not saved: %s: %s' % (type(e).__name__, e)]))

    @unittest.skipUnless(os.name == 'nt', 'коды Windows')
    def test_the_codes_of_windows(self):
        for code, want in ((112, 'на диске нет места'), (39, 'на диске нет места'), (32, 'нет доступа к «plan.json» — занято другой программой или не '
                           'хватает прав'), (5, 'нет доступа к «plan.json» — занято другой программой или не хватает прав'), (1224, str(SYSTEM))):
            self.assertEqual(self.why(OSError(None, 'x', HOME + 'plan.json', code))[0], want, code)

    def test_a_fault_of_the_program(self):
        """Слов Python на странице нет, а журнал говорит, что это было и где."""
        inner = tr('это не файл плана')
        for e in (KeyError('goals'), KeyError(inner), TypeError("'NoneType' object is not subscriptable"), ValueError('это не файл плана'), ValueError(),
                  UnicodeEncodeError('utf-8', '\ud800', 0, 1, 'surrogates not allowed')):
            self.assertEqual(self.why(e), (BROKEN, ['plan not saved: %s: %s' % (type(e).__name__, e)]))
        got, journal = self.why(caught(lambda: [][7]), 'review not counted')
        self.assertEqual(got, BROKEN)
        self.assertRegex(journal[0], r'^review not counted: IndexError: list index out of range \(test_refusals\.py:\d+ <lambda> < test_refusals\.py:\d+ caught\)$')
        # кадры самого Python места не занимают: видно, кто в программе читал файл
        self.assertRegex(faults.place(caught(planfiles.read_parts, HERE / 'plan.json', {'route': 'no\\such.json'})),
                         r'^planfiles\.py:\d+ read < planfiles\.py:\d+ read_parts < ')
        self.assertEqual(self.why(WINDOWS, None)[1], [])                    # журнал об этом уже знает
        self.assertEqual(self.why(KeyError('goals'), None), (BROKEN, []))

    def test_on_every_language(self):
        """На любом языке страницы — ни слова Windows, ни пути, ни русских слов, кроме имени файла."""
        for e in (WINDOWS, caught(json.loads, '{'), OSError('Ведьма'), OSError(28, 'No space left on device', HOME + 'Ведьма.json'), KeyError('goals'),
                  FileNotFoundError(2, 'No such file or directory', HOME + 'Ведьма.json'), caught(json.loads, '1' * 5000), caught(b'\xcf'.decode, 'utf-8')):
            seen = {lang: i18n.to(tr('план не записан: %s') % self.why(e)[0], lang) for lang in LANGS}
            self.assertEqual(len(set(seen.values())), len(LANGS), seen)
            for lang, said in seen.items():
                self.assertNotRegex(said, r'Errno|denied|Отказано|Expecting|column|Player|Error|goals|device|codec', lang)
                if lang != i18n.SOURCE:
                    self.assertNotRegex(said.replace('Ведьма.json', ''), i18n.CYR, lang)


# Где слова исключения остаются вне журнала, и почему: всё остальное говорит странице faults.why.
KEPT = {'clipset.wanted': 'инструмент сборки: отвечает в консоль', 'datafile.Patient.__call__': 'само исключение: ждать ли файл ещё',
        'datafile._take': 'само исключение: занят файл или его нет', 'datafile.load': 'само исключение: занят файл или его нет',
        'datafile.read': 'само исключение: занят файл или его нет', 'desktop.about_check': 'самопроверка сборки: ответ — в журнале',
        'desktop.plan_check': 'самопроверка сборки: ответ — в журнале', 'planlib.put_back': 'само исключение — его поднимут, когда остальные файлы на месте',
        'planlib.scan': 'само исключение — тому, кто спросил и о занятых',
        'pobcount.files': 'счёт урона: журнал (Keeper._once), странице о нём не говорят', 'pobcount.Link._start': 'то же',
        'pobcount.Link._read': 'то же', 'pobcount.Link._sure': 'то же', 'pobcount.Link.ask': 'то же', 'pobcount.Keeper._open': 'то же',
        'pobcount.Keeper._spare': 'то же',
        'pobhost.serve': 'процесс счёта: слова ошибки — программе, в её журнал', 'pobhost.main': 'то же',
        'server.App._seek_run': 'журнал: место и класс ошибки, странице о нём не говорят',
        'server.make_handler.Handler._clip': 'само исключение — _no_file: занят файл или его нет, слов его на странице нет',
        'gamedata.load': 'само исключение: занята часть каталога или её нет', 'landmarks.load': 'само исключение: занят файл или его нет',
        'keepfile.look': 'само исключение — тому, кто читает файл', 'keepfile._news': 'само исключение: отложенное не прочесть',
        'keepfile.parts': 'само исключение: не прочесть, что рядом с файлом', 'keepfile.Kept._set_aside': 'само исключение: испорченный файл ещё и занят',
        'keepfile.Kept.save': 'само исключение — что ответила Windows', 'keepfile.Kept._apart': 'само исключение — что ответила Windows',
        'server.App.again': 'признак «та же ошибка»: строка журнала — одна на неё',
        'server.App._plan_print': 'само исключение — тому, кто спросил об отпечатке',
        'server.App.tick': 'признак «та же ошибка»: о ней уже сказано', 'server.Commands._apply': 'само исключение — тому, кто ждёт команду',
        'server.filter_header': 'само исключение: занят файл или его нет', 'server.make_handler.Handler.do_GET': 'само исключение: занят файл или его нет',
        'update.Updater._install': 'журнал: странице — слова по коду'}
TO_JOURNAL = {'say', 'print', 'logged'}
FIELDS = {'code', 'detail', 'errno', 'args', 'reason'}         # поля исключения, а не его слова


def loose_words():
    """Где в программе имя из «except … as имя» уходит не в журнал и не в faults.why: {модуль.функция: [строки]}. Проверка вида (isinstance),
    чтение поля и «raise … from» — не слова."""
    out = {}
    for path in sorted(HERE.glob('*.py')):
        if path.name.startswith(('test_', 'hostile')) or path.name.endswith('_pages.py'):
            continue
        tree = ast.parse(path.read_text(encoding='utf-8'))
        up = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        for h in ast.walk(tree):
            for x in ast.walk(h) if isinstance(h, ast.ExceptHandler) and h.name else ():
                if not (isinstance(x, ast.Name) and x.id == h.name and isinstance(x.ctx, ast.Load)):
                    continue
                n, safe = x, False
                while n is not h and not safe:
                    q = up[n]
                    name = ast.unparse(q.func) if isinstance(q, ast.Call) and n is not q.func else ''
                    safe = name in ('faults.why', 'isinstance', 'getattr') or name.rpartition('.')[2] in TO_JOURNAL or (
                        isinstance(q, ast.Attribute) and q.attr in FIELDS) or (isinstance(q, ast.Raise) and (n is q.cause or n is x))
                    n = q
                if not safe:
                    place = []
                    while n in up:
                        n = up[n]
                        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                            place.insert(0, n.name)
                    out.setdefault('.'.join([path.stem] + place), []).append(x.lineno)
    return out


class SourceTest(unittest.TestCase):
    def test_no_words_of_an_exception_reach_the_page(self):
        """Новый отказ говорит о своём исключении через faults.why — а не «%s» % e, str(e) или type(e).__name__."""
        found = loose_words()
        self.assertEqual({k: v for k, v in found.items() if k not in KEPT}, {}, 'слова этого исключения — faults.why(e, …)')
        self.assertEqual([k for k in KEPT if k not in found], [], 'этих мест больше нет: уберите их из KEPT')

    def test_nothing_is_written_twice(self):
        """Из двух функций с одним именем в одном месте работает последняя: правку первой не увидит никто, а первый из двух тестов не идёт."""
        def twice(body, where):
            defs = [x for x in body if isinstance(x, (ast.FunctionDef, ast.ClassDef))]
            names = [x.name for x in defs if not any(isinstance(d, ast.Attribute) and d.attr in ('setter', 'deleter') for d in x.decorator_list)]
            return ['%s.%s' % (where, n) for n in sorted(set(names)) if names.count(n) > 1] + [
                n for x in defs for n in twice(x.body, '%s.%s' % (where, x.name))]
        found = [n for p in sorted(HERE.glob('*.py')) for n in twice(ast.parse(p.read_text(encoding='utf-8')).body, p.stem)]
        for p in sorted((HERE / 'static').glob('*.html')):
            names = re.findall(r'^(?:async )?function\*? (\w+)\(', p.read_text(encoding='utf-8'), re.M)
            found += ['%s: %s' % (p.name, n) for n in sorted(set(names)) if names.count(n) > 1]
        self.assertEqual(found, [])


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
        # на месте списка целей в файле билда — объект: что это, программа не знает, и править его со страницы нельзя
        (self.plans / 'odd' / 'build.json').write_text(json.dumps(dict(build('Odd'), goals={}), indent=3), encoding='utf-8')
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
        # то же о плане героя — на «Игре»; оглавление названо так же, как часть
        for name, whose in (('route.json', tr('маршрута')), ('plan.json', tr('плана'))):
            (self.plans / 'dov' / name).write_text('{', encoding='utf-8')
            self.assertEqual(self.turns(), (1, []))
            self.told(UNREAD % (tr('файл %s не читается (%s): %s') % (whose, name, NOT_JSON)))

    def test_the_other_refusals(self):
        nope = tr('плана «%s» нет') % 'nope'
        odd = tr('план не записан: %s') % (tr('раздел «%s» записан непривычно — править его со страницы нельзя') % 'goals')
        broken = tr('план с такими правками не собирается: %s')
        self.check(tr('копия не сделана: %s') % nope, '/api/plans', {'copy': 'nope'})
        self.check(tr('файл плана не записан: %s') % nope, '/api/plans', {'save': 'nope'})
        self.check(broken % (tr('раздел %s прислан не так') % 'goals'), '/api/check', {'goals': {}}, plan='mine')
        self.check(broken % tr('у маршрута нет шагов'), '/api/check', {'route': {'steps': 7}}, plan='mine')
        with self.app.cond, self.app.editing('odd'):
            stamp = self.app.plan_stamp()
        self.check(odd, '/api/build', {'goals': [], 'stamp': stamp}, plan='odd')
        # план убрали, пока его убирали
        with mock.patch.object(planlib, 'remove', mock.Mock(side_effect=ValueError(tr('плана «%s» нет') % 'odd'))):
            self.check(tr('план не убран: %s') % (tr('плана «%s» нет') % 'odd'), '/api/plans', {'remove': 'odd'})
        # ссылка «Скачать файл плана»: ответ — одни слова отказа
        self.check(nope, '/api/plan-file', None, plan='nope')

    def test_windows_says_no(self):
        """Диск не дал: странице — что случилось и имя файла, журналу — слова Windows с путём. На каждый запрос — одна строка."""
        busy = BUSY % i18n.Raw('Ведьма.json')
        for e, why in ((WINDOWS, busy), (OSError('Ведьма'), SYSTEM)):
            with mock.patch.object(planlib, 'copy', mock.Mock(side_effect=e)):
                self.check(tr('копия не сделана: %s') % why, '/api/plans', {'copy': 'dov'}, author='Ведьма.json' if why is busy else '')
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.ask('/api/plans', {'copy': 'dov'}, 'de')
            self.assertEqual([x.partition(' (')[0] for x in out.getvalue().splitlines()], ['plan dov: not copied: %s: %s' % (type(e).__name__, e)])

    def test_the_check_that_broke(self):
        """Проверка правок упала: автору — что это ошибка программы, а не плана; что именно и где — в журнале."""
        with mock.patch.object(buildcheck, 'run', side_effect=TypeError("'NoneType' object is not subscriptable")):
            self.check(tr('план с такими правками не собирается: %s') % BROKEN, '/api/check', {'title': 'N'}, plan='mine')
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.ask('/api/check', {'title': 'N'}, 'en', plan='mine')
        self.assertRegex(out.getvalue(), r"with the edits: not put together: TypeError: 'NoneType' object is not subscriptable \(server\.py:\d+ _findings < "
                                         r"server\.py:\d+ check_page < ")

    def told(self, want):
        """Что «Игра» говорит о файлах плана — на каждом языке."""
        for lang in LANGS:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(json.loads(self.app.view_json(lang))['planError'], want and i18n.to(want, lang), lang)

    def turns(self, n=3):
        """n проходов цикла чтения: (сколько раз разбудили страницу, строки журнала)"""
        seen = self.app.version
        with contextlib.redirect_stdout(io.StringIO()) as out:
            for _ in range(n):
                self.app.tick()
        return self.app.version - seen, out.getvalue().splitlines()

    def test_a_file_held_by_another_program(self):
        """Файл плана изменился, а прочесть его нельзя: сказано это один раз — и странице, и журналу. Отпустили — план прочитан сам, даже
        если файл вернулся прежним."""
        dov = self.plans / 'dov'
        self.turns()
        for name in ('plan.json', 'route.json', 'build.json'):
            was = (dov / name).stat()
            os.utime(dov / name, (4102444800, 4102444800))
            with self.subTest(file=name), held(dov / name):
                woken, journal = self.turns()
                self.assertEqual((woken, [re.sub(r' \(.*', '', x) for x in journal]),
                                 (1, ["plan %s: PermissionError: [Errno 13] Permission denied: '%s'" % (dov / 'plan.json', str(dov / name).replace('\\', '\\\\'))]))
                self.told(UNREAD % (BUSY % name))
                if name != 'plan.json':         # части вернутся прежними, оглавление — новым
                    os.utime(dov / name, ns=(was.st_atime_ns, was.st_mtime_ns))
            self.assertEqual(self.turns(), (1, []))
            self.told(None)
        # держат файл, который с тех пор не менялся: программе он и не нужен
        with held(dov / 'route.json'):
            self.assertEqual(self.turns(), (0, []))

    def test_a_plan_folder_that_went_away(self):
        """Папку плана унесли и вернули: сказано, какого файла нет, — без пути к папке программы, — а потом план снова на месте."""
        self.turns()
        os.rename(self.plans / 'dov', self.plans / 'dov-away')
        self.assertEqual(self.turns(), (1, []))
        self.told(tr('Файл плана не найден: %s') % 'plans/dov/plan.json')
        os.rename(self.plans / 'dov-away', self.plans / 'dov')
        self.assertEqual(self.turns(), (1, []))
        self.told(None)

    def test_a_save_while_a_file_is_held(self):
        """Файл плана не прочесть: запись говорит об этом, а не «план изменился — обновите страницу», и правки не пропадают. Отпустили — та же
        запись проходит."""
        folder = self.plans / 'mine'
        with self.app.cond, self.app.editing('mine'):
            stamp = self.app.plan_stamp()
        for name in ('plan.json', 'route.json', 'build.json'):
            with held(folder / name):
                self.check(tr('план не записан: %s') % (BUSY % name), '/api/build', {'title': 'Zz', 'stamp': stamp}, plan='mine')
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.ask('/api/build', {'title': 'Zz', 'stamp': stamp}, 'de', plan='mine')
            self.assertRegex(out.getvalue(), r'^plan .*plan\.json: not saved: PermissionError: .*\n$')
        self.assertEqual(self.ask('/api/build', {'title': 'Zz', 'stamp': stamp}, 'ru', plan='mine'), '')
        self.assertEqual(json.loads((folder / 'build.json').read_text(encoding='utf-8'))['title'], 'Zz')

    def test_a_disk_without_room(self):
        """Места нет ни для новой версии присланного плана, ни для строки журнала: прежний план — на месте целиком, странице сказано почему."""
        self.assertEqual(self.ask('/api/plans', {'import': self.good, 'file': 'x.plan'}, 'ru'), '')
        pid = next(r['id'] for r in planlib.scan(self.plans) if r['manifest']['uid'] == 'fresh01')
        files = lambda: {p.name: p.read_bytes() for p in (self.plans / pid).iterdir()}      # noqa: E731
        was, real = files(), buildplan.write_text
        new = dict(self.good, route=self.good['route'].replace('"title"', '"title" '), build=self.good['build'] + ' ')

        def full(path, *a, **k):
            if Path(path).name == 'build.json':
                raise OSError(28, 'No space left on device', str(path) + '.tmp')
            return real(path, *a, **k)
        entry = {'uid': 'fresh01', 'version': 2, 'author': {'name': 'A'}, 'sha256': ''}
        for said, path, body in ((tr('план не добавлен: %s'), '/api/plans', {'import': new, 'replace': pid}),
                                 (tr('план не поставлен: %s'), '/api/plancat', {'get': 'fresh01'})):
            with mock.patch.multiple(self.app.plancat, entry=lambda uid: entry, load=lambda e: new), mock.patch.object(buildplan, 'write_text', full), \
                    contextlib.redirect_stdout(desktop.Stamped(FullDisk())):
                for lang in LANGS:
                    self.assertEqual(self.ask(path, body, lang), i18n.to(said % tr('на диске нет места'), lang))
                    self.assertEqual(files(), was, (path, lang))


class PageTest(unittest.TestCase):
    def test_the_link_to_a_plan_file_names_the_language(self):
        """Ссылка «Скачать файл плана» называет язык страницы: отказ по ней — тоже на нём."""
        page = (HERE / 'static' / 'admin.html').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'href="([^"]*/api/plan-file[^"]*)"', page), ["${esc(planUrl('/api/plan-file'))}"])


if __name__ == '__main__':
    unittest.main()
