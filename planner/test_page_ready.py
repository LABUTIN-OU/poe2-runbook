# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки страниц (hostile_pages.py, lang_pages.py) читают вид, когда он нарисован: пока ответ программы не пришёл,
на странице заглушка («Подключаюсь…», «Загрузка…», пустое окно), и «чисто» о ней — ложное спокойствие. Как и о виде, с
которого проверка ушла, не раскрыв его, и о чужой программе на занятом порту.

Страницы и сервер настоящие, Chrome без окна; ответы программы стоят за дверью (Door), и открывает её сам тест. Времени
в условиях нет: занятая машина тест не роняет.

Запуск: python -m unittest planner.test_page_ready
"""
import contextlib
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import about  # noqa: E402
import hostile  # noqa: E402
import hostile_pages as hp  # noqa: E402
import lang_pages as lp  # noqa: E402
import plancat  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / 'catalog' / 'data'
# виды обеих проверок: у hostile_pages — все, у lang_pages — по одному каждого рода (вкладка — та, что прошла пустой)
VIEWS = [(hp,) + v for v in hp.VIEWS] + [(lp,) + v for v in lp.VIEWS if v[2] != 'admin' or v[0] == 'admin#other']
KINDS = list({(v[0], v[3]): v for v in VIEWS}.values())
# откуда вид берёт то, что показывает: «Разбор» и редактор — запросом, остальные — потоком событий
DATA = {'review': '/api/review', 'admin': '/api/build'}
# вместо долгих сборов проверок: текст, который видит игрок, сколько карт нарисовано, какие условия открыты
SEEN = "({text: document.body.innerText, maps: document.querySelectorAll('.mbox svg').length, about: window.__about})"
STUB = r'Подключаюсь|Загрузка|загружаю'


class Door:
    """Дверь перед ответами программы: запрос к пути из shut ждёт за ней, пока её не откроют (или hold секунд); запрос
    к пути из lost ({путь: сколько раз}) ответа не получит — соединение закроется; запрос к пути из on ({путь: дело})
    сделает это дело."""

    def __init__(self):
        self.close()

    def close(self, *shut, hold=60, lost=None, on=None):
        self.shut, self.hold, self.lost, self.on = set(shut), hold, dict(lost or {}), dict(on or {})
        self.came, self.opened = threading.Event(), threading.Event()

    def guard(self, base):
        door = self

        class Guarded(base):
            def do_GET(self):
                path, opened, hold = self.path.partition('?')[0], door.opened, door.hold
                if path in door.on:
                    door.on[path]()
                if door.lost.get(path, 0) > 0:
                    door.lost[path] -= 1
                    return
                if path in door.shut:
                    door.came.set()
                    opened.wait(hold)
                super().do_GET()
        return Guarded


class Tab(hp.DevTools):
    """Вкладка проверки: пауз не отсиживает, а дверь открывает (opens) на пятом вопросе к странице с тех пор, как та
    пришла к двери. Проверка, которой хватило заглушки, к пятому вопросу её уже собрала."""
    door, opens, asked = None, True, 0

    def js(self, expr, timeout=60):
        if self.door.came.is_set():
            self.asked += 1
            if self.opens and self.asked == 5:
                self.door.opened.set()
        return super().js(expr, timeout)

    def pump(self, seconds):
        super().pump(min(seconds, 0.05))


class Pages(unittest.TestCase):
    """Пробная папка проверки с маленьким планом, сервер программы за дверью и вкладка Chrome — одни на все тесты."""

    @classmethod
    def setUpClass(cls):
        if not any(Path(c).is_file() for c in hp.CHROMES):
            raise unittest.SkipTest('нет Chrome или Edge')
        if not (CATALOG / 'current.txt').is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        out = cls.out = Path(tmp.name)
        route, build, groups = hostile.base()
        for g in build['goals']:
            g.pop('node', None)                     # узел дерева не ждёт цели: окну дерева есть что показать
        atlas = build['atlas']['phases']
        atlas.append(dict(atlas[0], id='a2', name='Второй атлас'))
        pid = hp.prepare(out, route, build, groups)
        # герой стоит на шаге плана и дальше не ушёл: есть что показать и списку шага
        log = out / 'logs' / 'Client.txt'
        text = log.read_text(encoding='utf-8')
        log.write_text(text[:text.rindex('\n', 0, text.index('"G1_3"')) + 1], encoding='utf-8')
        app = cls.app = server.App(log, out / 'plans' / pid / planlib.MANIFEST, out / 'runs', out / 'OnlineFilters',
                                   out / 'archive', out / 'config.ini', plans_dir=out / 'plans')
        app.settings_path = out / 'settings.json'
        app.plancat.fetch = plancat.offline         # как сервер проверок (--offline): наружу ничего не уходит
        with app.cond:
            app.load_plan()
            app.load_know()
            app.load_config()
            app.poll_log(initial=True)
            app.use_plan(app.plan_of(app.run.id))
            app.attach_run()
        cls.door = Door()
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
        cls.port = httpd.server_address[1]
        httpd.RequestHandlerClass = cls.door.guard(server.make_handler(app, cls.port))
        httpd.handle_error = lambda *a: None        # страница ушла, не дождавшись ответа за дверью, — так и задумано
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        cls.addClassCleanup(httpd.server_close)
        cls.addClassCleanup(httpd.shutdown)
        try:
            chrome, ws = hp.start_chrome(out)
        except SystemExit as e:
            raise RuntimeError(e)                   # выход из программы оборвал бы весь прогон тестов
        cls.addClassCleanup(chrome.kill)
        cls.tab = Tab(ws)
        cls.addClassCleanup(cls.quit, chrome)
        cls.tab.door = cls.door
        for domain in ('Page', 'Runtime', 'Log', 'Network'):
            cls.tab.call(domain + '.enable')
        cls.tab.call('Emulation.setDeviceMetricsOverride', width=1280, height=900, deviceScaleFactor=1, mobile=False)

    @classmethod
    def quit(cls, chrome):
        """Chrome закрывается своей командой: оборванный, он на занятой машине закрывается дольше минуты."""
        with contextlib.suppress(OSError):
            cls.tab.call('Browser.close')
        with contextlib.suppress(subprocess.TimeoutExpired):
            chrome.wait(60)

    def setUp(self):
        self.addCleanup(lambda: self.door.opened.set())     # кто остался за дверью, тест не держит
        self.copy()

    def copy(self, level=41, name='Колючий'):
        """Игрок скопировал предмет (уровня level); минута копии не выйдет, как бы долго тест ни шёл."""
        with self.app.cond:
            self.app.take_copy(hp.ITEM.format(n=level).replace('Колючий', name))
            self.app.copy_until = time.time() + 3600

    def look(self, mod, name, url, kind, wait=60, opens=True, actions='(async () => true)', item=None, collect=SEEN):
        """Вид глазами проверки mod -> (что она собрала, чего вид не дождался). wait — сколько ей ждать, opens —
        откроется ли дверь."""
        self.tab.asked, self.tab.opens = 0, opens
        with mock.patch.multiple(hp, create=True, READY_WAIT=wait, ACTIONS_WAIT=wait), \
                mock.patch.multiple(mod, ACTIONS=actions, COLLECT=collect):
            if mod is hp:
                res = hp.visit(self.tab, self.port, name, url, kind, item, self.out)
                return res, hp.judge(res, True)[-1]
            res = lp.visit(self.tab, self.port, url, kind)
            return res, '' if res['ready'] else 'не готов'


class ReadyTest(Pages):
    """Вид читается, когда он нарисован и раскрыт."""

    def test_view_is_read_when_drawn(self):
        """Ответ программы пришёл поздно: проверка дождалась его и прочитала вид, а не заглушку."""
        for mod, name, url, kind in VIEWS:
            with self.subTest(mod.__name__, view=name):
                self.door.close(DATA.get(kind, '/api/events'))
                res, late = self.look(mod, name, url, kind)
                self.assertFalse(late)
                self.assertTrue(res['text'].strip())
                self.assertNotRegex(res['text'], STUB)

    def test_view_without_data_is_not_ready(self):
        """Ответа программы нет — вид не готов, что бы ни стояло на его месте: заглушка или пустое окно."""
        for mod, name, url, kind in KINDS:
            with self.subTest(mod.__name__, view=name):
                self.door.close(DATA.get(kind, '/api/events'))
                self.assertTrue(self.look(mod, name, url, kind, wait=0.3, opens=False)[1])

    def test_late_part_is_waited_for(self):
        """Главное нарисовано, а часть вида ещё в пути — карта дерева, строки узлов: читать рано."""
        for mod in (hp, lp):
            self.door.close('/tree.json')
            res, late = self.look(mod, 'play', '/', 'play')
            self.assertFalse(late)
            self.assertTrue(res['maps'], mod.__name__)
        tree = (hp, 'ov=tree', '/?ov=tree', 'tree')
        self.door.close()
        whole = self.look(*tree)[0]['text']
        self.door.close('/treestats.ru.json')
        self.assertEqual(self.look(*tree)[0]['text'], whole)

    def test_lost_answer(self):
        """Ответ до страницы не дошёл: его спрашивают ещё; не дошёл и так — вид неполный и не готов."""
        self.door.close(lost={'/tree.json': 1})
        res, late = self.look(hp, 'play', '/', 'play')
        self.assertFalse(late)
        self.assertTrue(res['maps'])
        self.door.close(lost={'/atlas.json': 99})
        self.assertTrue(self.look(hp, 'play', '/', 'play', wait=4)[1])
        # «Разбор» переспрашивает сам, и ответ приходит: вид готов
        self.door.close(lost={'/api/review': 4})
        self.assertFalse(self.look(hp, 'review', '/review', 'review')[1])

    def test_answer_to_the_last_click_is_read(self):
        """Последнее нажатие спросило программу: вид читается с ответом на него."""
        click = "(async () => { fetch('/api/about').then(r => r.text()).then(() => document.body.append('ОТВЕТ')); })"
        for mod in (hp, lp):
            self.door.close('/api/about')
            res, late = self.look(mod, 'review', '/review', 'review', actions=click)
            self.assertFalse(late)
            self.assertIn('ОТВЕТ', res['text'], mod.__name__)

    def test_next_click_waits_for_the_answer(self):
        """Кнопки условий появляются с ответом на «О программе»: пришёл он поздно — условия всё равно раскрыты."""
        self.door.close('/api/about', hold=1.5)
        res, late = self.look(hp, 'review', '/review', 'review', opens=False, actions=hp.ACTIONS)
        self.assertFalse(late)
        self.assertEqual(res['about'], [n for n in about.LEGAL if len(about.legal_text(n) or '') > 200])

    def test_pass_starts_with_clean_memory(self):
        """Страница помнит раскрытую плитку: новый проход начинается с закрытыми, иначе щелчок закрыл бы её."""
        self.door.close()
        opened = []
        for actions in (lp.ACTIONS, '(async () => true)'):
            hp.forget(self.tab, self.port)
            self.assertFalse(self.look(lp, 'play', '/', 'play', actions=actions)[1])
            opened.append(self.tab.js("document.querySelectorAll('[data-shut]').length > 0"))
        self.assertEqual(opened, [True, False])

    def test_every_tile_is_opened(self):
        """Раскрыта каждая плитка вещи и умения. Нажатие перерисовывает страницу, и плитки, которые стояли на ней до него,
        сняты: список, взятый один раз, раскрыл бы только первую."""
        note = """(async kind => {
          const set = Storage.prototype.setItem;
          window.__opened = [];
          Storage.prototype.setItem = function (k, v) { if (/^open/.test(k)) window.__opened.push(v); return set.call(this, k, v); };
          await (%s)(kind);
        })"""
        self.door.close()
        for mod in (hp, lp):
            hp.forget(self.tab, self.port)
            self.assertFalse(self.look(mod, 'play', '/', 'play', actions=note % mod.ACTIONS.strip())[1])
            tiles, opened = self.tab.js("""[Array.from(document.querySelectorAll('#app [data-open], #app [data-skill]'),
              x => x.dataset.open || x.dataset.skill), window.__opened]""")
            self.assertGreater(len(set(tiles)), 10)
            self.assertEqual(sorted(set(tiles) - set(opened)), [], mod.__name__)

    @staticmethod
    def presses(mod):
        """Нажатия проверки mod без шапки: она на всех видах одна, а раскрывается долго."""
        return mod.ACTIONS.strip().replace('await header();', '')

    def test_every_tab_is_unfolded_before_it_is_left(self):
        """Вкладка редактора раскрыта вся, пока проверка на ней: нажата каждая кнопка, которая только показывает (VIEW_ONLY
        страницы), — карточки, списки слотов, каждая версия каждого дерева. Уводят со вкладки последние нажатия проверки
        враждебными планами, а проверка языка с неё не уходит."""
        page = (hp.HERE / 'static' / 'admin.html').read_text(encoding='utf-8')
        note = """(async kind => {
          const own = document.querySelector('#hbar .tabs .on').dataset.tab, met = new Set(), pressed = new Set();
          %s
          const names = b => b.getAttributeNames().filter(a => VIEW_ONLY.includes('[' + a + ']')).map(a => a + '=' + b.getAttribute(a));
          const here = () => document.querySelector('#hbar .tabs .on').dataset.tab === own;
          const look = () => { if (here()) for (const b of document.querySelectorAll(VIEW_ONLY)) names(b).forEach(x => met.add(x)); };
          document.addEventListener('click', e => {
            const b = here() && e.target.closest(VIEW_ONLY);
            if (b) names(b).forEach(x => pressed.add(x));
          }, true);
          new MutationObserver(look).observe(document, {childList: true, subtree: true});
          look();
          await (%%s)(kind);
          window.__buttons = [[...met], [...pressed], document.querySelector('#hbar .tabs .on').dataset.tab];
        })""" % re.search('const VIEW_ONLY = .*?;', page, re.S)[0]
        away = ('data-treeopen', 'data-goto', 'data-gostep', 'data-gostage', 'data-plancopy')
        self.door.close()
        for mod in (hp, lp):
            for tab in hp.TABS:
                with self.subTest(mod.__name__, tab=tab):
                    self.assertFalse(self.look(mod, 'admin#' + tab, '/admin#' + tab, 'admin', actions=note % self.presses(mod))[1])
                    met, pressed, last = self.tab.js('window.__buttons')
                    left = [x for x in pressed if x.startswith(away)]
                    self.assertEqual(sorted(x for x in set(met) - set(pressed) if not x.startswith(away)), [])
                    if tab == 'tree':
                        self.assertGreater(len([x for x in pressed if x.startswith('data-tver')]), 4)
                    if tab == 'stages':
                        # кнопка «редактор» стоит в карточке этапа первой, и на «Этапах» есть что раскрыть после неё
                        self.assertTrue([x for x in met if x.startswith('data-treeopen')])
                        self.assertTrue([x for x in pressed if x.startswith('data-sso')])
                        self.assertEqual(bool(left), mod is hp)
                    if mod is lp:
                        self.assertEqual((left, last), ([], tab))

    def test_view_left_too_early(self):
        """Нажатие увело с вкладки раньше, чем на ней раскрыто всё: вид не готов, а не «чисто»."""
        page = """(async kind => {
          document.addEventListener('click', e => { if (e.target.closest('[data-sso]')) document.querySelector('[data-tab="tree"]').click(); });
          await (%s)(kind);
        })"""
        self.door.close()
        for mod in (hp, lp):
            res, late = self.look(mod, 'admin#stages', '/admin#stages', 'admin', actions=page % self.presses(mod))
            self.assertTrue(late, mod.__name__)
            self.assertRegex(res['late'], 'со вкладки stages увело нажатие data-sso')

    def test_words_between_presses_are_read(self):
        """Проверка языка: нажатие убрало со страницы то, что на ней стояло, — прочитано и оно."""
        page = """(async kind => {
          const box = document.createElement('div'), words = ['Первое', 'Второе', 'Третье'];
          const draw = n => { box.innerHTML = words[n] ? `<button data-rvo="${n}" title="Подсказка ${n}">${words[n]}</button>` : 'Конец'; };
          box.addEventListener('click', e => { e.stopPropagation(); draw(+e.target.dataset.rvo + 1); });
          draw(0);
          document.body.prepend(box);
          await (%s)(kind);
        })""" % lp.ACTIONS.strip()
        self.door.close()
        res, late = self.look(lp, 'review', '/review', 'review', actions=page, collect=lp.COLLECT)
        self.assertFalse(late)
        self.assertNotIn('Второе', res['text'])
        lines = set(lp.chunks(res))
        for where, line in [('text', x) for x in ('Первое', 'Второе', 'Третье', 'Конец')] + [('attrs', 'Подсказка %d' % n) for n in range(3)]:
            self.assertIn((where, line), lines)
        self.assertIn('Второе', [f['word'] for f in lp.wrong_words(res, 'en', {})])

    def test_server_is_its_own(self):
        """Порт занят — проверка не идёт: Windows пустила бы на него второй сервер, а отвечал бы первый. Занял его чужой уже
        после — свой сервер узнают по логу игры."""
        self.door.close()
        with mock.patch.object(hp.subprocess, 'Popen') as start, contextlib.redirect_stderr(io.StringIO()):
            start.return_value.poll.return_value = None
            with self.assertRaises(SystemExit) as stop:
                hp.start_server(hp.HERE, self.out, self.port, ROOT)
            self.assertEqual(stop.exception.code, 2)
            start.assert_not_called()
            with mock.patch.object(hp, 'answers', return_value=False):
                self.assertIs(hp.start_server(hp.HERE, self.out, self.port, ROOT), start.return_value)
                start.return_value.kill.assert_not_called()
                other = self.out / 'other'
                other.mkdir()
                with self.assertRaises(SystemExit) as stop:
                    hp.start_server(hp.HERE, other, self.port, ROOT)
            self.assertEqual(stop.exception.code, 2)
            start.return_value.kill.assert_called_once_with()

    def test_equal_buttons_are_pressed_once_each(self):
        """Кнопки с одной и той же подписью различает место: нажата каждая и ни одна дважды."""
        page = """(async kind => {
          const box = document.createElement('div'), draw = () => { box.innerHTML = '<button data-rvo>ещё</button>'.repeat(3); };
          window.__pressed = [];
          box.addEventListener('click', e => { window.__pressed.push(Array.from(box.children).indexOf(e.target)); e.stopPropagation(); draw(); });
          draw();
          document.body.prepend(box);
          await (%s)(kind);
        })""" % hp.ACTIONS.strip()
        self.door.close()
        self.assertFalse(self.look(hp, 'review', '/review', 'review', actions=page)[1])
        self.assertEqual(self.tab.js('window.__pressed'), [0, 1, 2])

    def test_page_is_still_while_clicked(self):
        """Нажатия начинаются, когда страница дорисовала всё, и посреди них сама она не перерисовывается — ни по своим
        часам, ни от нового состояния: то, что ещё не нажато, осталось бы без щелчка. Новое состояние она показывает
        после них."""
        click = """(async () => {
          const foot = document.querySelector('#app > .foot'), whole = document.body.innerText.includes('ДОРИСОВАНО');
          let ticks = 0;
          setInterval(() => ticks++, 10);
          await fetch('/api/about');
          await window.__calm(1500);
          window.__still = whole && !ticks && foot.isConnected;
        })"""
        draws = "setTimeout(() => document.body.append('ДОРИСОВАНО'), 300)"
        self.door.close(on={'/api/about': lambda: self.copy(name='Новый')})
        with mock.patch.object(self.tab, 'pump', lambda sec: sec > 1 and self.tab.js(draws)):     # пауза перед нажатиями
            res, late = self.look(hp, 'play', '/', 'play', actions=click)
        self.assertFalse(late)
        self.assertTrue(self.tab.js('window.__still'))
        self.assertIn('Новый спаситель', res['text'])

    def test_missing_tab(self):
        """Вкладки с таким именем у редактора нет, и он открыл другую: прочитан не тот вид."""
        self.door.close()
        self.assertTrue(self.look(hp, 'admin#нет', '/admin#nope', 'admin', wait=2)[1])

    def test_page_does_not_open(self):
        """Программа остановилась: страница не открылась, и ждать её незачем."""
        with socket.create_server(('127.0.0.1', 0)) as s, mock.patch.object(self, 'port', s.getsockname()[1]):
            s.close()
            self.assertIn('не открылась', self.look(hp, 'play', '/', 'play')[0]['late'])

    def test_answer_to_a_copied_item(self):
        """Предмет скопирован: «Игра» и «Крафт» готовы с ответом на него, а не без него и не на «СЧИТАЮ»."""
        play, craft, window = (hp, 'play', '/', 'play'), (hp, 'craft', '/craft', 'craft'), (hp, 'ov=answer', '/?ov=answer', 'answer')
        self.door.close()
        for view in (play, craft):
            self.assertFalse(self.look(*view, item='')[1], view[1])
        with self.app.cond:
            self.app.view_json('ru')
        self.copy(42)
        with self.app.cond:
            light = self.app.view_light('ru')
        with mock.patch.object(self.app, 'view_json', lambda lang: light):
            self.assertTrue(self.look(*window, wait=2)[1])
        with mock.patch.multiple(self.app, copied=None, desk=None):
            for view in (play, craft):
                self.assertTrue(self.look(*view, wait=2, item='')[1], view[1])

    def test_window_with_nothing_to_show(self):
        """Показывать нечего — окно поверх игры пусто, но прочитано: состояние программы пришло."""
        with self.app.cond:
            state = json.loads(self.app.view_json('ru'))
        with mock.patch.object(self.app, 'view_json', lambda lang: json.dumps(dict(state, step=None, tree=None))):
            for name in ('list', 'tree'):
                self.door.close('/api/events')
                res, late = self.look(hp, 'ov=' + name, '/?ov=' + name, name)
                self.assertEqual((res['text'].strip(), late), ('', ''))
            # у проверки языка герой стоит там, где показать есть что: пустое окно — не прочитанный вид
            self.door.close()
            self.assertTrue(self.look(lp, 'ov=list', '/?ov=list', 'list')[1])


def one_by_one(answers, asked=lambda: None):
    """Функция, которая отвечает answers по очереди, последним — и дальше; ошибку — бросает. asked — её позвали."""
    def answer(*args, **kw):
        asked()
        got = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(got, Exception):
            raise got
        return got
    return answer


class VerdictTest(unittest.TestCase):
    """Слово о виде и код выхода обеих проверок; сервер, Chrome и страница — подставные."""
    LATE = {'late': 'нет #app > .foot', 'ready': False, 'text': ''}

    def run_check(self, mod, args, views, asked=lambda: None):
        """Прогон проверки mod, которой виды отвечают views -> (код выхода, что сказано о видах, весь вывод)."""
        out, views = io.StringIO(), [dict({'text': 'Маршрут', 'late': '', 'ready': True}, **v) for v in views]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(mod, 'visit', one_by_one(views, asked)), \
                mock.patch.multiple(hp, start_server=mock.DEFAULT, DevTools=mock.DEFAULT, start_chrome=lambda out: (mock.Mock(), ''),
                                    post=lambda *a: {'ok': True, 'plan': 'x'}), contextlib.redirect_stdout(out):
            code = mod.main(['--out', tmp, '--port', '1', '--views', 'play', *args])
        text = out.getvalue()
        return code, [x.split(' play ')[1].strip() for x in text.splitlines() if ' play ' in x], text

    def hostile(self, *views):
        with tempfile.TemporaryDirectory() as empty:
            return self.run_check(hp, ('--families', 'img', '--project', empty), views)

    def test_hostile_pages(self):
        late = 'СТРАНИЦА НЕ ГОТОВА: ' + self.LATE['late']
        self.assertEqual(self.hostile({})[:2], (0, ['чисто']))
        # не прочитан хоть один вид — проверка не прошла; свой план героя (он первый) чужому это не прощает
        self.assertEqual(self.hostile({}, self.LATE)[:2], (2, [late]))
        self.assertEqual(self.hostile(self.LATE, {})[:2], (2, [late, 'чисто']))
        self.assertEqual(self.hostile(self.LATE)[:2], (2, [late, late]))
        # найденное на непрочитанном виде остаётся в отчёте
        code, words, _ = self.hostile({}, dict(self.LATE, hit='7'))
        self.assertEqual(code, 2)
        self.assertRegex(words[0], 'ПРОВАЛ .*' + late)
        self.assertEqual(self.hostile({}, {'hit': '7'})[0], 1)
        # страница упала и на своём плане: нарисована не вся, и чужому плану эту ошибку простят — значит, вид не прочитан
        self.assertEqual(self.hostile({'err': ['TypeError: x']})[:2],
                         (2, ['СТРАНИЦА НЕ ГОТОВА: ошибка страницы на плане героя: TypeError: x', 'чисто']))
        self.assertEqual(self.hostile({}, {'err': ['TypeError: x']})[0], 1)
        # пустое окно: и на своём плане нечего показать — «пусто», только на чужом — провал
        code, words, text = self.hostile({'text': ''})
        self.assertEqual((code, words), (0, ['пусто']))
        self.assertIn('пустых: 1', text)
        code, words, _ = self.hostile({}, {'text': ''})
        self.assertEqual(code, 1)
        self.assertRegex(words[0], 'ПРОВАЛ .*страница пуста')

    def test_lang_pages(self):
        if not (CATALOG / 'current.txt').is_file() or not planlib.scan(ROOT / 'plans'):
            self.skipTest('нет каталога данных игры или плана')
        args = ('--client', 'ru', '--langs', 'ru', '--project', str(ROOT))
        for view, code, words in (({}, 0, 'чисто'), (self.LATE, 2, 'СТРАНИЦА НЕ ГОТОВА: ' + self.LATE['late'])):
            self.assertEqual(self.run_check(lp, args, [view])[:2], (code, [words]))

    def test_every_pass_starts_anew(self):
        """План героя, каждый набор и каждый язык начинают с чистой памяти браузера."""
        with tempfile.TemporaryDirectory() as empty:
            runs = [(hp, ('--families', 'img,quotes', '--project', empty), 3)]
            if (CATALOG / 'current.txt').is_file() and planlib.scan(ROOT / 'plans'):
                runs.append((lp, ('--client', 'ru', '--langs', 'ru,en', '--project', str(ROOT)), 2))
            for mod, args, passes in runs:
                steps = []
                with mock.patch.object(hp, 'forget', lambda *a: steps.append('чисто'), create=True):
                    self.run_check(mod, args, [{}], lambda: steps.append('вид'))
                self.assertEqual(steps, ['чисто', 'вид'] * passes, mod.__name__)

    def test_page_stops_answering(self):
        """Страница замолчала, когда её собирали или открывали: вид не готов, а прогон идёт дальше."""
        for call, js in (([{}], ['', True, '', TimeoutError()]), ([{}, TimeoutError()], [None])):
            dt = mock.Mock(events=[], js=one_by_one(js), call=one_by_one(call))
            self.assertTrue(hp.read_view(dt, 1, '/', 'play', '', '')['late'])

    def test_chrome_is_still_starting(self):
        """Файл порта ещё пишется, вкладка ещё не открыта: Chrome ждут, а не падают."""
        port = [PermissionError(13, 'занят'), '', '9222\n/devtools/browser/x']
        tabs = [io.BytesIO(b'[]'), io.BytesIO(b'[{"type": "page", "webSocketDebuggerUrl": "ws://x"}]')]
        with mock.patch.object(hp.subprocess, 'Popen'), mock.patch.object(hp.time, 'sleep'), \
                mock.patch.object(Path, 'is_file', return_value=True), mock.patch.object(Path, 'read_text', one_by_one(port)), \
                mock.patch.object(hp.urllib.request, 'urlopen', one_by_one(tabs)):
            self.assertEqual(hp.start_chrome(Path('x'))[1], 'ws://x')

    def test_code_is_not_a_name(self):
        """Код зоны в подсказке — не название из игры: переводить в нём нечего."""
        res = {'text': 'Town', 'attrs': ['Gebietscode im Spiel: G_Endgame_Town']}
        self.assertEqual([f['line'] for f in lp.wrong_words(res, 'de', {'Town': 'Stadt'})], ['Town'])

    def test_nothing_outlives_the_check(self):
        """Проверку оборвали снаружи: её сервер и Chrome закрывает Windows. А законченная выходит со своим кодом."""
        check = """import subprocess, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hostile_pages as hp
real, out = subprocess.Popen, Path(sys.argv[2])
hp.subprocess.Popen = lambda *a, **k: real([sys.executable, '-c', 'import time; print(1, flush=True); time.sleep(90)'],
                                          stdin=subprocess.DEVNULL, stdout=sys.stdout)
hp.CHROMES = [sys.executable]
{'server': lambda: hp.start_server(hp.HERE, out, 1, out), 'chrome': lambda: hp.start_chrome(out),
 'end': lambda: (hp.launch([]), sys.stdin.read(), hp.stop('готово'))}[sys.argv[3]]()
"""
        for what in ('server', 'chrome', 'end'):
            with self.subTest(what), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as out:
                proc = subprocess.Popen([sys.executable, '-X', 'utf8', '-c', check, str(hp.HERE), out, what],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self.assertEqual(proc.stdout.readline().strip(), b'1')      # запущенное проверкой живёт
                if what != 'end':
                    proc.kill()
                # вывод у них общий: он кончается, когда закрыто и запущенное
                self.assertEqual(proc.communicate(timeout=60)[0], b'')
                if what == 'end':
                    self.assertEqual(proc.returncode, 2)


if __name__ == '__main__':
    unittest.main()
